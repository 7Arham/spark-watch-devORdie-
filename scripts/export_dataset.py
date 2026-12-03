"""Export reproducible synthetic datasets (`python -m scripts.export_dataset`).

Generates:
  - datasets/synthetic_readings.csv (60-day Campus deterministic dataset)
  - datasets/custom_daily_example.csv (270-day independent daily history)
  - datasets/custom_daily_holdout_30d.csv (30-day untouched holdout)
  - Optional `--mumbai` flag: datasets/mumbai/ (365-day 12-meter Mumbai stress-test package)
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
from pathlib import Path

from app.config import BASE_DIR
from app.data_generator import (
    generate_campus_series,
    generate_independent_daily_forecast_dataset,
    generate_mumbai_stress_dataset,
)


def export_campus_csv(output_path: Path, days: int = 60, seed: int = 42) -> dict[str, int]:
    anchor_end = int(dt.datetime(2026, 9, 30, 23, 0, 0, tzinfo=dt.timezone.utc).timestamp())
    rows, anomaly_count = generate_campus_series(end_hour_utc=anchor_end, days=days, seed=seed)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["timestamp_utc", "building", "unit", "meter_code", "resource", "value", "source", "is_anomaly", "scenario"])
        for r in rows:
            w.writerow(
                [
                    r["timestamp_utc"],
                    r["building"],
                    r["unit"],
                    r["meter_code"],
                    r["resource"],
                    r["value"],
                    r["source"],
                    r["is_anomaly"],
                    r["scenario"] or "",
                ]
            )
    return {"readings": len(rows), "anomalies": anomaly_count}


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Spark Watch reproducible datasets.")
    parser.add_argument("--mumbai", action="store_true", help="Also generate the 365-day Mumbai stress-test dataset package.")
    args = parser.parse_args()

    datasets_dir = BASE_DIR / "datasets"
    campus_meta = export_campus_csv(datasets_dir / "synthetic_readings.csv")
    daily_meta = generate_independent_daily_forecast_dataset(
        datasets_dir, end_date=dt.date(2026, 9, 30)
    )
    out = {"campus": campus_meta, "independent_daily": daily_meta}
    if args.mumbai:
        out["mumbai"] = generate_mumbai_stress_dataset(datasets_dir / "mumbai")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
