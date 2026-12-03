"""Reading ingestion, threshold checks, smart anomaly scanning, CSV preview/commit, simulator, and device API."""

from __future__ import annotations

import csv
import io
import math
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import CSV_MAX_CHARS, CSV_MAX_ROWS
from app.ml.anomaly_detection import (
    detect_causal_anomalies_for_meter,
    evaluate_online_anomaly,
)
from app.models import Alert, DeviceKey, Meter, Reading, Threshold
from app.security import ActorContext, get_authorized_meter_rows, hash_device_key, verify_meter_access
from app.services import epoch_to_iso_utc, parse_hourly_utc_timestamp, utc_now_epoch


def evaluate_threshold_alert(db: Session, meter: Meter, ts: int, value: float) -> Alert | None:
    """Create a deduplicated threshold alert if reading exceeds configured positive meter limit."""
    threshold = db.get(Threshold, meter.id)
    if threshold is None or value <= threshold.limit:
        return None

    existing = db.execute(
        select(Alert).where(
            Alert.meter_id == meter.id,
            Alert.timestamp == ts,
            Alert.kind == "threshold_exceeded",
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    ratio = value / max(threshold.limit, 0.01)
    severity = "critical" if ratio >= 1.5 else "high"
    unit_lbl = "kWh" if meter.resource == "electricity" else "L"
    alert = Alert(
        meter_id=meter.id,
        timestamp=ts,
        kind="threshold_exceeded",
        severity=severity,
        message=(
            f"Hourly consumption {value:.2f} {unit_lbl} exceeded configured limit "
            f"{threshold.limit:.2f} {unit_lbl} on meter {meter.code}."
        ),
        value=round(value, 4),
        expected=round(threshold.limit, 4),
        status="open",
    )
    db.add(alert)
    return alert


def run_smart_anomaly_scan(
    db: Session,
    actor: ActorContext,
    *,
    days: int = 7,
    meter_id: int | None = None,
) -> dict[str, Any]:
    """Run bounded causal anomaly scan across authorized meters and persist deduplicated alerts."""
    days = max(1, min(int(days), 90))
    meter_rows = get_authorized_meter_rows(db, actor, meter_id=meter_id)
    now = utc_now_epoch()
    scan_from = ((now // 3600) * 3600) - days * 86400
    history_from = scan_from - 90 * 86400  # bounded 90-day causal lookback before scan window

    created_count = 0
    detected_total = 0

    for m, _u, _f, _b in meter_rows:
        pts = list(
            db.execute(
                select(Reading.timestamp, Reading.value)
                .where(
                    Reading.meter_id == m.id,
                    Reading.timestamp >= history_from,
                    Reading.timestamp <= now,
                )
                .order_by(Reading.timestamp.asc())
            ).all()
        )
        if not pts:
            continue

        detected = detect_causal_anomalies_for_meter(
            [(int(t), float(v)) for t, v in pts],
            m.resource,
            scan_from_ts=scan_from,
        )
        detected_total += len(detected)

        existing_keys = set(
            db.execute(
                select(Alert.timestamp, Alert.kind).where(
                    Alert.meter_id == m.id, Alert.timestamp >= scan_from
                )
            ).all()
        )
        for det in detected:
            if (det.timestamp, det.kind) in existing_keys:
                continue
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
            existing_keys.add((det.timestamp, det.kind))
            created_count += 1

    db.commit()
    return {
        "meters_scanned": len(meter_rows),
        "days": days,
        "detected": detected_total,
        "alerts_created": created_count,
    }


def validate_csv_readings_batch(
    db: Session,
    actor: ActorContext,
    csv_text: str,
) -> dict[str, Any]:
    """Dry-run validate a `meter_id,timestamp,value` CSV batch without persisting any rows."""
    if len(csv_text) > CSV_MAX_CHARS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"CSV exceeds maximum size of {CSV_MAX_CHARS:,} characters.",
        )

    cleaned = csv_text.lstrip("\ufeff")
    reader = csv.reader(io.StringIO(cleaned))
    try:
        header = next(reader)
    except StopIteration:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="CSV is empty.")

    normalized_header = [c.strip() for c in header]
    if normalized_header != ["meter_id", "timestamp", "value"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="CSV header must be exactly: meter_id,timestamp,value",
        )

    authorized_rows = get_authorized_meter_rows(db, actor)
    auth_meters = {r[0].id: r[0] for r in authorized_rows}

    errors: list[dict[str, Any]] = []
    valid_rows: list[dict[str, Any]] = []
    seen_in_file: set[tuple[int, int]] = set()
    total_rows = 0

    raw_entries: list[tuple[int, int, int, float]] = []  # (line_no, meter_id, ts, value)
    for line_no, cols in enumerate(reader, start=2):
        if not cols or all(not c.strip() for c in cols):
            continue
        total_rows += 1
        if total_rows > CSV_MAX_ROWS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"CSV exceeds maximum of {CSV_MAX_ROWS:,} data rows.",
            )
        if len(cols) != 3:
            errors.append({"row": line_no, "error": "Expected exactly 3 columns (meter_id,timestamp,value)."})
            continue

        raw_mid, raw_ts, raw_val = cols[0].strip(), cols[1].strip(), cols[2].strip()
        try:
            mid = int(raw_mid)
        except ValueError:
            errors.append({"row": line_no, "error": f"Invalid integer meter_id '{raw_mid}'."})
            continue
        if mid not in auth_meters:
            errors.append({"row": line_no, "error": f"Meter {mid} is not found or outside authorized scope."})
            continue

        try:
            ts = parse_hourly_utc_timestamp(raw_ts, allow_future=False)
        except ValueError as exc:
            errors.append({"row": line_no, "error": str(exc)})
            continue

        try:
            val = float(raw_val)
        except ValueError:
            errors.append({"row": line_no, "error": f"Non-numeric value '{raw_val}'."})
            continue
        if not math.isfinite(val) or val < 0:
            errors.append({"row": line_no, "error": "Value must be finite and non-negative."})
            continue

        pair = (mid, ts)
        if pair in seen_in_file:
            errors.append({"row": line_no, "error": f"Duplicate (meter_id={mid}, timestamp={raw_ts}) inside CSV file."})
            continue
        seen_in_file.add(pair)
        raw_entries.append((line_no, mid, ts, val))

    # Check existing DB intervals for all parsed pairs
    existing_pairs: set[tuple[int, int]] = set()
    if raw_entries:
        candidate_mids = list({e[1] for e in raw_entries})
        min_ts = min(e[2] for e in raw_entries)
        max_ts = max(e[2] for e in raw_entries)
        existing_pairs = set(
            db.execute(
                select(Reading.meter_id, Reading.timestamp).where(
                    Reading.meter_id.in_(candidate_mids),
                    Reading.timestamp >= min_ts,
                    Reading.timestamp <= max_ts,
                )
            ).all()
        )

    for line_no, mid, ts, val in raw_entries:
        if (mid, ts) in existing_pairs:
            errors.append(
                {
                    "row": line_no,
                    "error": f"Interval already exists for meter {mid} at {epoch_to_iso_utc(ts)} (overwrite forbidden).",
                }
            )
            continue
        m = auth_meters[mid]
        valid_rows.append(
            {
                "row": line_no,
                "meter_id": mid,
                "meter_code": m.code,
                "resource": m.resource,
                "timestamp": ts,
                "timestamp_utc": epoch_to_iso_utc(ts),
                "value": round(val, 4),
            }
        )

    return {
        "total_rows": total_rows,
        "valid_count": len(valid_rows),
        "error_count": len(errors),
        "can_commit": total_rows > 0 and len(errors) == 0,
        "errors": errors[:100],
        "preview_rows": valid_rows[:25],
        "_validated_rows": valid_rows,
    }


def commit_csv_readings_batch(db: Session, actor: ActorContext, csv_text: str) -> dict[str, Any]:
    """Revalidate entire CSV batch and commit atomically; reject batch with zero partial writes on any error."""
    result = validate_csv_readings_batch(db, actor, csv_text)
    if result["total_rows"] == 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="CSV contains no data rows.")
    if result["error_count"] > 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": f"Batch rejected atomically due to {result['error_count']} validation error(s). No rows written.",
                "errors": result["errors"],
            },
        )

    validated = result["_validated_rows"]
    meters_by_id = {r[0].id: r[0] for r in get_authorized_meter_rows(db, actor)}
    alerts_triggered = 0

    try:
        for row in validated:
            r_obj = Reading(
                meter_id=row["meter_id"],
                timestamp=row["timestamp"],
                value=row["value"],
                source="csv",
                scenario=None,
            )
            db.add(r_obj)
            if evaluate_threshold_alert(db, meters_by_id[row["meter_id"]], row["timestamp"], row["value"]):
                alerts_triggered += 1
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Batch rejected due to duplicate interval conflict during commit. No rows written.",
        ) from exc

    return {
        "imported": len(validated),
        "alerts_triggered": alerts_triggered,
        "source": "csv",
    }


