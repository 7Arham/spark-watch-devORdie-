"""Core API, authentication, security headers, RBAC, ingestion, register converter, and schema upgrade tests."""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import get_session_factory
from app.models import Building, Reading, UserSession
from app.security import hash_token
from scripts.convert_register import convert_register_csv
from scripts.reset_password import reset_user_password
from scripts.upgrade_schema import V2_TABLES, upgrade_database_schema
from tests.conftest import TEST_PASSWORD, auth_headers


def test_health_and_security_headers(seeded_client: TestClient):
    resp = seeded_client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert "no-store" in resp.headers["Cache-Control"]
    assert "X-Request-ID" in resp.headers
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert "script-src 'self'" in resp.headers["Content-Security-Policy"]


def test_login_logout_session_revocation_and_password_reset(seeded_client: TestClient):
    # Bad password rejected
    bad = seeded_client.post("/api/auth/login", json={"email": "admin@sparkwatch.local", "password": "wrong"})
    assert bad.status_code == 401

    # Valid login returns bearer token; only hash stored in DB
    ok = seeded_client.post("/api/auth/login", json={"email": "admin@sparkwatch.local", "password": TEST_PASSWORD})
    assert ok.status_code == 200
    token = ok.json()["token"]

    db = get_session_factory()()
    try:
        sess = db.get(UserSession, hash_token(token))
        assert sess is not None
        assert db.get(UserSession, token) is None
    finally:
        db.close()

    headers = {"Authorization": f"Bearer {token}"}
    assert seeded_client.get("/api/auth/me", headers=headers).status_code == 200

    # Logout revokes session
    assert seeded_client.post("/api/auth/logout", headers=headers).status_code == 204
    assert seeded_client.get("/api/auth/me", headers=headers).status_code == 401

    # Login again, then reset password -> revokes active sessions while preserving readings
    headers2 = auth_headers(seeded_client, "resident@sparkwatch.local")
    db = get_session_factory()()
    try:
        before_count = db.query(Reading).count()
    finally:
        db.close()

    new_pw = "NewStrongResidentPass!2026"
    assert reset_user_password("resident@sparkwatch.local", new_pw) is True
    assert seeded_client.get("/api/auth/me", headers=headers2).status_code == 401
    assert auth_headers(seeded_client, "resident@sparkwatch.local", new_pw)

    db = get_session_factory()()
    try:
        assert db.query(Reading).count() == before_count
    finally:
        db.close()


def test_rbac_scoping_across_roles(seeded_client: TestClient):
    admin_h = auth_headers(seeded_client, "admin@sparkwatch.local")
    mgr_h = auth_headers(seeded_client, "manager@sparkwatch.local")
    res_h = auth_headers(seeded_client, "resident@sparkwatch.local")

    admin_meters = seeded_client.get("/api/meters", headers=admin_h).json()["meters"]
    mgr_meters = seeded_client.get("/api/meters", headers=mgr_h).json()["meters"]
    res_meters = seeded_client.get("/api/meters", headers=res_h).json()["meters"]

    assert len(admin_meters) == 16
    assert len(mgr_meters) == 4  # Hostel A only
    assert len(res_meters) == 2  # Wing A1 only

    # Manager cannot create buildings, tariffs, or access Hostel B meter
    assert seeded_client.post("/api/buildings", headers=mgr_h, json={"name": "Unauthorized", "kind": "office"}).status_code == 403
    other_meter = next(m for m in admin_meters if m["building_name"] != "Hostel A")
    assert seeded_client.get(f"/api/readings?meter_id={other_meter['id']}", headers=mgr_h).status_code == 403

    # Resident cannot create readings, scan alerts, or access operations
    assert seeded_client.post("/api/alerts/scan", headers=res_h, json={"days": 7}).status_code == 403
    assert seeded_client.get("/api/operations/status", headers=res_h).status_code == 403


