"""Analytics, slab billing, sustainability goals/leaderboard, causal anomaly detection, and adaptive forecasting tests."""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
from fastapi.testclient import TestClient

from app.database import get_session_factory
from app.ml.anomaly_detection import detect_causal_anomalies_for_meter
from app.ml.forecasting import CustomForecastError, parse_and_forecast_custom_csv
from app.models import Reading
from app.services.analytics import compute_electricity_slab_cost
from tests.conftest import auth_headers


def test_slab_billing_what_if_and_electricity_only_carbon(seeded_client: TestClient):
    # Exact unit check on marginal slabs
    slabs = compute_electricity_slab_cost(350.0, 5.0, 7.0, 9.0)
    assert slabs["slab_1_cost"] == 500.0
    assert slabs["slab_2_cost"] == 1400.0
    assert slabs["slab_3_cost"] == 450.0
    assert slabs["total_cost"] == 2350.0

    admin_h = auth_headers(seeded_client, "admin@sparkwatch.local")
    b0 = seeded_client.get("/api/billing?days=7&reduction_pct=0", headers=admin_h).json()
    b20 = seeded_client.get("/api/billing?days=7&reduction_pct=20", headers=admin_h).json()

    assert b20["projected"]["electricity_kwh"] < b0["current"]["electricity_kwh"]
    assert b20["savings"]["total_cost_inr"] > 0
    # Carbon strictly electricity * emission_factor
    expected_carbon = round(b0["current"]["electricity_kwh"] * b0["tariff"]["emission_factor"], 2)
    assert abs(b0["current"]["carbon_kgco2e"] - expected_carbon) <= 0.05


def test_analytics_usage_goals_and_leaderboard(seeded_client: TestClient):
    admin_h = auth_headers(seeded_client, "admin@sparkwatch.local")
    summary = seeded_client.get("/api/analytics/summary?days=7", headers=admin_h).json()
    assert summary["meter_count"] == 16
    assert summary["electricity_kwh"] > 0
    assert summary["water_l"] > 0

    for grp in ("hourly", "daily", "weekly", "monthly"):
        u = seeded_client.get(f"/api/usage?days=7&group={grp}", headers=admin_h)
        assert u.status_code == 200
        assert len(u.json()["electricity"]) > 0

    goals = seeded_client.get("/api/goals", headers=admin_h).json()
    assert goals["sustainability_rating"]["score"] is not None
    assert len(goals["goals"]) >= 2

    lb = seeded_client.get("/api/leaderboard", headers=admin_h).json()
    assert "electricity" in lb and "water" in lb


