"""Feature engineering for IST anomaly context and calendar-based adaptive forecasting."""

from __future__ import annotations

import datetime as dt
import math
from typing import Sequence

import numpy as np

from app.config import IST_OFFSET_SECONDS

IST_TZ = dt.timezone(dt.timedelta(seconds=IST_OFFSET_SECONDS))


def ist_hour_and_weekend(utc_epoch: int) -> tuple[int, bool]:
    """Return (ist_hour, is_weekend) in Asia/Kolkata (UTC+05:30) for anomaly context."""
    local_dt = dt.datetime.fromtimestamp(int(utc_epoch), tz=IST_TZ)
    return local_dt.hour, local_dt.weekday() >= 5


def robust_baseline_and_spread(history_values: Sequence[float]) -> tuple[float, float]:
    """Compute robust median baseline and MAD-based spread: max(1.4826 * MAD, 0.10 * median, 0.01)."""
    arr = np.asarray(history_values, dtype=float)
    median = float(np.median(arr))
    mad = float(np.median(np.abs(arr - median)))
    spread = max(1.4826 * mad, 0.10 * abs(median), 0.01)
    return median, spread


def compute_residual_features(value: float, baseline: float, spread: float) -> tuple[float, float]:
    """Return (robust_z, log_ratio) residual features for Isolation Forest and rules."""
    robust_z = (value - baseline) / spread
    log_ratio = math.log((max(value, 0.0) + 0.01) / (max(baseline, 0.0) + 0.01))
    return float(robust_z), float(log_ratio)


def build_calendar_features(dates: Sequence[dt.date], origin_date: dt.date) -> np.ndarray:
    """Build deterministic calendar/cyclical features for sorted actual dates (no future leakage)."""
    rows: list[list[float]] = []
    for d in dates:
        wd = d.weekday()
        elapsed = float((d - origin_date).days)
        doy = float(d.timetuple().tm_yday)
        rows.append(
            [
                float(wd),
                math.sin(2.0 * math.pi * wd / 7.0),
                math.cos(2.0 * math.pi * wd / 7.0),
                elapsed,
                math.sin(2.0 * math.pi * doy / 365.25),
                math.cos(2.0 * math.pi * doy / 365.25),
            ]
        )
    return np.asarray(rows, dtype=float)