def run_demo_simulator_event(
    db: Session,
    actor: ActorContext,
    meter_id: int,
    scenario: str,
) -> dict[str, Any]:
    """Insert realistic simulated reading(s) into empty past hourly slots on DEMO workspaces only."""
    if actor.workspace_mode != "demo":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Simulation is strictly disabled on REAL workspaces.",
        )

    meter, _unit, _floor, _bldg = verify_meter_access(db, actor, meter_id)
    if scenario == "leak" and meter.resource != "water":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Possible leak scenario is only valid for water meters.",
        )

    # Search backwards over the last 72 completed past hours for empty slot(s) (never overwrite, never future)
    now_hour = (utc_now_epoch() // 3600) * 3600
    lookback_start = now_hour - 72 * 3600
    existing_ts = set(
        db.execute(
            select(Reading.timestamp).where(
                Reading.meter_id == meter.id,
                Reading.timestamp >= lookback_start,
                Reading.timestamp <= now_hour,
            )
        ).scalars().all()
    )

    slots_needed = 3 if scenario == "leak" else 1
    chosen_slots: list[int] | None = None

    # Prefer the earliest consecutive empty slots near the tail so consecutive leak flows chronologically
    candidate_hours = [lookback_start + i * 3600 for i in range(73)]  # ascending up to now_hour
    # Scan from most recent backwards to find recent empty window
    for end_idx in range(len(candidate_hours) - 1, slots_needed - 2, -1):
        window = candidate_hours[end_idx - slots_needed + 1 : end_idx + 1]
        if all(t not in existing_ts for t in window):
            chosen_slots = window
            break

    if not chosen_slots:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"No {slots_needed} consecutive empty past hourly slot(s) available in the last 72 hours "
                f"for meter {meter.code}. Simulator never overwrites existing intervals or writes future timestamps."
            ),
        )

    # Compute realistic baseline from meter's existing history
    recent_vals = list(
        db.execute(
            select(Reading.value)
            .where(Reading.meter_id == meter.id)
            .order_by(Reading.timestamp.desc())
            .limit(168)
        ).scalars().all()
    )
    baseline = (sum(recent_vals) / len(recent_vals)) if recent_vals else (20.0 if meter.resource == "electricity" else 480.0)
    baseline = max(baseline, 5.0 if meter.resource == "electricity" else 120.0)

    created_readings: list[dict[str, Any]] = []
    for idx, ts in enumerate(chosen_slots):
        if scenario == "normal":
            val = round(baseline * 1.02, 3)
        elif scenario == "spike":
            val = round(baseline * 3.15, 3)
        else:  # leak (3 consecutive elevated hours)
            val = round(baseline * (3.25 + 0.12 * idx), 3)

        reading = Reading(
            meter_id=meter.id,
            timestamp=ts,
            value=val,
            source="simulated",
            scenario=scenario,
        )
        db.add(reading)
        db.flush()
        evaluate_threshold_alert(db, meter, ts, val)
        created_readings.append(
            {
                "id": reading.id,
                "meter_id": meter.id,
                "meter_code": meter.code,
                "resource": meter.resource,
                "timestamp": ts,
                "timestamp_utc": epoch_to_iso_utc(ts),
                "value": val,
                "source": "simulated",
                "scenario": scenario,
            }
        )

    db.commit()
    scan_res = run_smart_anomaly_scan(db, actor, days=7, meter_id=meter.id)
    return {
        "meter_id": meter.id,
        "meter_code": meter.code,
        "scenario": scenario,
        "readings_inserted": created_readings,
        "scan": scan_res,
    }


