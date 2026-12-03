"""Operations, real workspace isolation, device keys/ingestion, work orders/verification, complaints, and WebSocket live stream tests."""

from __future__ import annotations

import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

from app.database import get_session_factory
from app.models import Reading, WorkOrder
from tests.conftest import TEST_PASSWORD, auth_headers


def test_real_workspace_isolation_and_simulator_blocked(seeded_client: TestClient):
    admin_h = auth_headers(seeded_client, "admin@sparkwatch.local")
    real_pw = "RealPropertyAdmin!2026"
    ws = seeded_client.post(
        "/api/operations/workspaces",
        headers=admin_h,
        json={
            "name": "Oakridge Real Property",
            "timezone": "Asia/Kolkata",
            "admin_email": "admin@oakridge.local",
            "admin_password": real_pw,
        },
    )
    assert ws.status_code == 201
    assert ws.json()["mode"] == "real"

    real_h = auth_headers(seeded_client, "admin@oakridge.local", real_pw)
    # Zero demo rows visible
    assert seeded_client.get("/api/meters", headers=real_h).json()["meters"] == []
    assert seeded_client.get("/api/alerts", headers=real_h).json()["alerts"] == []
    assert seeded_client.get("/api/complaints", headers=real_h).json()["complaints"] == []

    # Create a real meter, then verify simulator is strictly forbidden (403)
    b = seeded_client.post("/api/buildings", headers=real_h, json={"name": "Tower 1", "kind": "residential"}).json()
    f = seeded_client.post("/api/floors", headers=real_h, json={"building_id": b["id"], "number": 1}).json()
    u = seeded_client.post("/api/units", headers=real_h, json={"floor_id": f["id"], "name": "101", "occupants": 3}).json()
    m = seeded_client.post("/api/meters", headers=real_h, json={"unit_id": u["id"], "code": "OAK-101-E", "resource": "electricity"}).json()

    sim_denied = seeded_client.post("/api/simulator", headers=real_h, json={"meter_id": m["id"], "scenario": "normal"})
    assert sim_denied.status_code == 403

    # Demo admin cannot see real workspace meter
    assert seeded_client.get(f"/api/readings?meter_id={m['id']}", headers=admin_h).status_code == 404


