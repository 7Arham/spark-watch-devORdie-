"""Cumulative meter register CSV to hourly interval CSV converter (`python -m scripts.convert_register`).

Input CSV header:  meter_id,timestamp,register_value
Output CSV header: meter_id,timestamp,value

Calculates successive hourly differences per meter. Strictly rejects duplicate timestamps,
missing/non-hourly intervals, non-finite values, and register resets (never fabricates usage).
Convert water registers (e.g., cubic metres) to litres before using this tool.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

from app.services import epoch_to_iso_utc, parse_hourly_utc_timestamp


def convert_register_csv(input_path: Path, output_path: Path) -> int:
    by_meter: dict[str, list[tuple[int, float]]] = defaultdict(list)
    seen: set[tuple[str, int]] = set()

    with input_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        try:
            header = [c.strip() for c in next(reader)]
        except StopIteration as exc:
            raise ValueError("Input CSV is empty.") from exc

        if header != ["meter_id", "timestamp", "register_value"]:
            raise ValueError("Input CSV header must be exactly: meter_id,timestamp,register_value")

        for line_no, cols in enumerate(reader, start=2):
            if not cols or all(not c.strip() for c in cols):
                continue
            if len(cols) != 3:
                raise ValueError(f"Row {line_no}: expected 3 columns.")
            mid = cols[0].strip()
            if not mid:
                raise ValueError(f"Row {line_no}: empty meter_id.")
            ts = parse_hourly_utc_timestamp(cols[1].strip(), allow_future=False)
            val = float(cols[2].strip())
            if not math.isfinite(val) or val < 0:
                raise ValueError(f"Row {line_no}: register_value must be finite and non-negative.")
            if (mid, ts) in seen:
                raise ValueError(f"Row {line_no}: duplicate timestamp for meter {mid} at {cols[1].strip()}.")
            seen.add((mid, ts))
            by_meter[mid].append((ts, val))

    output_rows: list[tuple[str, str, float]] = []
    for mid, pts in sorted(by_meter.items()):
        pts.sort(key=lambda x: x[0])
        if len(pts) < 2:
            raise ValueError(f"Meter {mid} has fewer than 2 register readings; cannot compute interval consumption.")
        for i in range(1, len(pts)):
            prev_ts, prev_val = pts[i - 1]
            cur_ts, cur_val = pts[i]
            gap = cur_ts - prev_ts
            if gap != 3600:
                raise ValueError(
                    f"Meter {mid}: non-hourly or missing interval between {epoch_to_iso_utc(prev_ts)} "
                    f"and {epoch_to_iso_utc(cur_ts)} (gap={gap}s). Refusing to fabricate usage."
                )
            diff = cur_val - prev_val
            if diff < -1e-9:
                raise ValueError(
                    f"Meter {mid}: register reset/rollback detected at {epoch_to_iso_utc(cur_ts)} "
                    f"({prev_val} -> {cur_val}). Refusing to fabricate usage."
                )
            # Interval consumption belongs to the start of the interval (prev_ts)
            output_rows.append((mid, epoch_to_iso_utc(prev_ts), round(max(0.0, diff), 4)))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["meter_id", "timestamp", "value"])
        w.writerows(output_rows)
    return len(output_rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert cumulative register CSV to interval CSV.")
    parser.add_argument("input_csv", type=Path, help="Input CSV with header meter_id,timestamp,register_value")
    parser.add_argument("output_csv", type=Path, help="Output interval CSV path")
    args = parser.parse_args()

    try:
        count = convert_register_csv(args.input_csv, args.output_csv)
        print(f"Converted {count} hourly interval readings to {args.output_csv}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
