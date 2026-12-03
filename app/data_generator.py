"""Deterministic synthetic data generators for Campus Seed, Mumbai 365-day Stress-Test, and Independent Daily Forecast Test."""

from __future__ import annotations

import csv
import datetime as dt
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.config import IST_OFFSET_SECONDS
from app.models import (
    Alert,
    Building,
    Community,
    Floor,
    Goal,
    Meter,
    Reading,
    Tariff,
    Threshold,
    Unit,
    User,
    WorkspaceMode,
)
from app.security import hash_password
from app.services import epoch_to_iso_utc, log_audit

IST_TZ = dt.timezone(dt.timedelta(seconds=IST_OFFSET_SECONDS))


@dataclass(frozen=True)
class CampusMeterSpec:
    building_name: str
    building_kind: str
    floor_number: int
    unit_name: str
    occupants: int
    code: str
    resource: str
    base_load: float
    threshold_limit: float


CAMPUS_METERS: list[CampusMeterSpec] = [
    CampusMeterSpec("Hostel A", "hostel", 1, "Wing A1", 48, "B1-F1-E", "electricity", 18.5, 48.0),
    CampusMeterSpec("Hostel A", "hostel", 1, "Wing A1", 48, "B1-F1-W", "water", 520.0, 1450.0),
    CampusMeterSpec("Hostel A", "hostel", 2, "Wing A2", 44, "B1-F2-E", "electricity", 16.8, 45.0),
    CampusMeterSpec("Hostel A", "hostel", 2, "Wing A2", 44, "B1-F2-W", "water", 470.0, 1350.0),
    CampusMeterSpec("Hostel B", "hostel", 1, "Wing B1", 52, "B2-F1-E", "electricity", 19.5, 52.0),
    CampusMeterSpec("Hostel B", "hostel", 1, "Wing B1", 52, "B2-F1-W", "water", 550.0, 1500.0),
    CampusMeterSpec("Hostel B", "hostel", 2, "Wing B2", 46, "B2-F2-E", "electricity", 17.4, 46.0),
    CampusMeterSpec("Hostel B", "hostel", 2, "Wing B2", 46, "B2-F2-W", "water", 490.0, 1400.0),
    CampusMeterSpec("Academic Block", "academic", 1, "Lecture Hall East", 120, "B3-F1-E", "electricity", 26.0, 75.0),
    CampusMeterSpec("Academic Block", "academic", 1, "Lecture Hall East", 120, "B3-F1-W", "water", 340.0, 1050.0),
    CampusMeterSpec("Academic Block", "academic", 2, "Seminar Wing", 85, "B3-F2-E", "electricity", 21.5, 65.0),
    CampusMeterSpec("Academic Block", "academic", 2, "Seminar Wing", 85, "B3-F2-W", "water", 280.0, 900.0),
    CampusMeterSpec("Research Labs", "labs", 1, "Cleanroom & Optics", 35, "B4-F1-E", "electricity", 32.0, 88.0),
    CampusMeterSpec("Research Labs", "labs", 1, "Cleanroom & Optics", 35, "B4-F1-W", "water", 410.0, 1250.0),
    CampusMeterSpec("Research Labs", "labs", 2, "Compute & Wet Lab", 30, "B4-F2-E", "electricity", 29.0, 82.0),
    CampusMeterSpec("Research Labs", "labs", 2, "Compute & Wet Lab", 30, "B4-F2-W", "water", 360.0, 1100.0),
]

# Meters that reserve trailing empty hourly slots so demo simulation works immediately
RESERVED_SIM_METERS = {"B1-F1-W", "B1-F1-E", "B2-F1-W", "B2-F1-E"}


