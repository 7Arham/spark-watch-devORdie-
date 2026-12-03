"""Chronological ML evaluation CLI (`python -m app.ml.training`).

Evaluates the causal anomaly detector (precision, recall, F1, confusion matrix) and
adaptive forecasting pipeline (MAE, RMSE, WAPE vs weekday baseline) on generated
synthetic datasets and writes honest metrics to `trained_models/evaluation.json`.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from app import __version__
from app.config import BASE_DIR
from app.data_generator import (
    CAMPUS_METERS,
    generate_campus_series,
    generate_independent_daily_forecast_dataset,
)
from app.ml.anomaly_detection import detect_causal_anomalies_for_meter
from app.ml.forecasting import (
    _error_metrics,
    _weekday_baseline_predict,
    build_society_daily_series,
    parse_and_forecast_custom_csv,
    run_forecast_pipeline,
)


def evaluate_campus_anomalies(seed: int = 42, days: int = 60) -> dict[str, Any]:
    # Use a fixed historical anchor so evaluation is 100% deterministic across runs
    anchor_end = int(dt.datetime(2026, 9, 30, 23, 0, 0, tzinfo=dt.timezone.utc).timestamp())
    rows, injected_total = generate_campus_series(end_hour_utc=anchor_end, days=days, seed=seed)

    by_meter: dict[str, list[tuple[int, float]]] = defaultdict(list)
    truth_by_meter: dict[str, dict[int, int]] = defaultdict(dict)
    res_by_meter = {m.code: m.resource for m in CAMPUS_METERS}

    for r in rows:
        code = r["meter_code"]
        by_meter[code].append((r["timestamp"], r["value"]))
        truth_by_meter[code][r["timestamp"]] = int(r["is_anomaly"])

    # Chronological evaluation: first 10 days warm-up baseline, evaluate remaining 50 days
    min_ts = min(r["timestamp"] for r in rows)
    eval_from = min_ts + 10 * 86400

    tp = fp = fn = tn = 0
    for code, series in by_meter.items():
        detected = detect_causal_anomalies_for_meter(
            series, res_by_meter[code], scan_from_ts=eval_from
        )
        detected_ts = {d.timestamp for d in detected}
        for ts, _ in series:
            if ts < eval_from:
                continue
            actual = truth_by_meter[code][ts] == 1
            pred = ts in detected_ts
            if actual and pred:
                tp += 1
            elif not actual and pred:
                fp += 1
            elif actual and not pred:
                fn += 1
            else:
                tn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    return {
        "dataset": "campus_60d_synthetic",
        "seed": seed,
        "days": days,
        "warmup_days": 10,
        "evaluated_samples": tp + fp + fn + tn,
        "injected_anomalies": injected_total,
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def evaluate_campus_forecast(seed: int = 42, days: int = 60) -> dict[str, Any]:
    anchor_end = int(dt.datetime(2026, 9, 30, 23, 0, 0, tzinfo=dt.timezone.utc).timestamp())
    today = dt.date(2026, 10, 1)
    rows, _ = generate_campus_series(end_hour_utc=anchor_end, days=days, seed=seed)

    results: dict[str, Any] = {}
    for resource in ("electricity", "water"):
        code_to_id = {m.code: idx + 1 for idx, m in enumerate(CAMPUS_METERS) if m.resource == resource}
        tuples = [
            (code_to_id[r["meter_code"]], r["timestamp"], r["value"])
            for r in rows
            if r["meter_code"] in code_to_id
        ]
        daily, incomplete = build_society_daily_series(tuples, list(code_to_id.values()), today_utc=today)
        res = run_forecast_pipeline(daily, incomplete_days=incomplete, today_utc=today)
        results[resource] = {
            "available": res["available"],
            "model": res["model"],
            "training_days": res["training_days"],
            "test_days": res["test_days"],
            "test_mae": res["test_mae"],
            "test_rmse": res["test_rmse"],
            "test_wape": res["test_wape"],
            "validation_mae": res["validation_mae"],
            "candidate_scores": res["candidate_scores"],
        }
    return results


def evaluate_independent_daily_holdout(datasets_dir: Path) -> dict[str, Any]:
    hist_path = datasets_dir / "custom_daily_example.csv"
    holdout_path = datasets_dir / "custom_daily_holdout_30d.csv"
    if not hist_path.exists() or not holdout_path.exists():
        generate_independent_daily_forecast_dataset(
            datasets_dir, end_date=dt.date(2026, 9, 30)
        )

    csv_text = hist_path.read_text(encoding="utf-8")
    # Use a reference today_utc safely after the holdout end date
    holdout_rows: list[tuple[dt.date, float]] = []
    with holdout_path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            holdout_rows.append((dt.date.fromisoformat(row["date"]), float(row["value"])))

    ref_today = holdout_rows[-1][0] + dt.timedelta(days=2)
    fc = parse_and_forecast_custom_csv(csv_text, "electricity", today_utc=ref_today)

    # Compare 30-day forecast directly against untouched external 30-day holdout
    pred_map = dict(zip(fc["forecast_dates"], fc["next_days"]))
    aligned_true = []
    aligned_pred = []
    for d, y in holdout_rows:
        iso = d.isoformat()
        if iso in pred_map:
            aligned_true.append(y)
            aligned_pred.append(pred_map[iso])

    y_true = np.asarray(aligned_true, dtype=float)
    y_pred = np.asarray(aligned_pred, dtype=float)
    ext_mae, ext_rmse, ext_wape = _error_metrics(y_true, y_pred)

    # Also compute pure weekday baseline on external holdout for direct comparison
    hist_dates: list[dt.date] = []
    hist_vals: list[float] = []
    with hist_path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            hist_dates.append(dt.date.fromisoformat(row["date"]))
            hist_vals.append(float(row["value"]))
    base_pred = _weekday_baseline_predict(hist_dates, hist_vals, [d for d, _ in holdout_rows])
    b_mae, b_rmse, b_wape = _error_metrics(y_true, base_pred)

    return {
        "dataset": "independent_daily_270_plus_30_synthetic",
        "selected_model": fc["model"],
        "internal_test_mae": fc["test_mae"],
        "internal_test_rmse": fc["test_rmse"],
        "internal_test_wape": fc["test_wape"],
        "external_30d_holdout_days": len(aligned_true),
        "external_30d_mae": round(ext_mae, 4),
        "external_30d_rmse": round(ext_rmse, 4),
        "external_30d_wape": round(ext_wape, 6) if ext_wape is not None else None,
        "weekday_baseline_30d_mae": round(b_mae, 4),
        "weekday_baseline_30d_rmse": round(b_rmse, 4),
        "weekday_baseline_30d_wape": round(b_wape, 6) if b_wape is not None else None,
    }


def evaluate_mumbai_if_present(datasets_dir: Path) -> dict[str, Any] | None:
    mumbai_csv = datasets_dir / "mumbai" / "mumbai_hourly_readings.csv"
    if not mumbai_csv.exists():
        return None
    csv_text = mumbai_csv.read_text(encoding="utf-8")
    ref_today = dt.date(2026, 2, 1)
    out: dict[str, Any] = {"dataset": "mumbai_365d_synthetic"}
    for res in ("electricity", "water"):
        fc = parse_and_forecast_custom_csv(csv_text, res, today_utc=ref_today)
        out[res] = {
            "model": fc["model"],
            "training_days": fc["training_days"],
            "test_days": fc["test_days"],
            "incomplete_days": fc["incomplete_days"],
            "test_mae": fc["test_mae"],
            "test_rmse": fc["test_rmse"],
            "test_wape": fc["test_wape"],
            "candidate_scores": fc["candidate_scores"],
        }
    return out


def run_evaluation(output_path: Path | None = None) -> dict[str, Any]:
    datasets_dir = BASE_DIR / "datasets"
    out_file = output_path or (BASE_DIR / "trained_models" / "evaluation.json")
    out_file.parent.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "version": __version__,
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "anomaly_evaluation": evaluate_campus_anomalies(),
        "campus_forecast_evaluation": evaluate_campus_forecast(),
        "independent_daily_holdout_evaluation": evaluate_independent_daily_holdout(datasets_dir),
        "mumbai_forecast_evaluation": evaluate_mumbai_if_present(datasets_dir),
        "limitations": [
            "All metrics above are measured on deterministic synthetic datasets, NOT real field telemetry.",
            "CORE anomaly detector targets high-side consumption anomalies and sustained elevated water flow; low consumption, stuck sensors, and gradual drift are outside CORE.",
            "Weather columns in the Mumbai synthetic package are ignored by the CORE calendar-only forecaster.",
            "Descriptive 90th-percentile residual bands require >= 20 untouched holdout days and are not guaranteed statistical confidence intervals.",
        ],
    }
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    summary = run_evaluation()
    print(json.dumps(summary, indent=2))
