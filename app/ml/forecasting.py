"""Adaptive society-specific and independent custom-CSV 30-day forecasting engine."""

from __future__ import annotations

import csv
import datetime as dt
import io
import math
from collections import defaultdict
from typing import Any, Sequence

import numpy as np
from sklearn.ensemble import RandomForestRegressor

from app.config import (
    CUSTOM_FORECAST_MAX_BYTES,
    CUSTOM_FORECAST_MAX_DAILY_ROWS,
    CUSTOM_FORECAST_MAX_HOURLY_ROWS,
)
from app.ml.feature_engineering import build_calendar_features

MIN_COMPLETE_DAYS = 14
MIN_TRAIN_DAYS_FOR_ML = 14
FORECAST_HORIZON_DAYS = 30
MIN_RESIDUALS_FOR_BAND = 20

VALID_ELECTRICITY_UNITS = {"kwh"}
VALID_WATER_UNITS = {"l", "litre", "litres", "liter", "liters"}
KNOWN_MEASUREMENT_UNITS = VALID_ELECTRICITY_UNITS | VALID_WATER_UNITS | {
    "wh", "mwh", "kl", "m3", "gal", "gallon", "gallons", "btu", "kw", "w", "ml",
}


class CustomForecastError(ValueError):
    """Raised when an uploaded custom CSV violates format, integrity, or resource rules."""


def _weekday_baseline_predict(
    train_dates: Sequence[dt.date],
    train_values: Sequence[float],
    target_dates: Sequence[dt.date],
) -> np.ndarray:
    """Candidate 1: historical weekday average over last 56 observations, fallback to last 28 mean."""
    recent_56_d = list(train_dates[-56:])
    recent_56_v = list(train_values[-56:])
    by_wd: dict[int, list[float]] = defaultdict(list)
    for d, v in zip(recent_56_d, recent_56_v):
        by_wd[d.weekday()].append(float(v))
    fallback_mean = float(np.mean(train_values[-28:])) if len(train_values) > 0 else 0.0
    preds = []
    for td in target_dates:
        bucket = by_wd.get(td.weekday())
        val = float(np.mean(bucket)) if bucket else fallback_mean
        preds.append(max(0.0, val))
    return np.asarray(preds, dtype=float)


def _rf_predict(
    train_dates: Sequence[dt.date],
    train_values: Sequence[float],
    target_dates: Sequence[dt.date],
    origin_date: dt.date,
) -> np.ndarray:
    """Candidate 2: RandomForestRegressor (64 trees, max_depth=6, min_samples_leaf=2, seed=42)."""
    x_train = build_calendar_features(train_dates, origin_date)
    y_train = np.asarray(train_values, dtype=float)
    x_target = build_calendar_features(target_dates, origin_date)
    model = RandomForestRegressor(
        n_estimators=64,
        max_depth=6,
        min_samples_leaf=2,
        random_state=42,
        n_jobs=1,
    )
    model.fit(x_train, y_train)
    raw_preds = model.predict(x_target)
    return np.maximum(0.0, raw_preds)


def _error_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> tuple[float, float, float | None]:
    errors = y_true - y_pred
    abs_err = np.abs(errors)
    mae = float(np.mean(abs_err))
    rmse = float(np.sqrt(np.mean(errors ** 2)))
    actual_sum = float(np.sum(np.abs(y_true)))
    wape = float(np.sum(abs_err) / actual_sum) if actual_sum > 0 else None
    return mae, rmse, wape