def _diurnal_factor(kind: str, resource: str, ist_hour: int, is_weekend: bool) -> float:
    if resource == "electricity":
        if kind == "hostel":
            curve = [
                0.55, 0.48, 0.45, 0.44, 0.48, 0.62, 0.85, 1.05, 0.95, 0.78, 0.72, 0.74,
                0.80, 0.84, 0.82, 0.85, 0.96, 1.15, 1.38, 1.48, 1.44, 1.30, 1.05, 0.76,
            ]
            wk = 1.12 if is_weekend else 1.0
        elif kind == "academic":
            curve = [
                0.28, 0.26, 0.25, 0.25, 0.26, 0.30, 0.48, 0.82, 1.28, 1.48, 1.54, 1.50,
                1.35, 1.44, 1.46, 1.38, 1.16, 0.82, 0.56, 0.42, 0.36, 0.32, 0.30, 0.28,
            ]
            wk = 0.42 if is_weekend else 1.0
        else:  # labs
            curve = [
                0.72, 0.70, 0.69, 0.69, 0.70, 0.74, 0.84, 1.02, 1.24, 1.36, 1.40, 1.38,
                1.30, 1.35, 1.36, 1.32, 1.20, 1.05, 0.92, 0.84, 0.78, 0.76, 0.74, 0.72,
            ]
            wk = 0.78 if is_weekend else 1.0
    else:  # water
        if kind == "hostel":
            curve = [
                0.18, 0.14, 0.12, 0.12, 0.20, 0.58, 1.48, 1.72, 1.38, 0.92, 0.72, 0.78,
                0.96, 0.88, 0.72, 0.76, 0.98, 1.28, 1.44, 1.32, 1.06, 0.78, 0.46, 0.26,
            ]
            wk = 1.10 if is_weekend else 1.0
        elif kind == "academic":
            curve = [
                0.10, 0.08, 0.08, 0.08, 0.10, 0.18, 0.42, 0.88, 1.35, 1.52, 1.46, 1.50,
                1.62, 1.40, 1.28, 1.18, 0.92, 0.52, 0.28, 0.16, 0.12, 0.10, 0.10, 0.10,
            ]
            wk = 0.28 if is_weekend else 1.0
        else:  # labs
            curve = [
                0.35, 0.34, 0.32, 0.32, 0.34, 0.42, 0.68, 0.98, 1.28, 1.42, 1.46, 1.40,
                1.28, 1.36, 1.38, 1.30, 1.12, 0.86, 0.62, 0.50, 0.42, 0.38, 0.36, 0.35,
            ]
            wk = 0.68 if is_weekend else 1.0
    return curve[ist_hour] * wk