def ingest_device_reading(
    db: Session,
    raw_device_key: str | None,
    raw_timestamp: str,
    value: float,
) -> dict[str, Any]:
    """Authenticate meter-scoped X-Device-Key, enforce idempotency/conflict, persist reading, run threshold + online anomaly check."""
    if not raw_device_key or not raw_device_key.strip():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-Device-Key header.")

    digest = hash_device_key(raw_device_key.strip())
    dev_key = db.execute(select(DeviceKey).where(DeviceKey.digest == digest)).scalar_one_or_none()
    if dev_key is None or dev_key.revoked:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked device key.")

    meter = db.get(Meter, dev_key.meter_id)
    if meter is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Device key meter no longer exists.")

    try:
        ts = parse_hourly_utc_timestamp(raw_timestamp, allow_future=False)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    now = utc_now_epoch()
    dev_key.last_seen = now

    existing = db.execute(
        select(Reading).where(Reading.meter_id == meter.id, Reading.timestamp == ts)
    ).scalar_one_or_none()

    if existing is not None:
        if existing.source == "device" and abs(existing.value - value) <= 1e-6:
            db.commit()
            return {
                "status": "idempotent_duplicate",
                "reading_id": existing.id,
                "meter_id": meter.id,
                "meter_code": meter.code,
                "timestamp": existing.timestamp,
                "timestamp_utc": epoch_to_iso_utc(existing.timestamp),
                "value": existing.value,
                "source": existing.source,
                "alerts_created": 0,
            }
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Interval already exists with a different value or source; overwrite rejected.",
        )

    reading = Reading(
        meter_id=meter.id,
        timestamp=ts,
        value=round(value, 4),
        source="device",
        scenario=None,
    )
    db.add(reading)
    db.flush()

    alerts_created = 0
    if evaluate_threshold_alert(db, meter, ts, value) is not None:
        alerts_created += 1

    # Lightweight causal online statistical detector on prior 60 days
    prior_pts = list(
        db.execute(
            select(Reading.timestamp, Reading.value)
            .where(
                Reading.meter_id == meter.id,
                Reading.timestamp < ts,
                Reading.timestamp >= ts - 60 * 86400,
            )
            .order_by(Reading.timestamp.asc())
        ).all()
    )
    online_det = evaluate_online_anomaly(
        [(int(t), float(v)) for t, v in prior_pts], ts, value, meter.resource
    )
    if online_det is not None:
        exists_alert = db.execute(
            select(Alert.id).where(
                Alert.meter_id == meter.id,
                Alert.timestamp == ts,
                Alert.kind == online_det.kind,
            )
        ).first()
        if exists_alert is None:
            db.add(
                Alert(
                    meter_id=meter.id,
                    timestamp=online_det.timestamp,
                    kind=online_det.kind,
                    severity=online_det.severity,
                    message=online_det.message,
                    value=online_det.value,
                    expected=online_det.expected,
                    status="open",
                )
            )
            alerts_created += 1

    db.commit()
    return {
        "status": "accepted",
        "reading_id": reading.id,
        "meter_id": meter.id,
        "meter_code": meter.code,
        "timestamp": ts,
        "timestamp_utc": epoch_to_iso_utc(ts),
        "value": reading.value,
        "source": "device",
        "alerts_created": alerts_created,
    }