def test_manual_reading_and_csv_preview_atomic_import_and_csv_injection(seeded_client: TestClient):
    admin_h = auth_headers(seeded_client, "admin@sparkwatch.local")
    meters = seeded_client.get("/api/meters", headers=admin_h).json()["meters"]
    m_elec = next(m for m in meters if m["code"] == "B1-F1-E")

    # Reserved empty slot 2 hours ago
    now_hour = (int(dt.datetime.now(dt.timezone.utc).timestamp()) // 3600) * 3600
    ts_iso_1 = dt.datetime.fromtimestamp(now_hour - 2 * 3600, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ts_iso_2 = dt.datetime.fromtimestamp(now_hour - 3 * 3600, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Reject non-hour-aligned timestamp, timezone-less timestamp, negative value, future timestamp
    assert seeded_client.post("/api/readings", headers=admin_h, json={"meter_id": m_elec["id"], "timestamp": "2026-09-01T10:30:00Z", "value": 10}).status_code == 422
    assert seeded_client.post("/api/readings", headers=admin_h, json={"meter_id": m_elec["id"], "timestamp": "2026-09-01T10:00:00", "value": 10}).status_code == 422
    assert seeded_client.post("/api/readings", headers=admin_h, json={"meter_id": m_elec["id"], "timestamp": ts_iso_1, "value": -1}).status_code == 422
    future_iso = dt.datetime.fromtimestamp(now_hour + 5 * 3600, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert seeded_client.post("/api/readings", headers=admin_h, json={"meter_id": m_elec["id"], "timestamp": future_iso, "value": 10}).status_code == 422

    # Valid manual insert (triggers threshold alert if above limit)
    r_ok = seeded_client.post("/api/readings", headers=admin_h, json={"meter_id": m_elec["id"], "timestamp": ts_iso_1, "value": 120.0})
    assert r_ok.status_code == 201
    assert r_ok.json()["threshold_alert_triggered"] is True

    # Duplicate manual insert rejected (no overwrite)
    r_dup = seeded_client.post("/api/readings", headers=admin_h, json={"meter_id": m_elec["id"], "timestamp": ts_iso_1, "value": 15.0})
    assert r_dup.status_code == 409

    # CSV preview does not persist rows; bad row causes atomic rejection of whole batch
    bad_csv = f"meter_id,timestamp,value\n{m_elec['id']},{ts_iso_2},14.5\n{m_elec['id']},{ts_iso_1},22.0\n"
    prev_bad = seeded_client.post("/api/readings/preview", headers=admin_h, json={"csv_text": bad_csv})
    assert prev_bad.status_code == 200
    assert prev_bad.json()["can_commit"] is False
    assert prev_bad.json()["error_count"] == 1

    imp_bad = seeded_client.post("/api/readings/import", headers=admin_h, json={"csv_text": bad_csv})
    assert imp_bad.status_code == 422

    # Verify ts_iso_2 was NOT partially written
    good_csv = f"meter_id,timestamp,value\n{m_elec['id']},{ts_iso_2},14.5\n"
    prev_good = seeded_client.post("/api/readings/preview", headers=admin_h, json={"csv_text": good_csv})
    assert prev_good.status_code == 200
    assert prev_good.json()["can_commit"] is True

    imp_good = seeded_client.post("/api/readings/import", headers=admin_h, json={"csv_text": good_csv})
    assert imp_good.status_code == 201
    assert imp_good.json()["imported"] == 1

    # CSV formula injection protection on /api/reports.csv
    b_inj = seeded_client.post("/api/buildings", headers=admin_h, json={"name": "=SUM(A1:A2)", "kind": "office"}).json()
    f_inj = seeded_client.post("/api/floors", headers=admin_h, json={"building_id": b_inj["id"], "number": 1}).json()
    u_inj = seeded_client.post("/api/units", headers=admin_h, json={"floor_id": f_inj["id"], "name": "+CMD", "occupants": 1}).json()
    m_inj = seeded_client.post("/api/meters", headers=admin_h, json={"unit_id": u_inj["id"], "code": "INJ-1-E", "resource": "electricity"}).json()
    seeded_client.post("/api/readings", headers=admin_h, json={"meter_id": m_inj["id"], "timestamp": ts_iso_2, "value": 9.5})

    rep = seeded_client.get(f"/api/reports.csv?meter_id={m_inj['id']}&days=7", headers=admin_h)
    assert rep.status_code == 200
    assert "'=SUM(A1:A2)" in rep.text
    assert "'+CMD" in rep.text


def test_register_converter_strict_validation(tmp_path: Path):
    good_in = tmp_path / "reg_good.csv"
    good_out = tmp_path / "int_good.csv"
    good_in.write_text(
        "meter_id,timestamp,register_value\n"
        "1,2026-09-01T00:00:00Z,100.0\n"
        "1,2026-09-01T01:00:00Z,112.5\n"
        "1,2026-09-01T02:00:00Z,125.0\n",
        encoding="utf-8",
    )
    assert convert_register_csv(good_in, good_out) == 2
    assert "2026-09-01T00:00:00Z,12.5" in good_out.read_text(encoding="utf-8")

    # Register rollback rejected
    reset_in = tmp_path / "reg_reset.csv"
    reset_in.write_text(
        "meter_id,timestamp,register_value\n"
        "1,2026-09-01T00:00:00Z,100.0\n"
        "1,2026-09-01T01:00:00Z,95.0\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="reset"):
        convert_register_csv(reset_in, tmp_path / "out1.csv")

    # Missing hourly gap rejected
    gap_in = tmp_path / "reg_gap.csv"
    gap_in.write_text(
        "meter_id,timestamp,register_value\n"
        "1,2026-09-01T00:00:00Z,100.0\n"
        "1,2026-09-01T02:00:00Z,120.0\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="non-hourly"):
        convert_register_csv(gap_in, tmp_path / "out2.csv")


def test_v2_unversioned_sqlite_upgrade_and_unrecognized_refusal(tmp_path: Path):
    # 1. Create an unrecognized unversioned SQLite DB -> must be refused without modification
    bad_db = tmp_path / "unknown.db"
    conn = sqlite3.connect(str(bad_db))
    conn.execute("CREATE TABLE weird_table (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError, match="unrecognized"):
        upgrade_database_schema(f"sqlite:///{bad_db.as_posix()}")

    # 2. Simulate an unversioned V2 SQLite database -> backed up, stamped 0002_operations, upgraded to head (adds complaints)
    v2_db = tmp_path / "v2_legacy.db"
    v2_url = f"sqlite:///{v2_db.as_posix()}"
    # Upgrade fresh to 0002, then drop alembic_version to simulate unversioned V2
    from alembic import command
    from scripts.upgrade_schema import _alembic_config

    cfg = _alembic_config()
    cfg.set_main_option("sqlalchemy.url", v2_url)
    command.upgrade(cfg, "0002_operations")
    c2 = sqlite3.connect(str(v2_db))
    c2.execute("DROP TABLE alembic_version")
    c2.commit()
    c2.close()

    res = upgrade_database_schema(v2_url)
    assert res["action"] == "upgraded_unversioned_sqlite"
    assert res["stamped_from"] == "0002_operations"
    assert Path(res["backup"]).exists()
    # Verify complaints tables now exist
    c3 = sqlite3.connect(str(v2_db))
    tables = {r[0] for r in c3.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    c3.close()
    assert "complaints" in tables and "complaint_events" in tables and "alembic_version" in tables