def generate_campus_series(
    end_hour_utc: int | None = None,
    days: int = 60,
    seed: int = 42,
) -> tuple[list[dict[str, Any]], int]:
    """Generate deterministic 60-day hourly campus dataset with 17 labelled anomaly hours and reserved simulator slots."""
    rng = np.random.default_rng(seed)
    if end_hour_utc is None:
        # Align to current completed hour
        end_hour_utc = (int(time.time()) // 3600) * 3600 - 3600
    total_hours = days * 24
    start_hour_utc = end_hour_utc - (total_hours - 1) * 3600

    # 17 deterministic anomaly injections (hour offset from start_hour_utc, meter_code, kind, multiplier)
    # Kept well past initial 10-day baseline so causal detector catches them cleanly
    injections: dict[tuple[str, int], tuple[str, float]] = {
        # 5 electricity spikes + nighttime loads
        ("B1-F1-E", total_hours - 110): ("electricity_spike", 2.9),
        ("B1-F2-E", total_hours - 86): ("nighttime_electricity", 3.4),
        ("B2-F1-E", total_hours - 62): ("electricity_spike", 3.1),
        ("B3-F1-E", total_hours - 135): ("electricity_spike", 2.8),
        ("B4-F1-E", total_hours - 44): ("electricity_spike", 2.7),
        # 4 persistent water leaks (3 consecutive hours each = 12 anomaly hours -> total 17 labelled anomaly hours)
        ("B1-F1-W", total_hours - 96): ("possible_leak", 3.2),
        ("B1-F1-W", total_hours - 95): ("possible_leak", 3.3),
        ("B1-F1-W", total_hours - 94): ("possible_leak", 3.4),
        ("B2-F1-W", total_hours - 72): ("possible_leak", 3.1),
        ("B2-F1-W", total_hours - 71): ("possible_leak", 3.2),
        ("B2-F1-W", total_hours - 70): ("possible_leak", 3.2),
        ("B3-F1-W", total_hours - 52): ("possible_leak", 3.5),
        ("B3-F1-W", total_hours - 51): ("possible_leak", 3.6),
        ("B3-F1-W", total_hours - 50): ("possible_leak", 3.5),
        ("B4-F2-W", total_hours - 34): ("possible_leak", 3.3),
        ("B4-F2-W", total_hours - 33): ("possible_leak", 3.4),
        ("B4-F2-W", total_hours - 32): ("possible_leak", 3.4),
    }

    rows: list[dict[str, Any]] = []
    anomaly_count = 0
    for spec in CAMPUS_METERS:
        # Reserve the last 4 hourly slots on selected simulator meters so user can immediately trigger demo leaks/spikes
        reserved_tail = 4 if spec.code in RESERVED_SIM_METERS else 0
        for h_idx in range(total_hours - reserved_tail):
            ts = start_hour_utc + h_idx * 3600
            local_dt = dt.datetime.fromtimestamp(ts, tz=IST_TZ)
            day_frac = h_idx / 24.0
            seasonal = 1.0 + 0.08 * math.sin(2.0 * math.pi * day_frac / 60.0)
            diurnal = _diurnal_factor(spec.building_kind, spec.resource, local_dt.hour, local_dt.weekday() >= 5)
            noise = float(rng.normal(1.0, 0.055))
            expected = max(0.05, spec.base_load * diurnal * seasonal)
            val = max(0.0, expected * noise)
            scenario: str | None = None
            is_anom = 0

            inj = injections.get((spec.code, h_idx))
            if inj is not None:
                scenario, mult = inj
                val = expected * mult
                is_anom = 1
                anomaly_count += 1

            rows.append(
                {
                    "meter_code": spec.code,
                    "resource": spec.resource,
                    "building": spec.building_name,
                    "unit": spec.unit_name,
                    "timestamp": ts,
                    "timestamp_utc": epoch_to_iso_utc(ts),
                    "value": round(val, 3),
                    "expected": round(expected, 3),
                    "source": "simulated",
                    "scenario": scenario,
                    "is_anomaly": is_anom,
                }
            )
    return rows, anomaly_count


def seed_demo_workspace(
    db: Session,
    demo_password: str,
    *,
    days: int = 60,
    seed: int = 42,
    end_hour_utc: int | None = None,
) -> dict[str, Any]:
    """Seed the deterministic Greenview Campus DEMO workspace on a fresh database.

    Does NOT overwrite or delete existing data if communities already exist.
    """
    existing = db.execute(select(Community.id)).first()
    if existing is not None:
        return {"seeded": False, "reason": "Database already contains workspace data; existing records preserved."}

    community = Community(name="Greenview Campus (Demo)", timezone="Asia/Kolkata")
    db.add(community)
    db.flush()

    db.add(WorkspaceMode(community_id=community.id, mode="demo"))
    db.add(
        Tariff(
            community_id=community.id,
            electricity_first=5.0,
            electricity_second=7.0,
            electricity_third=9.0,
            water_per_kl=30.0,
            emission_factor=0.7,
        )
    )

    buildings_map: dict[str, Building] = {}
    floors_map: dict[tuple[int, int], Floor] = {}
    units_map: dict[tuple[int, str], Unit] = {}
    meters_map: dict[str, Meter] = {}

    for spec in CAMPUS_METERS:
        b = buildings_map.get(spec.building_name)
        if b is None:
            b = Building(community_id=community.id, name=spec.building_name, kind=spec.building_kind)
            db.add(b)
            db.flush()
            buildings_map[spec.building_name] = b

        f_key = (b.id, spec.floor_number)
        f = floors_map.get(f_key)
        if f is None:
            f = Floor(building_id=b.id, number=spec.floor_number)
            db.add(f)
            db.flush()
            floors_map[f_key] = f

        u_key = (f.id, spec.unit_name)
        u = units_map.get(u_key)
        if u is None:
            u = Unit(floor_id=f.id, name=spec.unit_name, occupants=spec.occupants)
            db.add(u)
            db.flush()
            units_map[u_key] = u

        m = Meter(unit_id=u.id, code=spec.code, resource=spec.resource)
        db.add(m)
        db.flush()
        meters_map[spec.code] = m

        db.add(Threshold(meter_id=m.id, limit=spec.threshold_limit))

    # Create 3 demo users with operator-supplied password (scrypt hashed)
    hostel_a = buildings_map["Hostel A"]
    wing_a1 = units_map[(floors_map[(hostel_a.id, 1)].id, "Wing A1")]

    admin_user = User(
        email="admin@sparkwatch.local",
        password_hash=hash_password(demo_password),
        role="admin",
        community_id=community.id,
    )
    manager_user = User(
        email="manager@sparkwatch.local",
        password_hash=hash_password(demo_password),
        role="facility_manager",
        community_id=community.id,
        building_id=hostel_a.id,
    )
    resident_user = User(
        email="resident@sparkwatch.local",
        password_hash=hash_password(demo_password),
        role="resident",
        community_id=community.id,
        building_id=hostel_a.id,
        unit_id=wing_a1.id,
    )
    db.add_all([admin_user, manager_user, resident_user])
    db.flush()

    # Generate 60-day hourly readings
    rows, anomaly_count = generate_campus_series(end_hour_utc=end_hour_utc, days=days, seed=seed)
    reading_dicts = [
        {
            "meter_id": meters_map[r["meter_code"]].id,
            "timestamp": r["timestamp"],
            "value": r["value"],
            "source": r["source"],
            "scenario": r["scenario"],
        }
        for r in rows
    ]
    if reading_dicts:
        db.execute(insert(Reading), reading_dicts)

    # Create saving goals starting 14 UTC days ago for 30 days
    today_utc = dt.datetime.now(dt.timezone.utc).date()
    goal_start = int(
        dt.datetime(today_utc.year, today_utc.month, today_utc.day, tzinfo=dt.timezone.utc).timestamp()
    ) - 14 * 86400
    db.add_all(
        [
            Goal(
                community_id=community.id,
                resource="electricity",
                reduction_target_pct=8.0,
                start=goal_start,
                days=30,
            ),
            Goal(
                community_id=community.id,
                resource="water",
                reduction_target_pct=10.0,
                start=goal_start,
                days=30,
            ),
        ]
    )

    # Seed initial alerts by running causal anomaly scan over last 7 days
    from app.ml.anomaly_detection import detect_causal_anomalies_for_meter

    max_ts = max(r["timestamp"] for r in rows) if rows else int(time.time())
    scan_from = max_ts - 7 * 86400
    by_meter: dict[str, list[tuple[int, float]]] = {}
    for r in rows:
        by_meter.setdefault(r["meter_code"], []).append((r["timestamp"], r["value"]))

    alerts_created = 0
    for spec in CAMPUS_METERS:
        m = meters_map[spec.code]
        detected = detect_causal_anomalies_for_meter(
            by_meter.get(spec.code, []), spec.resource, scan_from_ts=scan_from
        )
        seen_keys: set[tuple[int, int, str]] = set()
        for det in detected:
            key = (m.id, det.timestamp, det.kind)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            db.add(
                Alert(
                    meter_id=m.id,
                    timestamp=det.timestamp,
                    kind=det.kind,
                    severity=det.severity,
                    message=det.message,
                    value=det.value,
                    expected=det.expected,
                    status="open",
                )
            )
            alerts_created += 1

    log_audit(
        db,
        community.id,
        "system",
        "workspace_seeded",
        f"Seeded Greenview Campus (Demo) with {len(meters_map)} meters, {len(rows)} readings, {alerts_created} initial alerts.",
    )
    db.commit()
    return {
        "seeded": True,
        "community_id": community.id,
        "meters": len(meters_map),
        "readings": len(rows),
        "injected_anomalies": anomaly_count,
        "initial_alerts": alerts_created,
    }


def generate_independent_daily_forecast_dataset(
    output_dir: Path,
    *,
    seed: int = 2026,
    history_days: int = 270,
    holdout_days: int = 30,
    end_date: dt.date | None = None,
) -> dict[str, Any]:
    """Generate 270 historical days + separate 30-day holdout independent society daily CSVs."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    total_days = history_days + holdout_days
    final_date = end_date or (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=2))
    start_date = final_date - dt.timedelta(days=total_days - 1)

    history_rows: list[tuple[str, float]] = []
    holdout_rows: list[tuple[str, float]] = []

    for i in range(total_days):
        d = start_date + dt.timedelta(days=i)
        wd = d.weekday()
        doy = d.timetuple().tm_yday
        # Distinct commercial-residential society profile: weekday elevation + summer AC seasonality + gentle growth + spikes
        base = 1180.0 + 0.35 * i
        season = 210.0 * math.sin(2.0 * math.pi * (doy - 75) / 365.25)
        wd_effect = -135.0 if wd >= 5 else (35.0 if wd in (1, 2, 3) else 0.0)
        noise = float(rng.normal(0.0, 42.0))
        spike = 260.0 if i in (45, 118, 194, 240) else 0.0
        val = max(100.0, round(base + season + wd_effect + noise + spike, 2))
        if i < history_days:
            history_rows.append((d.isoformat(), val))
        else:
            holdout_rows.append((d.isoformat(), val))

    hist_path = output_dir / "custom_daily_example.csv"
    with hist_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "value"])
        w.writerows(history_rows)

    holdout_path = output_dir / "custom_daily_holdout_30d.csv"
    with holdout_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "value"])
        w.writerows(holdout_rows)

    return {
        "history_path": str(hist_path),
        "holdout_path": str(holdout_path),
        "history_days": len(history_rows),
        "holdout_days": len(holdout_rows),
        "seed": seed,
    }


MUMBAI_SITES = [
    ("Andheri Residences", "residential", 220, "MUM-AND-E", "MUM-AND-W", 34.0, 920.0),
    ("BKC Corporate Tower", "office", 310, "MUM-BKC-E", "MUM-BKC-W", 58.0, 740.0),
    ("Powai Student Hostel", "hostel", 180, "MUM-POW-E", "MUM-POW-W", 28.0, 880.0),
    ("Dadar Retail Arcade", "retail", 140, "MUM-DAD-E", "MUM-DAD-W", 44.0, 460.0),
    ("Parel Healthcare Wing", "healthcare", 160, "MUM-PAR-E", "MUM-PAR-W", 64.0, 1050.0),
    ("Chembur Mixed Society", "mixed_residential", 195, "MUM-CHE-E", "MUM-CHE-W", 31.0, 810.0),
]


def generate_mumbai_stress_dataset(
    output_dir: Path,
    *,
    year: int = 2025,
    seed: int = 108,
) -> dict[str, Any]:
    """Generate fictional 365-day hourly Mumbai stress-test dataset (12 meters, ~105k rows, climate-informed synthetic)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    start_dt = dt.datetime(year, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc)
    total_hours = 365 * 24

    # Pre-build synthetic Mumbai weather (heat peak Apr-May, monsoon Jun-Sep)
    weather_rows: list[dict[str, Any]] = []
    weather_by_hour: dict[int, tuple[float, float, float]] = {}
    for h in range(total_hours):
        ts = int((start_dt + dt.timedelta(hours=h)).timestamp())
        doy = (h // 24) + 1
        ist_h = dt.datetime.fromtimestamp(ts, tz=IST_TZ).hour
        # Synthetic Mumbai temperature, humidity, rainfall
        seasonal_temp = 29.0 + 4.8 * math.sin(2.0 * math.pi * (doy - 45) / 365.0)
        if 155 <= doy <= 270:  # monsoon cooling
            seasonal_temp -= 2.2
        temp_c = round(seasonal_temp + 3.2 * math.sin(2.0 * math.pi * (ist_h - 9) / 24.0) + float(rng.normal(0, 0.7)), 2)
        monsoon = 1.0 if 155 <= doy <= 270 else 0.0
        humidity = round(min(98.0, max(42.0, 66.0 + 22.0 * monsoon - 0.6 * (temp_c - 28.0) + float(rng.normal(0, 3.0)))), 1)
        daily_rain = round(max(0.0, float(rng.exponential(28.0))) if (monsoon and rng.random() < 0.65) else 0.0, 1)
        weather_by_hour[h] = (temp_c, humidity, daily_rain)
        weather_rows.append(
            {
                "timestamp_utc": epoch_to_iso_utc(ts),
                "temperature_c": temp_c,
                "humidity_pct": humidity,
                "daily_rainfall_mm": daily_rain,
            }
        )

    # Scheduled synthetic events: leaks, HVAC waste, tank overflow, spikes, outages, stuck readings
    # Map (meter_code, hour_idx) -> (event_id, scenario, mode, mult_or_val)
    event_specs = [
        ("EV-001", "MUM-POW-W", 1200, 1212, "subtle_leak", "mult", 1.75),
        ("EV-002", "MUM-AND-W", 2400, 2408, "large_leak", "mult", 3.4),
        ("EV-003", "MUM-BKC-E", 3100, 3118, "hvac_waste", "mult", 2.3),
        ("EV-004", "MUM-CHE-W", 4150, 4156, "tank_overflow", "mult", 3.8),
        ("EV-005", "MUM-DAD-E", 4820, 4824, "electricity_spike", "mult", 2.9),
        ("EV-006", "MUM-PAR-E", 5500, 5505, "power_interruption", "zero", 0.0),
        ("EV-007", "MUM-AND-W", 6100, 6106, "water_interruption", "zero", 0.0),
        ("EV-008", "MUM-BKC-W", 6700, 6712, "stuck_sensor", "const", 412.5),
        ("EV-009", "MUM-PAR-W", 7300, 7310, "large_leak", "mult", 3.1),
        ("EV-010", "MUM-CHE-E", 7900, 7910, "hvac_waste", "mult", 2.4),
    ]
    missing_specs = [
        ("MUM-AND-E", 2900, 2904, "sensor_outage"),
        ("MUM-BKC-E", 5100, 5104, "gateway_disconnect"),
        ("MUM-POW-W", 6900, 6904, "sensor_outage"),
    ]

    event_lookup: dict[tuple[str, int], tuple[str, str, str, float]] = {}
    events_log: list[dict[str, Any]] = []
    for ev_id, mcode, h_start, h_end, scen, mode, param in event_specs:
        for hh in range(h_start, h_end):
            event_lookup[(mcode, hh)] = (ev_id, scen, mode, param)
        events_log.append(
            {
                "event_id": ev_id,
                "meter_code": mcode,
                "start_utc": epoch_to_iso_utc(int((start_dt + dt.timedelta(hours=h_start)).timestamp())),
                "end_utc": epoch_to_iso_utc(int((start_dt + dt.timedelta(hours=h_end - 1)).timestamp())),
                "hours": h_end - h_start,
                "scenario": scen,
            }
        )

    missing_lookup: set[tuple[str, int]] = set()
    missing_log: list[dict[str, Any]] = []
    for mcode, h_start, h_end, reason in missing_specs:
        for hh in range(h_start, h_end):
            missing_lookup.add((mcode, hh))
            missing_log.append(
                {
                    "meter_code": mcode,
                    "timestamp_utc": epoch_to_iso_utc(int((start_dt + dt.timedelta(hours=hh)).timestamp())),
                    "reason": reason,
                }
            )

    meters_meta: list[dict[str, Any]] = []
    readings_path = output_dir / "mumbai_hourly_readings.csv"
    total_written = 0
    total_anomalies = 0

    with readings_path.open("w", newline="", encoding="utf-8") as rf:
        writer = csv.writer(rf)
        writer.writerow(
            [
                "meter_code",
                "timestamp_utc",
                "timestamp_ist",
                "building",
                "building_type",
                "occupants",
                "resource",
                "unit",
                "value",
                "counterfactual_normal_value",
                "is_anomaly",
                "scenario",
                "event_id",
                "temperature_c",
                "humidity_pct",
                "daily_rainfall_mm",
                "source",
            ]
        )

        for b_name, b_type, occ, e_code, w_code, e_base, w_base in MUMBAI_SITES:
            for code, resource, unit_lbl, base in (
                (e_code, "electricity", "kWh", e_base),
                (w_code, "water", "L", w_base),
            ):
                meters_meta.append(
                    {
                        "meter_code": code,
                        "building": b_name,
                        "building_type": b_type,
                        "occupants": occ,
                        "resource": resource,
                        "unit": unit_lbl,
                    }
                )
                profile_kind = "hostel" if b_type in ("residential", "hostel", "mixed_residential") else (
                    "academic" if b_type in ("office", "retail") else "labs"
                )
                for h in range(total_hours):
                    if (code, h) in missing_lookup:
                        continue
                    ts = int((start_dt + dt.timedelta(hours=h)).timestamp())
                    ist_dt = dt.datetime.fromtimestamp(ts, tz=IST_TZ)
                    temp_c, humidity, daily_rain = weather_by_hour[h]
                    diurnal = _diurnal_factor(profile_kind, resource, ist_dt.hour, ist_dt.weekday() >= 5)
                    # Climate-informed synthetic scaling (heat drives cooling electricity; summer/dry drives water)
                    climate = (
                        1.0 + max(0.0, (temp_c - 27.0) * 0.025)
                        if resource == "electricity"
                        else 1.0 + max(0.0, (temp_c - 28.0) * 0.015) - (0.04 if daily_rain > 10 else 0.0)
                    )
                    normal_val = max(0.05, base * diurnal * climate * float(rng.normal(1.0, 0.045)))
                    val = normal_val
                    is_anom = 0
                    scen = ""
                    ev_id = ""
                    ev = event_lookup.get((code, h))
                    if ev is not None:
                        ev_id, scen, mode, param = ev
                        is_anom = 1
                        total_anomalies += 1
                        if mode == "mult":
                            val = normal_val * param
                        elif mode == "zero":
                            val = 0.0
                        elif mode == "const":
                            val = param

                    writer.writerow(
                        [
                            code,
                            epoch_to_iso_utc(ts),
                            ist_dt.strftime("%Y-%m-%dT%H:%M:%S+05:30"),
                            b_name,
                            b_type,
                            occ,
                            resource,
                            unit_lbl,
                            round(val, 3),
                            round(normal_val, 3),
                            is_anom,
                            scen,
                            ev_id,
                            temp_c,
                            humidity,
                            daily_rain,
                            "simulated",
                        ]
                    )
                    total_written += 1

    with (output_dir / "meters.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["meter_code", "building", "building_type", "occupants", "resource", "unit"])
        w.writeheader()
        w.writerows(meters_meta)

    with (output_dir / "events.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["event_id", "meter_code", "start_utc", "end_utc", "hours", "scenario"])
        w.writeheader()
        w.writerows(events_log)

    with (output_dir / "missing_intervals.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["meter_code", "timestamp_utc", "reason"])
        w.writeheader()
        w.writerows(missing_log)

    with (output_dir / "weather_hourly.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["timestamp_utc", "temperature_c", "humidity_pct", "daily_rainfall_mm"])
        w.writeheader()
        w.writerows(weather_rows)

    return {
        "output_dir": str(output_dir),
        "meters": len(meters_meta),
        "readings": total_written,
        "anomalies": total_anomalies,
        "missing_intervals": len(missing_log),
        "events": len(events_log),
        "year": year,
        "seed": seed,
    }
