"""Intelligence router: analytics, usage, thresholds, alerts, simulator, society forecast, billing, tariffs, goals, leaderboard, and CSV reports."""

from __future__ import annotations

import csv
import datetime as dt
import io
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.ml.forecasting import build_society_daily_series, run_forecast_pipeline
from app.models import Alert, Goal, Reading, Tariff, Threshold, WorkOrder
from app.schemas import (
    AlertScanRequest,
    GoalCreate,
    SimulatorRequest,
    TariffUpdate,
    ThresholdCreate,
)
from app.security import (
    ActorContext,
    get_authorized_meter_rows,
    get_current_actor,
    require_roles,
    verify_meter_access,
)
from app.services import epoch_to_iso_utc, sanitize_csv_cell, utc_now_epoch
from app.services.analytics import (
    compute_analytics_summary,
    compute_billing_simulation,
    compute_goals_and_sustainability,
    compute_improvement_leaderboard,
    compute_usage_series,
)
from app.services.monitoring import run_demo_simulator_event, run_smart_anomaly_scan

router = APIRouter(prefix="/api", tags=["Intelligence"])


@router.get("/analytics/summary")
def analytics_summary(
    days: int = Query(default=7, ge=1, le=365),
    building_id: int | None = Query(default=None, gt=0),
    unit_id: int | None = Query(default=None, gt=0),
    meter_id: int | None = Query(default=None, gt=0),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_analytics_summary(
        db, actor, days=days, building_id=building_id, unit_id=unit_id, meter_id=meter_id
    )


@router.get("/usage")
def usage_series(
    days: int = Query(default=7, ge=1, le=365),
    group: str = Query(default="daily"),
    building_id: int | None = Query(default=None, gt=0),
    unit_id: int | None = Query(default=None, gt=0),
    meter_id: int | None = Query(default=None, gt=0),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_usage_series(
        db, actor, days=days, group=group, building_id=building_id, unit_id=unit_id, meter_id=meter_id
    )


@router.get("/thresholds")
def list_thresholds(
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    meter_rows = get_authorized_meter_rows(db, actor)
    m_ids = [r[0].id for r in meter_rows]
    th_map: dict[int, float] = {}
    if m_ids:
        for th in db.execute(select(Threshold).where(Threshold.meter_id.in_(m_ids))).scalars().all():
            th_map[th.meter_id] = th.limit
    return {
        "thresholds": [
            {
                "meter_id": m.id,
                "meter_code": m.code,
                "resource": m.resource,
                "unit_label": "kWh" if m.resource == "electricity" else "L",
                "building": b.name,
                "unit": u.name,
                "limit": th_map.get(m.id),
            }
            for m, u, _f, b in meter_rows
        ]
    }


@router.post("/thresholds")
def upsert_threshold(
    payload: ThresholdCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    meter, _u, _f, _b = verify_meter_access(db, actor, payload.meter_id)
    th = db.get(Threshold, meter.id)
    if th is None:
        th = Threshold(meter_id=meter.id, limit=payload.limit)
        db.add(th)
    else:
        th.limit = payload.limit
    db.commit()
    return {"meter_id": meter.id, "meter_code": meter.code, "limit": th.limit}


@router.get("/alerts")
def list_alerts(
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
    meter_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    meter_rows = get_authorized_meter_rows(db, actor, meter_id=meter_id)
    if not meter_rows:
        return {"alerts": [], "counts": {"open": 0, "resolved": 0}}

    meta = {r[0].id: r for r in meter_rows}
    m_ids = list(meta.keys())

    # Counts across authorized scope
    all_statuses = db.execute(select(Alert.status).where(Alert.meter_id.in_(m_ids))).scalars().all()
    counts = {
        "open": sum(1 for s in all_statuses if s == "open"),
        "resolved": sum(1 for s in all_statuses if s == "resolved"),
    }

    stmt = select(Alert).where(Alert.meter_id.in_(m_ids))
    if status_filter in ("open", "resolved"):
        stmt = stmt.where(Alert.status == status_filter)
    if severity in ("low", "medium", "high", "critical"):
        stmt = stmt.where(Alert.severity == severity)
    stmt = stmt.order_by(Alert.timestamp.desc(), Alert.id.desc()).offset(offset).limit(limit)
    alerts = list(db.execute(stmt).scalars().all())

    alert_ids = [a.id for a in alerts]
    wo_by_alert: dict[int, WorkOrder] = {}
    if alert_ids:
        for wo in db.execute(select(WorkOrder).where(WorkOrder.alert_id.in_(alert_ids))).scalars().all():
            if wo.alert_id is not None:
                wo_by_alert[wo.alert_id] = wo

    # Fetch reading sources for these alerts
    src_map: dict[tuple[int, int], str] = {}
    if alerts:
        a_ts = [a.timestamp for a in alerts]
        for r_mid, r_ts, r_src in db.execute(
            select(Reading.meter_id, Reading.timestamp, Reading.source).where(
                Reading.meter_id.in_(m_ids), Reading.timestamp.in_(a_ts)
            )
        ).all():
            src_map[(r_mid, r_ts)] = r_src

    items = []
    for a in alerts:
        m, u, _f, b = meta[a.meter_id]
        wo = wo_by_alert.get(a.id)
        items.append(
            {
                "id": a.id,
                "meter_id": a.meter_id,
                "meter_code": m.code,
                "resource": m.resource,
                "unit_label": "kWh" if m.resource == "electricity" else "L",
                "building": b.name,
                "unit": u.name,
                "timestamp": a.timestamp,
                "timestamp_utc": epoch_to_iso_utc(a.timestamp),
                "kind": a.kind,
                "severity": a.severity,
                "message": a.message,
                "value": a.value,
                "expected": a.expected,
                "status": a.status,
                "source": src_map.get((a.meter_id, a.timestamp), "unknown"),
                "work_order_id": wo.id if wo else None,
                "work_order_status": wo.status if wo else None,
            }
        )
    return {"alerts": items, "counts": counts}


@router.post("/alerts/scan")
def scan_alerts(
    payload: AlertScanRequest | None = None,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    req = payload or AlertScanRequest()
    return run_smart_anomaly_scan(db, actor, days=req.days, meter_id=req.meter_id)


@router.post("/alerts/{alert_id}/resolve")
def resolve_alert(
    alert_id: int,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    verify_meter_access(db, actor, alert.meter_id)

    linked_wo = db.execute(select(WorkOrder).where(WorkOrder.alert_id == alert.id)).scalar_one_or_none()
    if linked_wo is not None and linked_wo.status in ("open", "in_progress"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot resolve alert directly while linked maintenance work order #{linked_wo.id} is {linked_wo.status}. Close the work order with repair notes instead.",
        )

    alert.status = "resolved"
    db.commit()
    return {"id": alert.id, "status": alert.status}


@router.post("/simulator")
def trigger_simulator(
    payload: SimulatorRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    return run_demo_simulator_event(db, actor, payload.meter_id, payload.scenario)


@router.get("/forecast")
def society_forecast(
    building_id: int | None = Query(default=None, gt=0),
    unit_id: int | None = Query(default=None, gt=0),
    meter_id: int | None = Query(default=None, gt=0),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    meter_rows = get_authorized_meter_rows(
        db, actor, building_id=building_id, unit_id=unit_id, meter_id=meter_id
    )
    now = utc_now_epoch()
    cutoff = now - 365 * 86400
    today = dt.datetime.now(dt.timezone.utc).date()

    result: dict[str, Any] = {
        "scope": {
            "community_id": actor.community_id,
            "building_id": building_id,
            "unit_id": unit_id,
            "meter_id": meter_id,
            "meter_count": len(meter_rows),
        },
        "electricity": None,
        "water": None,
    }

    for resource, unit_label in (("electricity", "kWh"), ("water", "L")):
        res_meters = [r[0].id for r in meter_rows if r[0].resource == resource]
        if not res_meters:
            fc = run_forecast_pipeline({}, incomplete_days=0, today_utc=today)
            fc["reason"] = f"No registered {resource} meters in the selected scope."
        else:
            rows = list(
                db.execute(
                    select(Reading.meter_id, Reading.timestamp, Reading.value)
                    .where(
                        Reading.meter_id.in_(res_meters),
                        Reading.timestamp >= cutoff,
                        Reading.timestamp <= now,
                    )
                ).all()
            )
            daily, incomplete = build_society_daily_series(
                [(int(m), int(t), float(v)) for m, t, v in rows],
                res_meters,
                today_utc=today,
            )
            fc = run_forecast_pipeline(daily, incomplete_days=incomplete, today_utc=today)
        fc["resource"] = resource
        fc["unit"] = unit_label
        fc["meter_count"] = len(res_meters)
        fc["source"] = "society_history"
        result[resource] = fc

    return result


@router.get("/billing")
def get_billing(
    days: int = Query(default=30, ge=1, le=365),
    reduction_pct: float = Query(default=0.0, ge=0.0, le=100.0),
    building_id: int | None = Query(default=None, gt=0),
    unit_id: int | None = Query(default=None, gt=0),
    meter_id: int | None = Query(default=None, gt=0),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_billing_simulation(
        db,
        actor,
        days=days,
        reduction_pct=reduction_pct,
        building_id=building_id,
        unit_id=unit_id,
        meter_id=meter_id,
    )


@router.post("/tariffs")
def update_tariffs(
    payload: TariffUpdate,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    tariff = db.get(Tariff, actor.community_id)
    if tariff is None:
        tariff = Tariff(community_id=actor.community_id)
        db.add(tariff)
    tariff.electricity_first = payload.electricity_first
    tariff.electricity_second = payload.electricity_second
    tariff.electricity_third = payload.electricity_third
    tariff.water_per_kl = payload.water_per_kl
    tariff.emission_factor = payload.emission_factor
    db.commit()
    return {
        "community_id": actor.community_id,
        "electricity_first": tariff.electricity_first,
        "electricity_second": tariff.electricity_second,
        "electricity_third": tariff.electricity_third,
        "water_per_kl": tariff.water_per_kl,
        "emission_factor": tariff.emission_factor,
    }


@router.get("/goals")
def get_goals(
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_goals_and_sustainability(db, actor)


@router.post("/goals", status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    if payload.start_date:
        try:
            d = dt.date.fromisoformat(payload.start_date.strip())
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid start_date (expected YYYY-MM-DD).") from exc
    else:
        d = dt.datetime.now(dt.timezone.utc).date()
    start_epoch = int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())
    goal = Goal(
        community_id=actor.community_id,
        resource=payload.resource,
        reduction_target_pct=payload.reduction_target_pct,
        start=start_epoch,
        days=payload.days,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return {
        "id": goal.id,
        "resource": goal.resource,
        "reduction_target_pct": goal.reduction_target_pct,
        "start_utc": epoch_to_iso_utc(goal.start),
        "days": goal.days,
    }


@router.get("/leaderboard")
def get_leaderboard(
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_improvement_leaderboard(db, actor)


@router.get("/reports.csv")
def export_report_csv(
    days: int = Query(default=30, ge=1, le=365),
    building_id: int | None = Query(default=None, gt=0),
    unit_id: int | None = Query(default=None, gt=0),
    meter_id: int | None = Query(default=None, gt=0),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> Response:
    meter_rows = get_authorized_meter_rows(
        db, actor, building_id=building_id, unit_id=unit_id, meter_id=meter_id
    )
    meta = {r[0].id: r for r in meter_rows}
    m_ids = list(meta.keys())
    now = utc_now_epoch()
    start_ts = ((now // 3600) * 3600) - days * 86400

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["timestamp_utc", "building", "unit", "meter", "resource", "value", "source"])

    if m_ids:
        rows = db.execute(
            select(Reading.meter_id, Reading.timestamp, Reading.value, Reading.source)
            .where(Reading.meter_id.in_(m_ids), Reading.timestamp >= start_ts, Reading.timestamp <= now)
            .order_by(Reading.timestamp.asc(), Reading.meter_id.asc())
        ).all()
        for mid, ts, val, src in rows:
            m, u, _f, b = meta[mid]
            writer.writerow(
                [
                    epoch_to_iso_utc(ts),
                    sanitize_csv_cell(b.name),
                    sanitize_csv_cell(u.name),
                    sanitize_csv_cell(m.code),
                    sanitize_csv_cell(m.resource),
                    round(float(val), 4),
                    sanitize_csv_cell(src),
                ]
            )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="spark_watch_report_{days}d.csv"'},
    )
