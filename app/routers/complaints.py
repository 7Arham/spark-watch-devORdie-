"""Community complaints / resident service desk router (`/api/complaints`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Building, Complaint, ComplaintEvent, Floor, Unit, User
from app.schemas import (
    ComplaintCommentRequest,
    ComplaintCreateRequest,
    ComplaintUpdateRequest,
)
from app.security import ActorContext, get_current_actor, require_roles, verify_unit_access
from app.services import epoch_to_iso_utc, log_audit, utc_now_epoch

router = APIRouter(prefix="/api/complaints", tags=["Complaints"])

STATUS_LABELS = {
    "open": "Open",
    "in_progress": "Work in progress",
    "resolved": "Resolved",
}


def _scope_complaint_query(actor: ActorContext, db: Session):
    stmt = select(Complaint).where(Complaint.community_id == actor.community_id)
    if actor.role == "resident":
        # Residents only see their own complaints — even other residents in the same unit stay private
        stmt = stmt.where(Complaint.reporter_id == actor.id)
    elif actor.role == "facility_manager":
        b_unit_ids = select(Unit.id).join(Floor, Unit.floor_id == Floor.id).where(Floor.building_id == actor.building_id)
        stmt = stmt.where(Complaint.unit_id.in_(b_unit_ids))
    return stmt


def _load_authorized_complaint(db: Session, actor: ActorContext, cid: int) -> tuple[Complaint, Unit, Floor, Building]:
    row = db.execute(
        select(Complaint, Unit, Floor, Building)
        .join(Unit, Complaint.unit_id == Unit.id)
        .join(Floor, Unit.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .where(Complaint.id == cid)
    ).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found.")
    comp, unit, floor, building = row
    if comp.community_id != actor.community_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found.")
    if actor.role == "resident" and comp.reporter_id != actor.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found.")
    if actor.role == "facility_manager" and building.id != actor.building_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found.")
    return comp, unit, floor, building


def _serialize_complaint(
    comp: Complaint,
    unit: Unit,
    floor: Floor,
    building: Building,
    users_map: dict[int, User],
    include_events: bool = False,
) -> dict[str, Any]:
    reporter = users_map.get(comp.reporter_id)
    assignee = users_map.get(comp.assignee_id) if comp.assignee_id else None
    payload: dict[str, Any] = {
        "id": comp.id,
        "community_id": comp.community_id,
        "unit_id": comp.unit_id,
        "unit_name": unit.name,
        "floor_number": floor.number,
        "building_id": building.id,
        "building_name": building.name,
        "location": f"{building.name} / Floor {floor.number} / {unit.name}",
        "reporter_id": comp.reporter_id,
        "reporter_email": reporter.email if reporter else "",
        "assignee_id": comp.assignee_id,
        "assignee_email": assignee.email if assignee else None,
        "title": comp.title,
        "description": comp.description,
        "category": comp.category,
        "priority": comp.priority,
        "status": comp.status,
        "status_label": STATUS_LABELS.get(comp.status, comp.status),
        "created": comp.created,
        "created_utc": epoch_to_iso_utc(comp.created),
        "updated": comp.updated,
        "updated_utc": epoch_to_iso_utc(comp.updated),
    }
    if include_events:
        payload["events"] = [
            {
                "id": ev.id,
                "actor_id": ev.actor_id,
                "actor_email": users_map[ev.actor_id].email if ev.actor_id in users_map else "",
                "actor_role": users_map[ev.actor_id].role if ev.actor_id in users_map else "",
                "status": ev.status,
                "status_label": STATUS_LABELS.get(ev.status, ev.status),
                "note": ev.note,
                "created": ev.created,
                "created_utc": epoch_to_iso_utc(ev.created),
            }
            for ev in comp.events
        ]
    return payload


@router.get("")
def list_complaints(
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    base_stmt = _scope_complaint_query(actor, db)

    # Scoped status counts
    subq = base_stmt.subquery()
    count_rows = db.execute(select(subq.c.status, func.count(subq.c.id)).group_by(subq.c.status)).all()
    counts = {"open": 0, "in_progress": 0, "resolved": 0}
    for st, cnt in count_rows:
        if st in counts:
            counts[st] = int(cnt)

    stmt = base_stmt
    if status_filter in ("open", "in_progress", "resolved"):
        stmt = stmt.where(Complaint.status == status_filter)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(Complaint.title.ilike(pattern), Complaint.description.ilike(pattern), Complaint.category.ilike(pattern)))

    stmt = stmt.order_by(Complaint.updated.desc(), Complaint.id.desc()).offset(offset).limit(limit)
    complaints = list(db.execute(stmt).scalars().all())

    if not complaints:
        return {"complaints": [], "counts": counts, "total": sum(counts.values())}

    u_ids = list({c.unit_id for c in complaints})
    loc_rows = db.execute(
        select(Unit, Floor, Building)
        .join(Floor, Unit.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .where(Unit.id.in_(u_ids))
    ).all()
    loc_map = {u.id: (u, f, b) for u, f, b in loc_rows}

    user_ids = {c.reporter_id for c in complaints} | {c.assignee_id for c in complaints if c.assignee_id}
    users_map = {
        u.id: u for u in db.execute(select(User).where(User.id.in_(list(user_ids)))).scalars().all()
    }

    items = [
        _serialize_complaint(c, *loc_map[c.unit_id], users_map, include_events=False)
        for c in complaints
        if c.unit_id in loc_map
    ]
    return {"complaints": items, "counts": counts, "total": sum(counts.values())}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_complaint(
    payload: ComplaintCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    unit, floor, building = verify_unit_access(db, actor, payload.unit_id)
    now = utc_now_epoch()

    comp = Complaint(
        community_id=actor.community_id,
        unit_id=unit.id,
        reporter_id=actor.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        category=payload.category,
        priority=payload.priority,
        status="open",
        assignee_id=None,
        created=now,
        updated=now,
    )
    db.add(comp)
    db.flush()

    first_event = ComplaintEvent(
        complaint_id=comp.id,
        actor_id=actor.id,
        status="open",
        note=f"Complaint submitted ({comp.category}, {comp.priority} priority).",
        created=now,
    )
    db.add(first_event)
    log_audit(
        db,
        actor.community_id,
        actor.email,
        "complaint_created",
        f"Submitted complaint #{comp.id} ('{comp.title}') for {building.name} / {unit.name}.",
    )
    db.commit()
    db.refresh(comp)
    users_map = {actor.id: actor.user}
    return _serialize_complaint(comp, unit, floor, building, users_map, include_events=True)


@router.get("/{cid}")
def get_complaint_detail(
    cid: int,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    comp, unit, floor, building = _load_authorized_complaint(db, actor, cid)
    user_ids = {comp.reporter_id} | ({comp.assignee_id} if comp.assignee_id else set()) | {e.actor_id for e in comp.events}
    users_map = {
        u.id: u for u in db.execute(select(User).where(User.id.in_(list(user_ids)))).scalars().all()
    }
    return _serialize_complaint(comp, unit, floor, building, users_map, include_events=True)


@router.patch("/{cid}")
def update_complaint(
    cid: int,
    payload: ComplaintUpdateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    comp, unit, floor, building = _load_authorized_complaint(db, actor, cid)

    if payload.clear_assignee:
        comp.assignee_id = None
    elif payload.assignee_id is not None:
        assignee = db.get(User, payload.assignee_id)
        if assignee is None or assignee.community_id != actor.community_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Assignee must be a registered staff member in this community.",
            )
        if assignee.role not in ("admin", "facility_manager"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Complaints can only be assigned to registered administrators or facility managers.",
            )
        if assignee.role == "facility_manager" and assignee.building_id != building.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Facility manager assignee is not authorized for this complaint's building.",
            )
        comp.assignee_id = assignee.id

    if payload.status is not None:
        comp.status = payload.status
    if payload.priority is not None:
        comp.priority = payload.priority

    now = utc_now_epoch()
    comp.updated = now

    ev = ComplaintEvent(
        complaint_id=comp.id,
        actor_id=actor.id,
        status=comp.status,
        note=payload.note.strip(),
        created=now,
    )
    db.add(ev)
    log_audit(
        db,
        actor.community_id,
        actor.email,
        "complaint_updated",
        f"Updated complaint #{comp.id} to status '{comp.status}' (assignee_id={comp.assignee_id}).",
    )
    db.commit()
    db.refresh(comp)

    user_ids = {comp.reporter_id} | ({comp.assignee_id} if comp.assignee_id else set()) | {e.actor_id for e in comp.events}
    users_map = {
        u.id: u for u in db.execute(select(User).where(User.id.in_(list(user_ids)))).scalars().all()
    }
    return _serialize_complaint(comp, unit, floor, building, users_map, include_events=True)


@router.post("/{cid}/comments", status_code=status.HTTP_201_CREATED)
def add_complaint_comment(
    cid: int,
    payload: ComplaintCommentRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    comp, unit, floor, building = _load_authorized_complaint(db, actor, cid)
    now = utc_now_epoch()
    ev = ComplaintEvent(
        complaint_id=comp.id,
        actor_id=actor.id,
        status=comp.status,
        note=payload.note.strip(),
        created=now,
    )
    comp.updated = now
    db.add(ev)
    log_audit(
        db,
        actor.community_id,
        actor.email,
        "complaint_commented",
        f"Added comment to complaint #{comp.id}.",
    )
    db.commit()
    db.refresh(comp)

    user_ids = {comp.reporter_id} | ({comp.assignee_id} if comp.assignee_id else set()) | {e.actor_id for e in comp.events}
    users_map = {
        u.id: u for u in db.execute(select(User).where(User.id.in_(list(user_ids)))).scalars().all()
    }
    return _serialize_complaint(comp, unit, floor, building, users_map, include_events=True)
