"""Causal statistical + Isolation Forest anomaly detection engine."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Sequence

import numpy as np
from sklearn.ensemble import IsolationForest

from app.ml.feature_engineering import (
    compute_residual_features,
    ist_hour_and_weekend,
    robust_baseline_and_spread,
)

MIN_COMPARABLE_POINTS = 3
MIN_IF_RESIDUALS = 80
IF_TREES = 48
IF_CONTAMINATION = 0.025
IF_RANDOM_STATE = 42


@dataclass(frozen=True)
class DetectedAnomaly:
    timestamp: int
    kind: str
    severity: str
    value: float
    expected: float
    robust_z: float
    uplift: float
    message: str


def _lookup_causal_baseline(
    by_hour_wknd: dict[tuple[int, bool], list[float]],
    by_hour: dict[int, list[float]],
    ist_hour: int,
    is_weekend: bool,
) -> tuple[float, float] | None:
    """Compare strictly with earlier history: (ist_hour, is_weekend) first, fallback to same ist_hour if < 3."""
    group = by_hour_wknd.get((ist_hour, is_weekend), [])
    if len(group) >= MIN_COMPARABLE_POINTS:
        return robust_baseline_and_spread(group)
    fallback = by_hour.get(ist_hour, [])
    if len(fallback) >= MIN_COMPARABLE_POINTS:
        return robust_baseline_and_spread(fallback)
    return None


def _classify_anomaly(
    resource: str,
    ist_hour: int,
    value: float,
    expected: float,
    robust_z: float,
    uplift: float,
    consecutive_elevated: int,
) -> tuple[str, str, str]:
    """Classify high-side anomaly kind, severity, and actionable inspection message."""
    if resource == "water":
        if consecutive_elevated >= 3:
            kind = "possible_leak"
            severity = "critical"
            msg = (
                f"Sustained elevated water flow across {consecutive_elevated} consecutive hourly intervals "
                f"({value:.1f} L vs expected {expected:.1f} L, +{uplift * 100:.0f}%). "
                "Inspect supply lines, overhead tanks, and fixtures for a possible leak (unconfirmed until field check)."
            )
        else:
            kind = "unusual_water"
            severity = "critical" if (robust_z >= 7.0 or uplift >= 2.0) else "high"
            msg = (
                f"Unusually high water usage ({value:.1f} L vs expected {expected:.1f} L, "
                f"z={robust_z:.1f}, +{uplift * 100:.0f}%). Inspect valves, pumps, and recent unit activity."
            )
    else:
        is_night = ist_hour >= 22 or ist_hour <= 5
        if is_night:
            kind = "nighttime_electricity"
            severity = "critical" if (robust_z >= 7.0 or uplift >= 2.0) else "high"
            msg = (
                f"Elevated nighttime electricity load at {ist_hour:02d}:00 IST "
                f"({value:.2f} kWh vs expected {expected:.2f} kWh, +{uplift * 100:.0f}%). "
                "Check HVAC, lighting timers, heaters, or equipment left running overnight."
            )
        else:
            kind = "electricity_spike"
            severity = "critical" if (robust_z >= 7.0 or uplift >= 2.0) else "high"
            msg = (
                f"Electricity consumption spike ({value:.2f} kWh vs expected {expected:.2f} kWh, "
                f"z={robust_z:.1f}, +{uplift * 100:.0f}%). Inspect heavy appliances, chillers, or phase loads."
            )
    return kind, severity, msg


def detect_causal_anomalies_for_meter(
    readings: Sequence[tuple[int, float]],
    resource: str,
    *,
    scan_from_ts: int | None = None,
    if_refit_stride: int = 24,
) -> list[DetectedAnomaly]:
    """Run strictly causal statistical + Isolation Forest anomaly detection on one meter's sorted readings.

    Args:
        readings: sequence of (timestamp_utc_epoch, value) for one meter.
        resource: 'electricity' or 'water'.
        scan_from_ts: optional lower bound timestamp; earlier points build causal history only.
        if_refit_stride: refit Isolation Forest periodically on strictly earlier residual history for speed.
    """
    ordered = sorted(readings, key=lambda r: r[0])
    by_hour_wknd: dict[tuple[int, bool], list[float]] = defaultdict(list)
    by_hour: dict[int, list[float]] = defaultdict(list)
    residual_history: list[tuple[float, float]] = []

    if_model: IsolationForest | None = None
    last_fit_count = 0

    elevated_by_ts: dict[int, bool] = {}
    anomalies: list[DetectedAnomaly] = []

    for ts, val in ordered:
        ist_hour, is_weekend = ist_hour_and_weekend(ts)
        stats = _lookup_causal_baseline(by_hour_wknd, by_hour, ist_hour, is_weekend)

        if stats is not None:
            baseline, spread = stats
            robust_z, log_ratio = compute_residual_features(val, baseline, spread)
            uplift = (val - baseline) / max(baseline, 0.01)

            in_scan_window = scan_from_ts is None or ts >= scan_from_ts
            if_outlier = False

            needs_if_check = (
                in_scan_window
                and uplift >= 0.45
                and 3.0 <= robust_z < 4.0
                and len(residual_history) >= MIN_IF_RESIDUALS
            )
            if needs_if_check:
                if if_model is None or (len(residual_history) - last_fit_count) >= max(1, if_refit_stride):
                    x_hist = np.asarray(residual_history, dtype=float)
                    if_model = IsolationForest(
                        n_estimators=IF_TREES,
                        contamination=IF_CONTAMINATION,
                        random_state=IF_RANDOM_STATE,
                        n_jobs=1,
                    )
                    if_model.fit(x_hist)
                    last_fit_count = len(residual_history)
                pred = int(if_model.predict(np.asarray([[robust_z, log_ratio]], dtype=float))[0])
                if_outlier = pred == -1

            is_high_elevated = (robust_z >= 3.0 and uplift >= 0.45)
            elevated_by_ts[ts] = is_high_elevated

            # Consecutive elevated readings require strictly contiguous hourly timestamps (missing data != leak)
            consecutive_elevated = 0
            if is_high_elevated:
                cursor = ts
                while elevated_by_ts.get(cursor, False):
                    consecutive_elevated += 1
                    cursor -= 3600

            triggered = (
                in_scan_window
                and uplift >= 0.45
                and (robust_z >= 4.0 or (robust_z >= 3.0 and if_outlier))
            )
            if triggered:
                kind, severity, msg = _classify_anomaly(
                    resource=resource,
                    ist_hour=ist_hour,
                    value=val,
                    expected=baseline,
                    robust_z=robust_z,
                    uplift=uplift,
                    consecutive_elevated=consecutive_elevated,
                )
                anomalies.append(
                    DetectedAnomaly(
                        timestamp=ts,
                        kind=kind,
                        severity=severity,
                        value=round(val, 4),
                        expected=round(baseline, 4),
                        robust_z=round(robust_z, 3),
                        uplift=round(uplift, 4),
                        message=msg,
                    )
                )

            # Append strictly AFTER scoring this timestamp so history remains 100% causal
            residual_history.append((robust_z, log_ratio))

        by_hour_wknd[(ist_hour, is_weekend)].append(val)
        by_hour[ist_hour].append(val)

    return anomalies


def evaluate_online_anomaly(
    prior_readings: Sequence[tuple[int, float]],
    new_ts: int,
    new_value: float,
    resource: str,
) -> DetectedAnomaly | None:
    """Lightweight causal statistical check for a single newly ingested device reading."""
    strictly_prior = [(t, v) for t, v in prior_readings if t < new_ts]
    if len(strictly_prior) < MIN_COMPARABLE_POINTS:
        return None
    strictly_prior.sort(key=lambda r: r[0])

    by_hour_wknd: dict[tuple[int, bool], list[float]] = defaultdict(list)
    by_hour: dict[int, list[float]] = defaultdict(list)
    prior_map: dict[int, float] = {}
    for t, v in strictly_prior:
        h, wk = ist_hour_and_weekend(t)
        by_hour_wknd[(h, wk)].append(v)
        by_hour[h].append(v)
        prior_map[t] = v

    ist_hour, is_weekend = ist_hour_and_weekend(new_ts)
    stats = _lookup_causal_baseline(by_hour_wknd, by_hour, ist_hour, is_weekend)
    if stats is None:
        return None
    baseline, spread = stats
    robust_z, _ = compute_residual_features(new_value, baseline, spread)
    uplift = (new_value - baseline) / max(baseline, 0.01)

    if not (robust_z >= 4.0 and uplift >= 0.45):
        return None

    # Check consecutive immediately preceding hours for sustained water flow
    consecutive = 1
    if resource == "water":
        cursor = new_ts - 3600
        while cursor in prior_map:
            prev_val = prior_map[cursor]
            ph, pwk = ist_hour_and_weekend(cursor)
            p_stats = _lookup_causal_baseline(by_hour_wknd, by_hour, ph, pwk)
            if not p_stats:
                break
            pb, ps = p_stats
            pz, _ = compute_residual_features(prev_val, pb, ps)
            pu = (prev_val - pb) / max(pb, 0.01)
            if pz >= 3.0 and pu >= 0.45:
                consecutive += 1
                cursor -= 3600
            else:
                break

    kind, severity, msg = _classify_anomaly(
        resource=resource,
        ist_hour=ist_hour,
        value=new_value,
        expected=baseline,
        robust_z=robust_z,
        uplift=uplift,
        consecutive_elevated=consecutive,
    )
    return DetectedAnomaly(
        timestamp=new_ts,
        kind=kind,
        severity=severity,
        value=round(new_value, 4),
        expected=round(baseline, 4),
        robust_z=round(robust_z, 3),
        uplift=round(uplift, 4),
        message=msg,
    )