def test_causal_anomaly_detector_and_missing_gap_not_leak():
    """Verify strict causality (future data cannot alter past detections) and that missing intervals do NOT prove leakage."""
    base_ts = int(dt.datetime(2026, 8, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
    rng = np.random.default_rng(7)
    series = []
    # 12 days of normal hourly water readings
    for h in range(12 * 24):
        ts = base_ts + h * 3600
        val = 400.0 + float(rng.normal(0, 12.0))
        series.append((ts, val))

    # Case 1: 3 CONSECUTIVE elevated hours -> possible_leak
    leak_start = base_ts + 12 * 24 * 3600
    series_leak = list(series) + [
        (leak_start, 1400.0),
        (leak_start + 3600, 1420.0),
        (leak_start + 7200, 1450.0),
    ]
    res_leak = detect_causal_anomalies_for_meter(series_leak, "water", scan_from_ts=leak_start)
    assert any(a.kind == "possible_leak" and a.severity == "critical" for a in res_leak)

    # Case 2: 3 elevated hours separated by a MISSING interval gap -> MUST NOT be classified as possible_leak
    series_gap = list(series) + [
        (leak_start, 1400.0),
        # missing leak_start + 3600!
        (leak_start + 7200, 1420.0),
        (leak_start + 10800, 1450.0),
    ]
    res_gap = detect_causal_anomalies_for_meter(series_gap, "water", scan_from_ts=leak_start)
    assert all(a.kind != "possible_leak" for a in res_gap)

    # Case 3: Causality invariant — adding massive future spikes after leak_start + 10800 must NOT alter detections at leak_start
    series_future_mutated = list(series_leak) + [
        (leak_start + (i + 5) * 3600, 99999.0) for i in range(48)
    ]
    res_before = [a for a in res_leak if a.timestamp <= leak_start + 7200]
    res_after = [
        a
        for a in detect_causal_anomalies_for_meter(series_future_mutated, "water", scan_from_ts=leak_start)
        if a.timestamp <= leak_start + 7200
    ]
    assert res_before == res_after


def test_society_forecast_and_custom_csv_forecast_isolation(seeded_client: TestClient):
    admin_h = auth_headers(seeded_client, "admin@sparkwatch.local")
    fc = seeded_client.get("/api/forecast", headers=admin_h)
    assert fc.status_code == 200
    body = fc.json()
    assert body["electricity"]["available"] is True
    assert len(body["electricity"]["forecast_dates"]) == 30
    assert len(body["electricity"]["next_days"]) == 30
    assert body["electricity"]["test_mae"] is not None

    # Count DB readings before custom forecast
    db = get_session_factory()()
    try:
        readings_before = db.query(Reading).count()
    finally:
        db.close()

    # Build valid 180-day custom daily CSV (yields >= 20 test days -> descriptive 90p band available!)
    end_d = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=2)
    lines = ["date,value"]
    for i in range(180):
        d = end_d - dt.timedelta(days=179 - i)
        val = 1000.0 + 120.0 * math.sin(2 * math.pi * i / 30.0) - (80.0 if d.weekday() >= 5 else 0.0)
        lines.append(f"{d.isoformat()},{val:.2f}")
    daily_csv = "\n".join(lines) + "\n"

    cf_ok = seeded_client.post(
        "/api/forecast/custom",
        headers=admin_h,
        json={"csv_text": daily_csv, "resource": "electricity"},
    )
    assert cf_ok.status_code == 200
    cf_body = cf_ok.json()
    assert cf_body["available"] is True
    assert cf_body["source"] == "custom_upload_not_saved"
    assert cf_body["format"] == "daily"
    assert len(cf_body["next_days"]) == 30
    assert cf_body["lower"] is not None and cf_body["upper"] is not None  # >= 20 test days

    # Verify zero DB mutation from custom forecast
    db = get_session_factory()()
    try:
        assert db.query(Reading).count() == readings_before
    finally:
        db.close()

    # Reject mismatched unit, future date, duplicate date, missing timezone in hourly CSV
    bad_unit_csv = "timestamp_utc,meter_code,resource,unit,value\n2026-08-01T00:00:00Z,M1,water,kWh,100\n"
    assert seeded_client.post("/api/forecast/custom", headers=admin_h, json={"csv_text": bad_unit_csv, "resource": "water"}).status_code == 422

    today_str = dt.datetime.now(dt.timezone.utc).date().isoformat()
    future_daily = f"date,value\n{today_str},1200\n"
    assert seeded_client.post("/api/forecast/custom", headers=admin_h, json={"csv_text": future_daily, "resource": "electricity"}).status_code == 422

    dup_daily = "date,value\n2026-08-01,100\n2026-08-01,120\n"
    assert seeded_client.post("/api/forecast/custom", headers=admin_h, json={"csv_text": dup_daily, "resource": "electricity"}).status_code == 422

    # Cold start (< 14 days) returns available=False honestly
    short_daily = "date,value\n" + "\n".join(f"2026-08-{i:02d},500" for i in range(1, 10)) + "\n"
    cf_short = seeded_client.post("/api/forecast/custom", headers=admin_h, json={"csv_text": short_daily, "resource": "electricity"})
    assert cf_short.status_code == 200
    assert cf_short.json()["available"] is False
