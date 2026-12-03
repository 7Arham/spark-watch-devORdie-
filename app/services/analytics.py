"""Analytics, slab billing, sustainability goals/ratings, leaderboard, meter health, and repair verification services."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from typing import Any, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Alert,
    Building,
    Complaint,
    DeviceKey,
    Floor,
    Goal,
    Meter,
    Reading,
    Tariff,
    Unit,
    WorkOrder,
)
from app.security import ActorContext, get_authorized_meter_rows
from app.services import epoch_to_iso_utc, utc_now_epoch


def compute_electricity_slab_cost(
    kwh: float,
    first_rate: float,
    second_rate: float,
    third_rate: float,
) -> dict[str, Any]:
    """Marginal slab calculation: first 100 kWh @ first_rate, next 200 kWh @ second_rate, above 300 @ third_rate."""
    total_kwh = max(0.0, float(kwh))
    s1 = min(total_kwh, 100.0)
    s2 = min(max(total_kwh - 100.0, 0.0), 200.0)
    s3 = max(total_kwh - 300.0, 0.0)
    c1 = s1 * first_rate
    c2 = s2 * second_rate
    c3 = s3 * third_rate
    return {
        "slab_1_kwh": round(s1, 3),
        "slab_1_cost": round(c1, 2),
        "slab_2_kwh": round(s2, 3),
        "slab_2_cost": round(c2, 2),
        "slab_3_kwh": round(s3, 3),
        "slab_3_cost": round(c3, 2),
        "total_cost": round(c1 + c2 + c3, 2),
    }


def get_or_default_tariff(db: Session, community_id: int) -> Tariff:
    tariff = db.get(Tariff, community_id)
    if tariff is None:
        tariff = Tariff(
            community_id=community_id,
            electricity_first=5.0,
            electricity_second=7.0,
            electricity_third=9.0,
            water_per_kl=30.0,
            emission_factor=0.7,
        )
    return tariff


def _bucket_label(ts: int, group: str) -> str:
    d = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    if group == "hourly":
        return d.strftime("%Y-%m-%d %H:00 UTC")
    if group == "daily":
        return d.strftime("%Y-%m-%d")
    if group == "weekly":
        iso_year, iso_week, _ = d.isocalendar()
        return f"{iso_year}-W{iso_week:02d}"
    if group == "monthly":
        return d.strftime("%Y-%m")
    return d.strftime("%Y-%m-%d")


def compute_analytics_summary(
    db: Session,
    actor: ActorContext,
    *,
    days: int = 7,
    building_id: int | None = None,
    unit_id: int | None = None,
    meter_id: int | None = None,
) -> dict[str, Any]:
    days = max(1, min(int(days), 365))
    meter_rows = get_authorized_meter_rows(
        db, actor, building_id=building_id, unit_id=unit_id, meter_id=meter_id
    )
    meter_ids = [r[0].id for r in meter_rows]
    now = utc_now_epoch()
    end_ts = (now // 3600) * 3600
    start_ts = end_ts - days * 86400

    tariff = get_or_default_tariff(db, actor.community_id)

    elec_total = 0.0
    water_total = 0.0
    elec_meters = [r[0].id for r in meter_rows if r[0].resource == "electricity"]
    water_meters = [r[0].id for r in meter_rows if r[0].resource == "water"]
    meter_meta = {r[0].id: r for r in meter_rows}

    sources_seen: set[str] = set()
    latest_ts: int | None = None
    reading_count = 0
    building_totals: dict[int, dict[str, Any]] = {}

    for m, _u, _f, b in meter_rows:
        if b.id not in building_totals:
            building_totals[b.id] = {
                "building_id": b.id,
                "building": b.name,
                "kind": b.kind,
                "electricity_kwh": 0.0,
                "water_l": 0.0,
                "electricity_readings": 0,
                "water_readings": 0,
            }

    if meter_ids:
        rows = db.execute(
            select(Reading.meter_id, Reading.timestamp, Reading.value, Reading.source)
            .where(Reading.meter_id.in_(meter_ids), Reading.timestamp >= start_ts, Reading.timestamp <= now)
        ).all()
        reading_count = len(rows)
        for mid, ts, val, src in rows:
            sources_seen.add(src)
            if latest_ts is None or ts > latest_ts:
                latest_ts = ts
            m, _u, _f, b = meter_meta[mid]
            if m.resource == "electricity":
                elec_total += float(val)
                building_totals[b.id]["electricity_kwh"] += float(val)
                building_totals[b.id]["electricity_readings"] += 1
            else:
                water_total += float(val)
                building_totals[b.id]["water_l"] += float(val)
                building_totals[b.id]["water_readings"] += 1

    expected_slots = len(meter_ids) * days * 24
    coverage_pct = round((reading_count / expected_slots) * 100.0, 2) if expected_slots > 0 else 0.0

    elec_slab = compute_electricity_slab_cost(
        elec_total, tariff.electricity_first, tariff.electricity_second, tariff.electricity_third
    )
    water_kl = water_total / 1000.0
    water_cost = round(water_kl * tariff.water_per_kl, 2)
    total_cost = round(elec_slab["total_cost"] + water_cost, 2)
    carbon_kg = round(elec_total * tariff.emission_factor, 2)

    open_alerts = 0
    critical_alerts = 0
    if meter_ids:
        alert_rows = db.execute(
            select(Alert.status, Alert.severity).where(Alert.meter_id.in_(meter_ids))
        ).all()
        for st, sev in alert_rows:
            if st == "open":
                open_alerts += 1
                if sev == "critical":
                    critical_alerts += 1

    # Scoped complaint counts
    comp_stmt = select(Complaint.status, func.count(Complaint.id)).where(
        Complaint.community_id == actor.community_id
    )
    if actor.role == "resident":
        comp_stmt = comp_stmt.where(Complaint.reporter_id == actor.id)
    elif actor.role == "facility_manager":
        b_unit_ids = select(Unit.id).join(Floor, Unit.floor_id == Floor.id).where(Floor.building_id == actor.building_id)
        comp_stmt = comp_stmt.where(Complaint.unit_id.in_(b_unit_ids))
    comp_counts = {"open": 0, "in_progress": 0, "resolved": 0}
    for st, cnt in db.execute(comp_stmt.group_by(Complaint.status)).all():
        if st in comp_counts:
            comp_counts[st] = int(cnt)

    for b_entry in building_totals.values():
        b_entry["electricity_kwh"] = round(b_entry["electricity_kwh"], 2)
        b_entry["water_l"] = round(b_entry["water_l"], 2)

    return {
        "days": days,
        "period_start_utc": epoch_to_iso_utc(start_ts),
        "period_end_utc": epoch_to_iso_utc(now),
        "workspace_mode": actor.workspace_mode,
        "meter_count": len(meter_ids),
        "electricity_meter_count": len(elec_meters),
        "water_meter_count": len(water_meters),
        "reading_count": reading_count,
        "expected_intervals": expected_slots,
        "coverage_pct": coverage_pct,
        "partial_data_note": (
            f"Coverage is {coverage_pct:.1f}% ({reading_count}/{expected_slots} expected hourly intervals); missing intervals are treated as unknown, not zero."
            if expected_slots > 0 and coverage_pct < 100.0
            else ("Complete telemetry coverage for the selected window." if expected_slots > 0 else "No meters registered in this scope.")
        ),
        "sources": sorted(sources_seen),
        "latest_reading_utc": epoch_to_iso_utc(latest_ts) if latest_ts else None,
        "electricity_kwh": round(elec_total, 2),
        "water_l": round(water_total, 2),
        "water_kl": round(water_kl, 3),
        "estimated_electricity_cost_inr": elec_slab["total_cost"],
        "estimated_water_cost_inr": water_cost,
        "estimated_total_cost_inr": total_cost,
        "cost_disclaimer": "Illustrative marginal slab estimate excluding fixed charges and taxes; not a utility invoice.",
        "estimated_carbon_kgco2e": carbon_kg,
        "carbon_note": f"Electricity kWh x {tariff.emission_factor} kgCO2e/kWh (water excluded from electricity emission factor).",
        "open_alerts": open_alerts,
        "critical_alerts": critical_alerts,
        "complaints": comp_counts,
        "building_comparison": sorted(building_totals.values(), key=lambda x: x["building"]),
    }


def compute_usage_series(
    db: Session,
    actor: ActorContext,
    *,
    days: int = 7,
    group: str = "daily",
    building_id: int | None = None,
    unit_id: int | None = None,
    meter_id: int | None = None,
) -> dict[str, Any]:
    days = max(1, min(int(days), 365))
    if group not in ("hourly", "daily", "weekly", "monthly"):
        group = "daily"
    if group == "hourly" and days > 14:
        # Keep hourly responses bounded
        days = 14

    meter_rows = get_authorized_meter_rows(
        db, actor, building_id=building_id, unit_id=unit_id, meter_id=meter_id
    )
    meter_ids = [r[0].id for r in meter_rows]
    res_map = {r[0].id: r[0].resource for r in meter_rows}

    now = utc_now_epoch()
    end_ts = (now // 3600) * 3600
    start_ts = end_ts - days * 86400

    elec_buckets: dict[str, float] = defaultdict(float)
    water_buckets: dict[str, float] = defaultdict(float)
    elec_counts: dict[str, int] = defaultdict(int)
    water_counts: dict[str, int] = defaultdict(int)
    sources: set[str] = set()

    if meter_ids:
        rows = db.execute(
            select(Reading.meter_id, Reading.timestamp, Reading.value, Reading.source)
            .where(Reading.meter_id.in_(meter_ids), Reading.timestamp >= start_ts, Reading.timestamp <= now)
            .order_by(Reading.timestamp.asc())
        ).all()
        for mid, ts, val, src in rows:
            sources.add(src)
            label = _bucket_label(ts, group)
            if res_map[mid] == "electricity":
                elec_buckets[label] += float(val)
                elec_counts[label] += 1
            else:
                water_buckets[label] += float(val)
                water_counts[label] += 1

    elec_series = [
        {"period": k, "value": round(elec_buckets[k], 3), "readings": elec_counts[k], "unit": "kWh"}
        for k in sorted(elec_buckets.keys())
    ]
    water_series = [
        {"period": k, "value": round(water_buckets[k], 3), "readings": water_counts[k], "unit": "L"}
        for k in sorted(water_buckets.keys())
    ]

    return {
        "days": days,
        "group": group,
        "timezone_note": "Grouped by UTC calendar buckets.",
        "sources": sorted(sources),
        "electricity": elec_series,
        "water": water_series,
    }


def compute_billing_simulation(
    db: Session,
    actor: ActorContext,
    *,
    days: int = 30,
    reduction_pct: float = 0.0,
    building_id: int | None = None,
    unit_id: int | None = None,
    meter_id: int | None = None,
) -> dict[str, Any]:
    reduction_pct = max(0.0, min(100.0, float(reduction_pct)))
    summary = compute_analytics_summary(
        db, actor, days=days, building_id=building_id, unit_id=unit_id, meter_id=meter_id
    )
    tariff = get_or_default_tariff(db, actor.community_id)

    cur_elec = summary["electricity_kwh"]
    cur_water_l = summary["water_l"]
    factor = 1.0 - (reduction_pct / 100.0)
    proj_elec = round(cur_elec * factor, 2)
    proj_water_l = round(cur_water_l * factor, 2)

    cur_elec_slabs = compute_electricity_slab_cost(
        cur_elec, tariff.electricity_first, tariff.electricity_second, tariff.electricity_third
    )
    proj_elec_slabs = compute_electricity_slab_cost(
        proj_elec, tariff.electricity_first, tariff.electricity_second, tariff.electricity_third
    )
    cur_water_cost = round((cur_water_l / 1000.0) * tariff.water_per_kl, 2)
    proj_water_cost = round((proj_water_l / 1000.0) * tariff.water_per_kl, 2)

    cur_total = round(cur_elec_slabs["total_cost"] + cur_water_cost, 2)
    proj_total = round(proj_elec_slabs["total_cost"] + proj_water_cost, 2)
    savings_total = round(cur_total - proj_total, 2)

    cur_carbon = round(cur_elec * tariff.emission_factor, 2)
    proj_carbon = round(proj_elec * tariff.emission_factor, 2)
    avoided_carbon = round(cur_carbon - proj_carbon, 2)

    return {
        "days": summary["days"],
        "reduction_pct": reduction_pct,
        "tariff": {
            "electricity_first": tariff.electricity_first,
            "electricity_second": tariff.electricity_second,
            "electricity_third": tariff.electricity_third,
            "water_per_kl": tariff.water_per_kl,
            "emission_factor": tariff.emission_factor,
        },
        "current": {
            "electricity_kwh": cur_elec,
            "water_l": cur_water_l,
            "electricity_slabs": cur_elec_slabs,
            "water_cost_inr": cur_water_cost,
            "total_cost_inr": cur_total,
            "carbon_kgco2e": cur_carbon,
        },
        "projected": {
            "electricity_kwh": proj_elec,
            "water_l": proj_water_l,
            "electricity_slabs": proj_elec_slabs,
            "water_cost_inr": proj_water_cost,
            "total_cost_inr": proj_total,
            "carbon_kgco2e": proj_carbon,
        },
        "savings": {
            "electricity_kwh": round(cur_elec - proj_elec, 2),
            "water_l": round(cur_water_l - proj_water_l, 2),
            "electricity_cost_inr": round(cur_elec_slabs["total_cost"] - proj_elec_slabs["total_cost"], 2),
            "water_cost_inr": round(cur_water_cost - proj_water_cost, 2),
            "total_cost_inr": savings_total,
            "avoided_carbon_kgco2e": avoided_carbon,
        },
        "coverage_pct": summary["coverage_pct"],
        "assumptions": [
            "Marginal electricity slabs: 0-100 kWh @ slab 1, 100-300 kWh @ slab 2, >300 kWh @ slab 3 applied to selected scope aggregate.",
            "Water billed per kilolitre (1,000 L).",
            "Fixed meter charges, demand charges, and taxes are excluded; this is an estimate, not a utility invoice.",
            "Carbon factor applies strictly to electricity (kWh), never to water.",
        ],
    }


def compute_goals_and_sustainability(db: Session, actor: ActorContext) -> dict[str, Any]:
    """Evaluate active goals on equal elapsed complete UTC windows and compute descriptive sustainability rating."""
    meter_rows = get_authorized_meter_rows(db, actor)
    goals = list(
        db.execute(
            select(Goal).where(Goal.community_id == actor.community_id).order_by(Goal.id.desc())
        ).scalars().all()
    )

    today_utc = dt.datetime.now(dt.timezone.utc).date()
    today_start = int(dt.datetime(today_utc.year, today_utc.month, today_utc.day, tzinfo=dt.timezone.utc).timestamp())

    evaluated_goals: list[dict[str, Any]] = []
    achieved_scores: list[float] = []

    for g in goals:
        res_meters = [r[0].id for r in meter_rows if r[0].resource == g.resource]
        goal_end = g.start + g.days * 86400
        effective_end = min(goal_end, today_start)
        elapsed_days = max(0, (effective_end - g.start) // 86400)

        item: dict[str, Any] = {
            "id": g.id,
            "resource": g.resource,
            "unit": "kWh" if g.resource == "electricity" else "L",
            "reduction_target_pct": g.reduction_target_pct,
            "start_utc": epoch_to_iso_utc(g.start),
            "days": g.days,
            "elapsed_complete_days": elapsed_days,
            "meter_count": len(res_meters),
            "progress_available": False,
            "reason": None,
            "baseline_total": None,
            "current_total": None,
            "observed_reduction_pct": None,
            "coverage_baseline_pct": 0.0,
            "coverage_current_pct": 0.0,
            "on_track": False,
        }

        if not res_meters:
            item["reason"] = f"No authorized {g.resource} meters in scope."
            evaluated_goals.append(item)
            continue
        if elapsed_days < 1:
            item["reason"] = "Fewer than 1 complete UTC day has elapsed since goal start."
            evaluated_goals.append(item)
            continue

        cur_start = g.start
        cur_end = g.start + elapsed_days * 86400
        base_start = cur_start - elapsed_days * 86400
        base_end = cur_start
        expected_obs = len(res_meters) * elapsed_days * 24

        base_count, base_sum = db.execute(
            select(func.count(Reading.id), func.coalesce(func.sum(Reading.value), 0.0)).where(
                Reading.meter_id.in_(res_meters),
                Reading.timestamp >= base_start,
                Reading.timestamp < base_end,
            )
        ).one()
        cur_count, cur_sum = db.execute(
            select(func.count(Reading.id), func.coalesce(func.sum(Reading.value), 0.0)).where(
                Reading.meter_id.in_(res_meters),
                Reading.timestamp >= cur_start,
                Reading.timestamp < cur_end,
            )
        ).one()

        item["coverage_baseline_pct"] = round((int(base_count) / expected_obs) * 100.0, 2) if expected_obs else 0.0
        item["coverage_current_pct"] = round((int(cur_count) / expected_obs) * 100.0, 2) if expected_obs else 0.0

        if int(base_count) < expected_obs or int(cur_count) < expected_obs:
            item["reason"] = (
                f"Incomplete telemetry in equal {elapsed_days}-day windows "
                f"(baseline {base_count}/{expected_obs}, current {cur_count}/{expected_obs} hourly intervals). "
                "Missing readings are not treated as savings."
            )
        elif float(base_sum) <= 0.0:
            item["reason"] = "Baseline window consumption is zero; percentage reduction cannot be computed."
        else:
            red_pct = ((float(base_sum) - float(cur_sum)) / float(base_sum)) * 100.0
            item["progress_available"] = True
            item["baseline_total"] = round(float(base_sum), 2)
            item["current_total"] = round(float(cur_sum), 2)
            item["observed_reduction_pct"] = round(red_pct, 2)
            item["on_track"] = red_pct >= g.reduction_target_pct
            # Cap contribution per goal in [0, 100]
            achieved_scores.append(max(0.0, min(100.0, (red_pct / g.reduction_target_pct) * 100.0)))

        evaluated_goals.append(item)

    # Descriptive sustainability rating: 50% telemetry completeness (last 7d) + 30% alert resolution hygiene + 20% verified goal progress
    # Never rewards missing telemetry (low completeness lowers score directly).
    summary_7d = compute_analytics_summary(db, actor, days=7)
    completeness_score = summary_7d["coverage_pct"]  # 0..100
    meter_ids = [r[0].id for r in meter_rows]
    total_alerts = 0
    resolved_alerts = 0
    if meter_ids:
        alert_rows = db.execute(select(Alert.status).where(Alert.meter_id.in_(meter_ids))).scalars().all()
        total_alerts = len(alert_rows)
        resolved_alerts = sum(1 for s in alert_rows if s == "resolved")

    alert_hygiene = (resolved_alerts / total_alerts) * 100.0 if total_alerts > 0 else (100.0 if completeness_score > 0 else 0.0)
    goal_component = (sum(achieved_scores) / len(achieved_scores)) if achieved_scores else 50.0 if completeness_score >= 80 else 0.0

    if len(meter_ids) == 0 or summary_7d["reading_count"] == 0:
        rating_score = None
        rating_band = "Unrated (No Telemetry)"
    else:
        rating_score = round(0.50 * completeness_score + 0.30 * alert_hygiene + 0.20 * goal_component, 1)
        if rating_score >= 85:
            rating_band = "Leading"
        elif rating_score >= 70:
            rating_band = "Strong"
        elif rating_score >= 50:
            rating_band = "Developing"
        else:
            rating_band = "Needs Attention"

    return {
        "goals": evaluated_goals,
        "sustainability_rating": {
            "score": rating_score,
            "band": rating_band,
            "telemetry_coverage_7d_pct": completeness_score,
            "alert_resolution_pct": round(alert_hygiene, 1),
            "verified_goal_component": round(goal_component, 1),
            "formula": "Descriptive index = 50% 7-day telemetry completeness + 30% alert resolution rate + 20% verified saving-goal progress. Missing telemetry reduces score and is never rewarded.",
        },
    }


def compute_improvement_leaderboard(db: Session, actor: ActorContext) -> dict[str, Any]:
    """Compare two complete previous 7-day UTC windows per building/unit and resource; rank by % improvement."""
    meter_rows = get_authorized_meter_rows(db, actor)
    today_utc = dt.datetime.now(dt.timezone.utc).date()
    cur_end = int(dt.datetime(today_utc.year, today_utc.month, today_utc.day, tzinfo=dt.timezone.utc).timestamp())
    cur_start = cur_end - 7 * 86400
    prev_start = cur_start - 7 * 86400
    expected_hours = 7 * 24

    # Group meters by (building_name, unit_name, resource)
    groups: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    for m, u, _f, b in meter_rows:
        groups[(b.name, u.name, m.resource)].append(m.id)

    rankings: dict[str, list[dict[str, Any]]] = {"electricity": [], "water": []}
    excluded: list[dict[str, Any]] = []

    for (b_name, u_name, resource), mids in sorted(groups.items()):
        needed = len(mids) * expected_hours
        prev_cnt, prev_sum = db.execute(
            select(func.count(Reading.id), func.coalesce(func.sum(Reading.value), 0.0)).where(
                Reading.meter_id.in_(mids),
                Reading.timestamp >= prev_start,
                Reading.timestamp < cur_start,
            )
        ).one()
        cur_cnt, cur_sum = db.execute(
            select(func.count(Reading.id), func.coalesce(func.sum(Reading.value), 0.0)).where(
                Reading.meter_id.in_(mids),
                Reading.timestamp >= cur_start,
                Reading.timestamp < cur_end,
            )
        ).one()

        if int(prev_cnt) < needed or int(cur_cnt) < needed:
            excluded.append(
                {
                    "building": b_name,
                    "unit": u_name,
                    "resource": resource,
                    "reason": f"Incomplete 7-day windows (prior {prev_cnt}/{needed}, recent {cur_cnt}/{needed} hourly readings).",
                }
            )
            continue
        if float(prev_sum) <= 0.0:
            excluded.append(
                {
                    "building": b_name,
                    "unit": u_name,
                    "resource": resource,
                    "reason": "Prior 7-day baseline is zero; cannot rank percentage improvement.",
                }
            )
            continue

        improvement_pct = ((float(prev_sum) - float(cur_sum)) / float(prev_sum)) * 100.0
        rankings[resource].append(
            {
                "building": b_name,
                "unit": u_name,
                "resource": resource,
                "unit_label": "kWh" if resource == "electricity" else "L",
                "prior_7d_total": round(float(prev_sum), 2),
                "recent_7d_total": round(float(cur_sum), 2),
                "improvement_pct": round(improvement_pct, 2),
            }
        )

    for res in ("electricity", "water"):
        rankings[res].sort(key=lambda r: r["improvement_pct"], reverse=True)
        for idx, entry in enumerate(rankings[res], start=1):
            entry["rank"] = idx

    return {
        "prior_window_utc": f"{epoch_to_iso_utc(prev_start)} to {epoch_to_iso_utc(cur_start)}",
        "recent_window_utc": f"{epoch_to_iso_utc(cur_start)} to {epoch_to_iso_utc(cur_end)}",
        "methodology": "Ranks percentage consumption improvement between two complete 7-day UTC windows per wing/unit and resource. Incomplete windows are excluded rather than zero-filled.",
        "electricity": rankings["electricity"],
        "water": rankings["water"],
        "excluded_incomplete": excluded,
    }


def compute_meter_health(db: Session, actor: ActorContext) -> dict[str, Any]:
    """Compute scoped meter reliability: reporting/stale/no_data, latest timestamp, 24h coverage, last device activity."""
    meter_rows = get_authorized_meter_rows(db, actor)
    now = utc_now_epoch()
    cutoff_24h = ((now // 3600) * 3600) - 24 * 3600
    stale_cutoff = now - 2 * 3600  # V3 definition: stale if most recent interval > 2 hours behind

    items: list[dict[str, Any]] = []
    counts = {"registered": len(meter_rows), "reporting": 0, "stale": 0, "no_data": 0}

    for m, u, f, b in meter_rows:
        latest = db.execute(
            select(Reading.timestamp, Reading.value, Reading.source)
            .where(Reading.meter_id == m.id)
            .order_by(Reading.timestamp.desc())
            .limit(1)
        ).first()
        cnt_24h = int(
            db.execute(
                select(func.count(Reading.id)).where(
                    Reading.meter_id == m.id, Reading.timestamp >= cutoff_24h, Reading.timestamp <= now
                )
            ).scalar_one()
        )
        last_dev = db.execute(
            select(func.max(DeviceKey.last_seen)).where(DeviceKey.meter_id == m.id)
        ).scalar_one()

        if latest is None:
            health_status = "no_data"
            counts["no_data"] += 1
        elif int(latest[0]) < stale_cutoff:
            health_status = "stale"
            counts["stale"] += 1
        else:
            health_status = "reporting"
            counts["reporting"] += 1

        missing_24h = max(0, 24 - cnt_24h)
        items.append(
            {
                "meter_id": m.id,
                "code": m.code,
                "resource": m.resource,
                "unit_label": "kWh" if m.resource == "electricity" else "L",
                "building": b.name,
                "floor": f.number,
                "unit": u.name,
                "status": health_status,
                "latest_timestamp_utc": epoch_to_iso_utc(latest[0]) if latest else None,
                "latest_value": round(float(latest[1]), 3) if latest else None,
                "latest_source": latest[2] if latest else None,
                "readings_last_24h": cnt_24h,
                "missing_last_24h": missing_24h,
                "coverage_24h_pct": round(min(100.0, (cnt_24h / 24.0) * 100.0), 1),
                "last_device_activity_utc": epoch_to_iso_utc(last_dev) if last_dev else None,
            }
        )

    return {
        "workspace_mode": actor.workspace_mode,
        "summary": counts,
        "stale_definition": "Marked stale if latest hourly interval is more than 2 hours behind current UTC time. No-data is distinct from measured zero.",
        "meters": items,
    }


def compute_repair_verification(db: Session, order: WorkOrder, meter: Meter) -> dict[str, Any]:
    """Compare two complete 24-hour hourly windows: 24h before order created vs 24h after order closed."""
    base_result: dict[str, Any] = {
        "order_id": order.id,
        "meter_id": meter.id,
        "meter_code": meter.code,
        "resource": meter.resource,
        "unit_label": "kWh" if meter.resource == "electricity" else "L",
        "order_status": order.status,
        "verified": False,
        "state": "pending_closure",
        "before_window_utc": None,
        "after_window_utc": None,
        "before_readings": 0,
        "after_readings": 0,
        "before_total": None,
        "after_total": None,
        "observed_reduction": None,
        "observed_reduction_pct": None,
        "caveat": (
            "Observed before/after consumption difference may be confounded by occupancy, weather, or schedule changes; "
            "it is an operational observation, not proven causal savings."
        ),
    }

    if order.status != "closed":
        base_result["reason"] = "Work order must be closed with repair documentation before post-repair verification."
        return base_result

    # Align windows to UTC hourly intervals
    before_end = (order.created // 3600) * 3600
    before_start = before_end - 24 * 3600

    after_start = ((order.updated // 3600) + 1) * 3600
    after_end = after_start + 24 * 3600

    base_result["before_window_utc"] = f"{epoch_to_iso_utc(before_start)} to {epoch_to_iso_utc(before_end)}"
    base_result["after_window_utc"] = f"{epoch_to_iso_utc(after_start)} to {epoch_to_iso_utc(after_end)}"

    b_cnt, b_sum = db.execute(
        select(func.count(Reading.id), func.coalesce(func.sum(Reading.value), 0.0)).where(
            Reading.meter_id == meter.id,
            Reading.timestamp >= before_start,
            Reading.timestamp < before_end,
        )
    ).one()
    a_cnt, a_sum = db.execute(
        select(func.count(Reading.id), func.coalesce(func.sum(Reading.value), 0.0)).where(
            Reading.meter_id == meter.id,
            Reading.timestamp >= after_start,
            Reading.timestamp < after_end,
        )
    ).one()

    base_result["before_readings"] = int(b_cnt)
    base_result["after_readings"] = int(a_cnt)

    if int(b_cnt) < 24 or int(a_cnt) < 24:
        base_result["state"] = "pending_data"
        base_result["reason"] = (
            f"Awaiting complete 24-hour hourly windows (before: {b_cnt}/24 intervals, after: {a_cnt}/24 intervals). "
            "Verification never fabricates incomplete post-repair readings."
        )
        return base_result

    b_total = float(b_sum)
    a_total = float(a_sum)
    diff = b_total - a_total
    base_result["before_total"] = round(b_total, 3)
    base_result["after_total"] = round(a_total, 3)
    base_result["observed_reduction"] = round(diff, 3)

    if b_total <= 0.0:
        base_result["state"] = "baseline_zero"
        base_result["reason"] = "Pre-repair 24-hour baseline total is zero; percentage reduction cannot be computed."
        return base_result

    base_result["verified"] = True
    base_result["state"] = "complete"
    base_result["observed_reduction_pct"] = round((diff / b_total) * 100.0, 2)
    base_result["reason"] = "Both 24-hour pre-order and post-closure hourly windows are complete."
    return base_result
