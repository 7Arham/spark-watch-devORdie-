"""Operations router: real workspaces, staff provisioning, meter health, device keys/ingestion, work orders, verification, and audit trail."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Alert,
    Building,
    Community,
    DeviceKey,
    Floor,
    OperationsAudit,
    Tariff,
    Unit,
    User,
    WorkOrder,
    WorkspaceMode,
)
from app.schemas import (
    DeviceIngestRequest,
    DeviceKeyCreateRequest,
    StaffCreateRequest,
    WorkOrderCreateRequest,
    WorkOrderUpdateRequest,
    WorkspaceCreateRequest,
)
from app.security import (
    ActorContext,
    generate_device_key,
    get_authorized_meter_rows,
    get_current_actor,
    hash_password,
    require_roles,
    verify_meter_access,
)
from app.services import (
    epoch_to_iso_utc,
    log_audit,
    parse_optional_due_timestamp,
    utc_now_epoch,
)
from app.services.analytics import compute_meter_health, compute_repair_verification
from app.services.monitoring import ingest_device_reading

router = APIRouter(prefix="/api/operations", tags=["Operations"])


@router.get("/status")
def operations_status(
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    return compute_meter_health(db, actor)


@router.post("/workspaces", status_code=status.HTTP_201_CREATED)
def create_real_workspace(
    payload: WorkspaceCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    email = payload.admin_email.strip().lower()
    name = payload.name.strip()

    if db.execute(select(Community.id).where(Community.name == name)).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Workspace name already exists.")
    if db.execute(select(User.id).where(User.email == email)).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Administrator email already exists.")

    community = Community(name=name, timezone=payload.timezone.strip() or "Asia/Kolkata")
    db.add(community)
    db.flush()

    db.add(WorkspaceMode(community_id=community.id, mode="real"))
    db.add(
        Tariff(
            community_id=community.id,
            electricity_first=5.0,
            electricity_second=7.0,
            electricity_third=9.0,
            water_per_kl=30.0,
            emission_factor=0.7,
        )
    )
    new_admin = User(
        email=email,
        password_hash=hash_password(payload.admin_password),
        role="admin",
        community_id=community.id,
    )
    db.add(new_admin)
    log_audit(
        db,
        actor.community_id,
        actor.email,
        "workspace_created",
        f"Created isolated REAL workspace '{community.name}' with admin {email}.",
    )
    log_audit(
        db,
        community.id,
        actor.email,
        "workspace_initialized",
        f"Initialized blank REAL workspace '{community.name}' (no demo data copied).",
    )
    db.commit()
    return {
        "community_id": community.id,
        "name": community.name,
        "timezone": community.timezone,
        "mode": "real",
        "admin_email": email,
        "note": "Blank REAL workspace created with zero demo rows. Sign out and sign in as the new administrator.",
    }


@router.get("/staff")
def list_staff(
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    stmt = select(User).where(User.community_id == actor.community_id).order_by(User.role.asc(), User.email.asc())
    users = list(db.execute(stmt).scalars().all())
    b_map = {
        b.id: b.name
        for b in db.execute(select(Building).where(Building.community_id == actor.community_id)).scalars().all()
    }
    u_map = {
        u.id: u.name
        for u in db.execute(
            select(Unit)
            .join(Floor, Unit.floor_id == Floor.id)
            .join(Building, Floor.building_id == Building.id)
            .where(Building.community_id == actor.community_id)
        ).scalars().all()
    }
    items = []
    for u in users:
        if actor.role == "facility_manager":
            # Managers only see assignable staff for their building (admins + managers of same building)
            if u.role == "resident":
                continue
            if u.role == "facility_manager" and u.building_id != actor.building_id:
                continue
        items.append(
            {
                "id": u.id,
                "email": u.email,
                "role": u.role,
                "building_id": u.building_id,
                "building_name": b_map.get(u.building_id) if u.building_id else None,
                "unit_id": u.unit_id,
                "unit_name": u_map.get(u.unit_id) if u.unit_id else None,
            }
        )
    return {"users": items}


@router.post("/staff", status_code=status.HTTP_201_CREATED)
def provision_staff_or_resident(
    payload: StaffCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    email = payload.email.strip().lower()
    if db.execute(select(User.id).where(User.email == email)).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User email already exists.")

    building_id: int | None = None
    unit_id: int | None = None

    if payload.role == "facility_manager":
        if payload.building_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Facility manager requires an authorized building_id.",
            )
        b = db.get(Building, payload.building_id)
        if b is None or b.community_id != actor.community_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Building not found in this community.")
        building_id = b.id
    elif payload.role == "resident":
        if payload.unit_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Resident requires an authorized unit_id.",
            )
        row = db.execute(
            select(Unit, Floor, Building)
            .join(Floor, Unit.floor_id == Floor.id)
            .join(Building, Floor.building_id == Building.id)
            .where(Unit.id == payload.unit_id)
        ).first()
        if not row or row[2].community_id != actor.community_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unit not found in this community.")
        unit_id = row[0].id
        building_id = row[2].id

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        community_id=actor.community_id,
        building_id=building_id,
        unit_id=unit_id,
    )
    db.add(user)
    db.flush()
    log_audit(
        db,
        actor.community_id,
        actor.email,
        "staff_provisioned",
        f"Provisioned {user.role} account {user.email} (building_id={building_id}, unit_id={unit_id}).",
    )
    db.commit()
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "community_id": user.community_id,
        "building_id": user.building_id,
        "unit_id": user.unit_id,
    }


@router.get("/devices")
def list_device_keys(
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    meter_rows = get_authorized_meter_rows(db, actor)
    meta = {r[0].id: r for r in meter_rows}
    if not meta:
        return {"devices": []}

    keys = list(
        db.execute(
            select(DeviceKey)
            .where(DeviceKey.meter_id.in_(list(meta.keys())))
            .order_by(DeviceKey.created.desc(), DeviceKey.id.desc())
        ).scalars().all()
    )
    return {
        "devices": [
            {
                "id": k.id,
                "meter_id": k.meter_id,
                "meter_code": meta[k.meter_id][0].code,
                "resource": meta[k.meter_id][0].resource,
                "building": meta[k.meter_id][3].name,
                "unit": meta[k.meter_id][1].name,
                "label": k.label,
                "revoked": k.revoked,
                "created_utc": epoch_to_iso_utc(k.created),
                "last_seen_utc": epoch_to_iso_utc(k.last_seen) if k.last_seen else None,
            }
            for k in keys
        ]
    }


@router.post("/devices", status_code=status.HTTP_201_CREATED)
def create_device_key(
    payload: DeviceKeyCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    meter, _u, _f, _b = verify_meter_access(db, actor, payload.meter_id)
    raw_key, digest = generate_device_key()
    now = utc_now_epoch()
    dk = DeviceKey(
        meter_id=meter.id,
        digest=digest,
        label=payload.label.strip(),
        revoked=False,
        created=now,
        last_seen=None,
    )
    db.add(dk)
    db.flush()
    log_audit(
        db,
        actor.community_id,
        actor.email,
        "device_key_created",
        f"Registered device key #{dk.id} ('{dk.label}') for meter {meter.code}.",
    )
    db.commit()
    return {
        "id": dk.id,
        "meter_id": meter.id,
        "meter_code": meter.code,
        "label": dk.label,
        "device_key": raw_key,
        "created_utc": epoch_to_iso_utc(now),
        "warning": "Store this key securely now. It will never be displayed again; only its SHA-256 digest is stored.",
    }


@router.post("/devices/{kid}/revoke")
def revoke_device_key(
    kid: int,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    dk = db.get(DeviceKey, kid)
    if dk is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device key not found.")
    meter, _u, _f, _b = verify_meter_access(db, actor, dk.meter_id)
    dk.revoked = True
    log_audit(
        db,
        actor.community_id,
        actor.email,
        "device_key_revoked",
        f"Revoked device key #{dk.id} ('{dk.label}') for meter {meter.code}.",
    )
    db.commit()
    return {"id": dk.id, "meter_code": meter.code, "revoked": True}


@router.post("/ingest")
def device_ingest(
    payload: DeviceIngestRequest,
    x_device_key: str | None = Header(default=None, alias="X-Device-Key"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ingest_device_reading(db, x_device_key, payload.timestamp, payload.value)


@router.get("/orders")
def list_work_orders(
    status_filter: str | None = Query(default=None, alias="status"),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    meter_rows = get_authorized_meter_rows(db, actor)
    meta = {r[0].id: r for r in meter_rows}
    if not meta:
        return {"orders": []}

    stmt = select(WorkOrder).where(WorkOrder.meter_id.in_(list(meta.keys())))
    if status_filter in ("open", "in_progress", "closed"):
        stmt = stmt.where(WorkOrder.status == status_filter)
    stmt = stmt.order_by(WorkOrder.updated.desc(), WorkOrder.id.desc())
    orders = list(db.execute(stmt).scalars().all())
    now = utc_now_epoch()

    return {
        "orders": [
            {
                "id": wo.id,
                "meter_id": wo.meter_id,
                "meter_code": meta[wo.meter_id][0].code,
                "resource": meta[wo.meter_id][0].resource,
                "building": meta[wo.meter_id][3].name,
                "unit": meta[wo.meter_id][1].name,
                "alert_id": wo.alert_id,
                "title": wo.title,
                "priority": wo.priority,
                "assignee_label": wo.assignee_label,
                "status": wo.status,
                "due": wo.due,
                "due_utc": epoch_to_iso_utc(wo.due) if wo.due else None,
                "overdue": bool(wo.due is not None and wo.status != "closed" and wo.due < now),
                "created_utc": epoch_to_iso_utc(wo.created),
                "updated_utc": epoch_to_iso_utc(wo.updated),
                "resolution": wo.resolution,
            }
            for wo in orders
        ]
    }


@router.post("/orders", status_code=status.HTTP_201_CREATED)
def create_work_order(
    payload: WorkOrderCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    meter, u, _f, b = verify_meter_access(db, actor, payload.meter_id)

    alert_id = payload.alert_id
    if alert_id is not None:
        alert = db.get(Alert, alert_id)
        if alert is None or alert.meter_id != meter.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Linked alert not found for the selected meter.",
            )
        existing_wo = db.execute(select(WorkOrder.id).where(WorkOrder.alert_id == alert_id)).first()
        if existing_wo is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A work order is already linked to this alert.",
            )

    due_ts = parse_optional_due_timestamp(payload.due)
    now = utc_now_epoch()
    wo = WorkOrder(
        meter_id=meter.id,
        alert_id=alert_id,
        title=payload.title.strip(),
        priority=payload.priority,
        assignee_label=payload.assignee_label.strip(),
        status="open",
        due=due_ts,
        created=now,
        updated=now,
        resolution=None,
    )
    db.add(wo)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Linked alert already has a work order.") from exc

    log_audit(
        db,
        actor.community_id,
        actor.email,
        "work_order_created",
        f"Created work order #{wo.id} ('{wo.title}') for meter {meter.code} (alert_id={alert_id}).",
    )
    db.commit()
    return {
        "id": wo.id,
        "meter_id": meter.id,
        "meter_code": meter.code,
        "building": b.name,
        "unit": u.name,
        "alert_id": wo.alert_id,
        "title": wo.title,
        "priority": wo.priority,
        "assignee_label": wo.assignee_label,
        "status": wo.status,
        "due_utc": epoch_to_iso_utc(wo.due) if wo.due else None,
        "created_utc": epoch_to_iso_utc(wo.created),
        "updated_utc": epoch_to_iso_utc(wo.updated),
    }


@router.post("/orders/{oid}")
def update_work_order(
    oid: int,
    payload: WorkOrderUpdateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    wo = db.get(WorkOrder, oid)
    if wo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work order not found.")
    meter, _u, _f, _b = verify_meter_access(db, actor, wo.meter_id)

    new_status = payload.status or wo.status
    valid_transitions = {
        "open": {"open", "in_progress", "closed"},
        "in_progress": {"in_progress", "closed"},
        "closed": {"closed"},
    }
    if new_status not in valid_transitions[wo.status]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid work order status transition from '{wo.status}' to '{new_status}'.",
        )

    resolution_text = payload.resolution.strip() if payload.resolution is not None else wo.resolution
    if new_status == "closed" and (not resolution_text or len(resolution_text) < 3):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Closing a work order requires repair/resolution documentation (at least 3 characters).",
        )

    wo.status = new_status
    if payload.priority is not None:
        wo.priority = payload.priority
    if payload.assignee_label is not None:
        wo.assignee_label = payload.assignee_label.strip()
    if payload.due is not None:
        wo.due = parse_optional_due_timestamp(payload.due)
    wo.resolution = resolution_text
    wo.updated = utc_now_epoch()

    resolved_linked_alert = False
    if new_status == "closed" and wo.alert_id is not None:
        linked_alert = db.get(Alert, wo.alert_id)
        if linked_alert is not None and linked_alert.status != "resolved":
            linked_alert.status = "resolved"
            resolved_linked_alert = True

    log_audit(
        db,
        actor.community_id,
        actor.email,
        "work_order_updated",
        f"Updated work order #{wo.id} on {meter.code} to status '{wo.status}' (linked_alert_resolved={resolved_linked_alert}).",
    )
    db.commit()
    return {
        "id": wo.id,
        "meter_id": wo.meter_id,
        "meter_code": meter.code,
        "alert_id": wo.alert_id,
        "status": wo.status,
        "priority": wo.priority,
        "assignee_label": wo.assignee_label,
        "resolution": wo.resolution,
        "updated_utc": epoch_to_iso_utc(wo.updated),
        "linked_alert_resolved": resolved_linked_alert,
    }


@router.get("/orders/{oid}/verification")
def verify_work_order_outcome(
    oid: int,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    wo = db.get(WorkOrder, oid)
    if wo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work order not found.")
    meter, _u, _f, _b = verify_meter_access(db, actor, wo.meter_id)
    return compute_repair_verification(db, wo, meter)


@router.get("/audit")
def list_audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    rows = list(
        db.execute(
            select(OperationsAudit)
            .where(OperationsAudit.community_id == actor.community_id)
            .order_by(OperationsAudit.created.desc(), OperationsAudit.id.desc())
            .limit(limit)
        ).scalars().all()
    )
    return {
        "events": [
            {
                "id": e.id,
                "actor": e.actor,
                "action": e.action,
                "detail": e.detail,
                "created": e.created,
                "created_utc": epoch_to_iso_utc(e.created),
            }
            for e in rows
        ]
    }