def run_forecast_pipeline(
    daily_totals: dict[dt.date, float],
    *,
    incomplete_days: int = 0,
    today_utc: dt.date | None = None,
) -> dict[str, Any]:
    """Train & evaluate chronologically on sorted actual dates and forecast next 30 calendar days."""
    today = today_utc or dt.datetime.now(dt.timezone.utc).date()
    sorted_dates = sorted(daily_totals.keys())
    n = len(sorted_dates)

    if n < MIN_COMPLETE_DAYS:
        training_start = sorted_dates[0].isoformat() if sorted_dates else None
        training_end = sorted_dates[-1].isoformat() if sorted_dates else None
        missing_days = (
            ((sorted_dates[-1] - sorted_dates[0]).days + 1 - n) if n >= 2 else 0
        )
        stale_days = max(0, (today - sorted_dates[-1]).days - 1) if sorted_dates else None
        return {
            "available": False,
            "reason": (
                f"Insufficient complete historical days ({n} complete days found; minimum {MIN_COMPLETE_DAYS} required, "
                "60-90+ recommended). No fabricated forecast generated."
            ),
            "model": None,
            "test_mae": None,
            "test_rmse": None,
            "test_wape": None,
            "validation_mae": None,
            "candidate_scores": {},
            "training_days": n,
            "missing_days": missing_days,
            "incomplete_days": incomplete_days,
            "stale_days": stale_days,
            "training_start": training_start,
            "training_end": training_end,
            "forecast_dates": [],
            "next_days": [],
            "lower": None,
            "upper": None,
            "total": None,
            "test_days": 0,
            "interval_note": "Forecast unavailable due to cold start / incomplete history.",
            "origin_note": "No forecast origin available.",
        }

    values = [float(daily_totals[d]) for d in sorted_dates]
    origin_date = sorted_dates[0]
    span_days = (sorted_dates[-1] - sorted_dates[0]).days + 1
    missing_days = max(0, span_days - n)
    stale_days = max(0, (today - sorted_dates[-1]).days - 1)

    holdout = max(7, math.floor(0.15 * n))
    # Ensure train + val + test fits cleanly
    if n - 2 * holdout >= MIN_TRAIN_DAYS_FOR_ML:
        train_end = n - 2 * holdout
        val_end = n - holdout
        train_d, train_v = sorted_dates[:train_end], values[:train_end]
        val_d, val_v = sorted_dates[train_end:val_end], values[train_end:val_end]
        test_d, test_v = sorted_dates[val_end:], values[val_end:]

        val_true = np.asarray(val_v, dtype=float)
        val_pred_base = _weekday_baseline_predict(train_d, train_v, val_d)
        val_pred_rf = _rf_predict(train_d, train_v, val_d, origin_date)

        base_val_mae, _, _ = _error_metrics(val_true, val_pred_base)
        rf_val_mae, _, _ = _error_metrics(val_true, val_pred_rf)

        candidate_scores = {
            "weekday_baseline_val_mae": round(base_val_mae, 4),
            "random_forest_val_mae": round(rf_val_mae, 4),
        }
        if rf_val_mae < base_val_mae:
            selected_model = "random_forest"
            validation_mae = rf_val_mae
        else:
            selected_model = "weekday_baseline"
            validation_mae = base_val_mae

        # Refit winner on train + val, evaluate on untouched final test holdout
        fit_d, fit_v = sorted_dates[:val_end], values[:val_end]
        test_true = np.asarray(test_v, dtype=float)
        if selected_model == "random_forest":
            test_pred = _rf_predict(fit_d, fit_v, test_d, origin_date)
        else:
            test_pred = _weekday_baseline_predict(fit_d, fit_v, test_d)
    else:
        # Insufficient training observations for 3-way ML selection -> chronological holdout on baseline
        test_len = min(holdout, max(3, n // 4))
        fit_end = n - test_len
        fit_d, fit_v = sorted_dates[:fit_end], values[:fit_end]
        test_d, test_v = sorted_dates[fit_end:], values[fit_end:]
        selected_model = "weekday_baseline"
        test_true = np.asarray(test_v, dtype=float)
        test_pred = _weekday_baseline_predict(fit_d, fit_v, test_d)
        validation_mae = None
        candidate_scores = {
            "weekday_baseline_val_mae": None,
            "random_forest_val_mae": None,
            "selection_note": "Fewer than 14 initial training observations before validation/test split; defaulted to weekday_baseline.",
        }

    test_mae, test_rmse, test_wape = _error_metrics(test_true, test_pred)
    test_residuals = np.abs(test_true - test_pred)

    # Final refit on all N complete historical days
    last_hist_date = sorted_dates[-1]
    future_dates = [last_hist_date + dt.timedelta(days=i) for i in range(1, FORECAST_HORIZON_DAYS + 1)]
    if selected_model == "random_forest":
        final_preds = _rf_predict(sorted_dates, values, future_dates, origin_date)
    else:
        final_preds = _weekday_baseline_predict(sorted_dates, values, future_dates)

    next_days = [round(float(x), 3) for x in final_preds]
    total_pred = round(float(np.sum(final_preds)), 3)

    if len(test_residuals) >= MIN_RESIDUALS_FOR_BAND:
        p90 = float(np.percentile(test_residuals, 90))
        lower = [round(max(0.0, float(x) - p90), 3) for x in final_preds]
        upper = [round(float(x) + p90, 3) for x in final_preds]
        interval_note = (
            f"Descriptive 90th-percentile absolute holdout residual band (+/- {p90:.2f}) computed from "
            f"{len(test_residuals)} untouched test days (not a guaranteed confidence interval)."
        )
    else:
        lower = None
        upper = None
        interval_note = (
            f"Descriptive residual band unavailable ({len(test_residuals)} untouched test days; "
            f"requires >= {MIN_RESIDUALS_FOR_BAND} holdout residuals)."
        )

    origin_note = (
        f"Forecast starts {future_dates[0].isoformat()} (immediately after latest complete UTC day "
        f"{last_hist_date.isoformat()})."
    )
    if stale_days > 0:
        origin_note += f" History is {stale_days} day(s) behind current UTC date."

    return {
        "available": True,
        "reason": None,
        "model": selected_model,
        "test_mae": round(test_mae, 4),
        "test_rmse": round(test_rmse, 4),
        "test_wape": round(test_wape, 6) if test_wape is not None else None,
        "validation_mae": round(validation_mae, 4) if validation_mae is not None else None,
        "candidate_scores": candidate_scores,
        "training_days": n,
        "missing_days": missing_days,
        "incomplete_days": incomplete_days,
        "stale_days": stale_days,
        "training_start": sorted_dates[0].isoformat(),
        "training_end": last_hist_date.isoformat(),
        "forecast_dates": [d.isoformat() for d in future_dates],
        "next_days": next_days,
        "lower": lower,
        "upper": upper,
        "total": total_pred,
        "test_days": len(test_d),
        "interval_note": interval_note,
        "origin_note": origin_note,
    }


def build_society_daily_series(
    readings: Sequence[tuple[int, int, float]],
    expected_meter_ids: Sequence[int],
    *,
    today_utc: dt.date | None = None,
) -> tuple[dict[dt.date, float], int]:
    """Group hourly readings into complete past UTC days across ALL expected meters (24 hours each).

    Args:
        readings: sequence of (meter_id, timestamp_utc, value).
        expected_meter_ids: all registered meters in the selected scope & resource (even if nonreporting).
    Returns:
        (complete_daily_totals, incomplete_day_count)
    """
    today = today_utc or dt.datetime.now(dt.timezone.utc).date()
    expected_set = set(expected_meter_ids)
    if not expected_set:
        return {}, 0

    day_meter_hours: dict[dt.date, dict[int, set[int]]] = defaultdict(lambda: defaultdict(set))
    day_totals: dict[dt.date, float] = defaultdict(float)

    for meter_id, ts, val in readings:
        if meter_id not in expected_set:
            continue
        d_utc = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
        day = d_utc.date()
        if day >= today:
            continue  # exclude current partial day & future
        day_meter_hours[day][meter_id].add(d_utc.hour)
        day_totals[day] += float(val)

    complete: dict[dt.date, float] = {}
    incomplete_count = 0
    for day, m_map in sorted(day_meter_hours.items()):
        if len(m_map) == len(expected_set) and all(len(m_map[mid]) == 24 for mid in expected_set):
            complete[day] = round(day_totals[day], 4)
        else:
            incomplete_count += 1
    return complete, incomplete_count


def _parse_iso_utc_hour_strict(raw: str) -> dt.datetime:
    text = raw.strip()
    if not text:
        raise CustomForecastError("Empty timestamp_utc encountered.")
    normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = dt.datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise CustomForecastError(f"Invalid timestamp '{raw}'.") from exc
    if parsed.tzinfo is None:
        raise CustomForecastError(f"Timestamp '{raw}' is missing an explicit timezone (must include Z or offset).")
    utc_dt = parsed.astimezone(dt.timezone.utc)
    if utc_dt.minute != 0 or utc_dt.second != 0 or utc_dt.microsecond != 0:
        raise CustomForecastError(f"Timestamp '{raw}' is not hour-aligned in UTC.")
    return utc_dt


def _validate_measurement_unit(raw_unit: str, resource: str) -> None:
    u = raw_unit.strip().lower()
    if not u:
        return
    if resource == "electricity" and u not in VALID_ELECTRICITY_UNITS:
        raise CustomForecastError(
            f"Incompatible measurement unit '{raw_unit}' for electricity (expected kWh)."
        )
    if resource == "water" and u not in VALID_WATER_UNITS:
        raise CustomForecastError(
            f"Incompatible measurement unit '{raw_unit}' for water (expected L)."
        )


def parse_and_forecast_custom_csv(
    csv_text: str,
    resource: str,
    building: str | None = None,
    *,
    today_utc: dt.date | None = None,
) -> dict[str, Any]:
    """Parse an uploaded daily or hourly CSV independently (no DB writes) and run adaptive forecasting."""
    if resource not in ("electricity", "water"):
        raise CustomForecastError("Resource must be 'electricity' or 'water'.")
    raw_bytes = csv_text.encode("utf-8")
    if len(raw_bytes) > CUSTOM_FORECAST_MAX_BYTES:
        raise CustomForecastError(f"CSV exceeds maximum allowed size ({CUSTOM_FORECAST_MAX_BYTES // (1024 * 1024)} MB).")

    today = today_utc or dt.datetime.now(dt.timezone.utc).date()
    now_utc = dt.datetime.now(dt.timezone.utc)
    if today_utc is not None:
        now_utc = dt.datetime(today.year, today.month, today.day, 23, 59, 59, tzinfo=dt.timezone.utc)

    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise CustomForecastError("CSV file has no header row.")

    headers_map = {h.strip().lower(): h for h in reader.fieldnames if h is not None}
    header_set = set(headers_map.keys())
    unit_label = "kWh" if resource == "electricity" else "L"
    building_filter = building.strip() if building and building.strip() else None

    # Detect Daily vs Hourly format
    is_daily = "date" in header_set and "value" in header_set and "timestamp_utc" not in header_set
    meter_col_key = next((k for k in ("meter_code", "meter", "meter_id") if k in header_set), None)
    is_hourly = "timestamp_utc" in header_set and "value" in header_set and meter_col_key is not None

    if not is_daily and not is_hourly:
        raise CustomForecastError(
            "Unsupported CSV format. Expected Daily ('date,value') or Hourly "
            "('timestamp_utc,meter_code|meter|meter_id,resource,value[,building,unit]')."
        )

    if is_daily:
        daily_totals: dict[dt.date, float] = {}
        row_count = 0
        date_col = headers_map["date"]
        val_col = headers_map["value"]
        res_col = headers_map.get("resource")
        m_unit_col = headers_map.get("measurement_unit") or headers_map.get("unit")

        for idx, row in enumerate(reader, start=2):
            row_count += 1
            if row_count > CUSTOM_FORECAST_MAX_DAILY_ROWS:
                raise CustomForecastError(
                    f"Daily CSV exceeds maximum row limit of {CUSTOM_FORECAST_MAX_DAILY_ROWS} rows."
                )
            if res_col:
                row_res = (row.get(res_col) or "").strip().lower()
                if row_res and row_res != resource:
                    continue
            if m_unit_col:
                raw_u = (row.get(m_unit_col) or "").strip()
                if raw_u:
                    _validate_measurement_unit(raw_u, resource)

            raw_d = (row.get(date_col) or "").strip()
            try:
                d = dt.date.fromisoformat(raw_d)
            except ValueError as exc:
                raise CustomForecastError(f"Row {idx}: invalid ISO date '{raw_d}'.") from exc
            if d >= today:
                raise CustomForecastError(
                    f"Row {idx}: daily date '{raw_d}' is today or in the future; provide completed historical days only."
                )
            if d in daily_totals:
                raise CustomForecastError(f"Row {idx}: duplicate date '{raw_d}' in daily CSV.")

            raw_v = (row.get(val_col) or "").strip()
            try:
                val = float(raw_v)
            except ValueError as exc:
                raise CustomForecastError(f"Row {idx}: non-numeric value '{raw_v}'.") from exc
            if not math.isfinite(val) or val < 0:
                raise CustomForecastError(f"Row {idx}: value must be finite and non-negative.")

            daily_totals[d] = val

        result = run_forecast_pipeline(daily_totals, incomplete_days=0, today_utc=today)
        result.update(
            {
                "resource": resource,
                "unit": unit_label,
                "source": "custom_upload_not_saved",
                "building": building_filter,
                "format": "daily",
                "meter_count": 1 if daily_totals else 0,
            }
        )
        return result

    # Hourly CSV mode
    assert meter_col_key is not None
    ts_col = headers_map["timestamp_utc"]
    meter_col = headers_map[meter_col_key]
    val_col = headers_map["value"]
    res_col = headers_map.get("resource")
    bldg_col = headers_map.get("building")
    meas_unit_col = headers_map.get("measurement_unit")
    unit_col = headers_map.get("unit")

    # Determine whether `unit` column holds measurement units (e.g., kWh/L) or location names (V3 report export)
    # In V3 report exports: columns are `timestamp_utc,building,unit,meter,resource,value,source`
    is_v3_report_export = (
        unit_col is not None
        and meas_unit_col is None
        and "meter" in header_set
        and "building" in header_set
        and "source" in header_set
    )

    if building_filter and not bldg_col:
        raise CustomForecastError("Building filter specified, but CSV has no 'building' column.")

    seen_meter_hour: set[tuple[str, int]] = set()
    selected_meters: set[str] = set()
    day_meter_hours: dict[dt.date, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    day_totals: dict[dt.date, float] = defaultdict(float)

    row_count = 0
    for idx, row in enumerate(reader, start=2):
        row_count += 1
        if row_count > CUSTOM_FORECAST_MAX_HOURLY_ROWS:
            raise CustomForecastError(
                f"Hourly CSV exceeds maximum row limit of {CUSTOM_FORECAST_MAX_HOURLY_ROWS} rows."
            )

        meter_id_str = (row.get(meter_col) or "").strip()
        if not meter_id_str:
            raise CustomForecastError(f"Row {idx}: missing meter identifier.")

        if res_col:
            row_res = (row.get(res_col) or "").strip().lower()
            if not row_res:
                raise CustomForecastError(f"Row {idx}: missing resource value.")
            if row_res not in ("electricity", "water"):
                raise CustomForecastError(f"Row {idx}: unsupported resource '{row_res}'.")
            if row_res != resource:
                continue

        if building_filter and bldg_col:
            row_bldg = (row.get(bldg_col) or "").strip()
            if row_bldg.lower() != building_filter.lower():
                continue

        # Validate measurement unit if present
        if meas_unit_col:
            _validate_measurement_unit(row.get(meas_unit_col) or "", resource)
        elif unit_col and not is_v3_report_export:
            raw_u = (row.get(unit_col) or "").strip()
            if raw_u:
                # If it looks like a measurement unit OR any non-location unit column, validate strictly
                # Wait: even if someone passes a bogus unit like "gallons" or "kWh" for water, reject it!
                # Only skip if it clearly matches V3 report export structure (already excluded above).
                _validate_measurement_unit(raw_u, resource)

        utc_dt = _parse_iso_utc_hour_strict(row.get(ts_col) or "")
        if utc_dt > now_utc:
            raise CustomForecastError(f"Row {idx}: timestamp '{row.get(ts_col)}' is in the future.")

        ts_epoch = int(utc_dt.timestamp())
        pair = (meter_id_str, ts_epoch)
        if pair in seen_meter_hour:
            raise CustomForecastError(
                f"Row {idx}: duplicate meter/timestamp ({meter_id_str}, {row.get(ts_col)})."
            )
        seen_meter_hour.add(pair)

        raw_v = (row.get(val_col) or "").strip()
        try:
            val = float(raw_v)
        except ValueError as exc:
            raise CustomForecastError(f"Row {idx}: non-numeric value '{raw_v}'.") from exc
        if not math.isfinite(val) or val < 0:
            raise CustomForecastError(f"Row {idx}: value must be finite and non-negative.")

        selected_meters.add(meter_id_str)
        day = utc_dt.date()
        if day < today:
            day_meter_hours[day][meter_id_str].add(utc_dt.hour)
            day_totals[day] += val

    complete_daily: dict[dt.date, float] = {}
    incomplete_days = 0
    if selected_meters:
        for day, m_map in sorted(day_meter_hours.items()):
            if len(m_map) == len(selected_meters) and all(len(m_map[m]) == 24 for m in selected_meters):
                complete_daily[day] = round(day_totals[day], 4)
            else:
                incomplete_days += 1

    result = run_forecast_pipeline(complete_daily, incomplete_days=incomplete_days, today_utc=today)
    if selected_meters:
        note_extra = (
            f" All {len(selected_meters)} selected meter(s) are assumed active across the uploaded period."
        )
        result["origin_note"] = (result.get("origin_note") or "") + note_extra
    result.update(
        {
            "resource": resource,
            "unit": unit_label,
            "source": "custom_upload_not_saved",
            "building": building_filter,
            "format": "hourly",
            "meter_count": len(selected_meters),
        }
    )
    return result