def test_device_keys_ingestion_idempotency_conflict_and_revoke(seeded_client: TestClient):
    admin_h = auth_headers(seeded_client, "admin@sparkwatch.local")
    meters = seeded_client.get("/api/meters", headers=admin_h).json()["meters"]
    target = next(m for m in meters if m["code"] == "B2-F1-E")

    dk_resp = seeded_client.post("/api/operations/devices", headers=admin_h, json={"meter_id": target["id"], "label": "Gateway 1"})
    assert dk_resp.status_code == 201
    raw_key = dk_resp.json()["device_key"]
    kid = dk_resp.json()["id"]

    # Raw key never returned on list
    listed = seeded_client.get("/api/operations/devices", headers=admin_h).json()["devices"]
    assert all("device_key" not in d and "digest" not in d for d in listed)

    now_hour = (int(dt.datetime.now(dt.timezone.utc).timestamp()) // 3600) * 3600
    ts_iso = dt.datetime.fromtimestamp(now_hour - 2 * 3600, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # First ingest accepted
    r1 = seeded_client.post("/api/operations/ingest", headers={"X-Device-Key": raw_key}, json={"timestamp": ts_iso, "value": 24.5})
    assert r1.status_code == 200
    assert r1.json()["status"] == "accepted"

    # Identical retry is idempotent
    r2 = seeded_client.post("/api/operations/ingest", headers={"X-Device-Key": raw_key}, json={"timestamp": ts_iso, "value": 24.5})
    assert r2.status_code == 200
    assert r2.json()["status"] == "idempotent_duplicate"

    # Conflicting value rejected with 409
    r3 = seeded_client.post("/api/operations/ingest", headers={"X-Device-Key": raw_key}, json={"timestamp": ts_iso, "value": 99.9})
    assert r3.status_code == 409

    # Revoke key -> subsequent ingest fails 401
    assert seeded_client.post(f"/api/operations/devices/{kid}/revoke", headers=admin_h).status_code == 200
    ts_iso2 = dt.datetime.fromtimestamp(now_hour - 3 * 3600, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    r4 = seeded_client.post("/api/operations/ingest", headers={"X-Device-Key": raw_key}, json={"timestamp": ts_iso2, "value": 20.0})
    assert r4.status_code == 401


def test_simulator_alert_work_order_lifecycle_and_repair_verification(seeded_client: TestClient):
    admin_h = auth_headers(seeded_client, "admin@sparkwatch.local")
    meters = seeded_client.get("/api/meters", headers=admin_h).json()["meters"]
    water_m = next(m for m in meters if m["code"] == "B1-F1-W")

    # Trigger 3-hour leak simulation on B1-F1-W
    sim = seeded_client.post("/api/simulator", headers=admin_h, json={"meter_id": water_m["id"], "scenario": "leak"})
    assert sim.status_code == 200
    assert len(sim.json()["readings_inserted"]) == 3

    alerts = seeded_client.get(f"/api/alerts?meter_id={water_m['id']}&status=open", headers=admin_h).json()["alerts"]
    assert len(alerts) > 0
    alert = alerts[0]

    # Create linked work order
    wo = seeded_client.post(
        "/api/operations/orders",
        headers=admin_h,
        json={"meter_id": water_m["id"], "alert_id": alert["id"], "title": "Fix Wing A1 riser valve", "priority": "urgent"},
    )
    assert wo.status_code == 201
    oid = wo.json()["id"]

    # Direct alert resolution MUST be blocked while linked work order is open/in_progress
    blocked = seeded_client.post(f"/api/alerts/{alert['id']}/resolve", headers=admin_h)
    assert blocked.status_code == 409

    # Move open -> in_progress
    assert seeded_client.post(f"/api/operations/orders/{oid}", headers=admin_h, json={"status": "in_progress"}).status_code == 200

    # Closing without resolution documentation rejected
    assert seeded_client.post(f"/api/operations/orders/{oid}", headers=admin_h, json={"status": "closed"}).status_code == 422

    # Closing with resolution note succeeds & auto-resolves linked alert
    closed = seeded_client.post(
        f"/api/operations/orders/{oid}",
        headers=admin_h,
        json={"status": "closed", "resolution": "Replaced worn float valve and verified zero overflow."},
    )
    assert closed.status_code == 200
    assert closed.json()["linked_alert_resolved"] is True

    # Repair verification returns honest pending_data (24h post-closure window hasn't elapsed yet)
    ver = seeded_client.get(f"/api/operations/orders/{oid}/verification", headers=admin_h)
    assert ver.status_code == 200
    assert ver.json()["state"] == "pending_data"
    assert ver.json()["verified"] is False


def test_complaints_lifecycle_and_same_unit_resident_privacy(seeded_client: TestClient):
    admin_h = auth_headers(seeded_client, "admin@sparkwatch.local")
    res1_h = auth_headers(seeded_client, "resident@sparkwatch.local")
    me1 = seeded_client.get("/api/auth/me", headers=res1_h).json()
    unit_id = me1["unit_id"]

    # Provision a SECOND resident in the EXACT SAME unit
    res2_pw = "SecondResidentPass!2026"
    prov = seeded_client.post(
        "/api/operations/staff",
        headers=admin_h,
        json={"email": "resident2@sparkwatch.local", "password": res2_pw, "role": "resident", "unit_id": unit_id},
    )
    assert prov.status_code == 201
    res2_h = auth_headers(seeded_client, "resident2@sparkwatch.local", res2_pw)

    # Resident 1 submits complaint
    created = seeded_client.post(
        "/api/complaints",
        headers=res1_h,
        json={
            "unit_id": unit_id,
            "title": "Low water pressure in Wing A1",
            "description": "Pressure dropped significantly since morning peak hours.",
            "category": "water",
            "priority": "high",
        },
    )
    assert created.status_code == 201
    cid = created.json()["id"]

    # Resident 2 (same unit!) MUST NOT see Resident 1's complaint in list or detail
    assert seeded_client.get("/api/complaints", headers=res2_h).json()["complaints"] == []
    assert seeded_client.get(f"/api/complaints/{cid}", headers=res2_h).status_code == 404

    # Resident 1 cannot mutate status via PATCH
    assert seeded_client.patch(f"/api/complaints/{cid}", headers=res1_h, json={"status": "resolved", "note": "Trying self-resolve"}).status_code == 403

    # Resident 1 can comment on own complaint
    c_resp = seeded_client.post(f"/api/complaints/{cid}/comments", headers=res1_h, json={"note": "Still low pressure at 18:00."})
    assert c_resp.status_code == 201
    assert len(c_resp.json()["events"]) == 2

    # Admin assigns facility manager & updates to in_progress -> resolved
    staff = seeded_client.get("/api/operations/staff", headers=admin_h).json()["users"]
    mgr = next(u for u in staff if u["email"] == "manager@sparkwatch.local")

    p1 = seeded_client.patch(
        f"/api/complaints/{cid}",
        headers=admin_h,
        json={"status": "in_progress", "assignee_id": mgr["id"], "note": "Assigned to Hostel A manager."},
    )
    assert p1.status_code == 200
    assert p1.json()["status_label"] == "Work in progress"
    assert p1.json()["assignee_email"] == "manager@sparkwatch.local"

    p2 = seeded_client.patch(
        f"/api/complaints/{cid}",
        headers=admin_h,
        json={"status": "resolved", "note": "Cleared clogged booster strainer; pressure restored."},
    )
    assert p2.status_code == 200
    assert p2.json()["status"] == "resolved"
    assert len(p2.json()["events"]) == 4


def test_websocket_live_origin_auth_snapshot_and_cursor_streaming(seeded_client: TestClient):
    # Untrusted origin rejected
    with pytest.raises(Exception):
        with seeded_client.websocket_connect("/ws/live", headers={"Origin": "https://evil.example"}):
            pass

    # Authenticated snapshot (12 rows ascending) + live event streamed via cursor
    admin_h = auth_headers(seeded_client, "admin@sparkwatch.local")
    token = admin_h["Authorization"].split(" ", 1)[1]
    meters = seeded_client.get("/api/meters", headers=admin_h).json()["meters"]
    m = next(x for x in meters if x["code"] == "B1-F1-E")

    with seeded_client.websocket_connect("/ws/live", headers={"Origin": "http://127.0.0.1:8000"}) as ws:
        ws.send_text(json.dumps({"token": token}))
        snap = ws.receive_json()
        assert snap["type"] == "snapshot"
        assert len(snap["events"]) == 12
        ids = [e["id"] for e in snap["events"]]
        assert ids == sorted(ids)  # ascending
        initial_cursor = snap["cursor"]

        # Trigger a new reading while WebSocket is connected
        now_hour = (int(dt.datetime.now(dt.timezone.utc).timestamp()) // 3600) * 3600
        ts_iso = dt.datetime.fromtimestamp(now_hour - 2 * 3600, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        seeded_client.post("/api/readings", headers=admin_h, json={"meter_id": m["id"], "timestamp": ts_iso, "value": 19.25})

        update = ws.receive_json()
        assert update["type"] == "events"
        assert update["cursor"] > initial_cursor
        assert any(e["meter_code"] == "B1-F1-E" and e["value"] == 19.25 for e in update["events"])
