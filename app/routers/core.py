"""Core router: health, auth, community hierarchy, meters, readings, and CSV ingestion."""

from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import check_database_health, check_database_schema, get_db
from app.models import Building, Community, Floor, Meter, Reading, Threshold, Unit, User
from app.schemas import (
    BuildingCreate,
    CsvImportRequest,
    FloorCreate,
    LoginRequest,
    MeterCreate,
    ReadingCreate,
    UnitCreate,
)
from app.security import (
    ActorContext,
    create_user_session,
    get_authorized_meter_rows,
    get_current_actor,
    get_workspace_mode,
    require_roles,
    revoke_session_token,
    verify_meter_access,
    verify_password,
)
from app.services import epoch_to_iso_utc, parse_hourly_utc_timestamp, utc_now_epoch
from app.services.monitoring import (
    commit_csv_readings_batch,
    evaluate_threshold_alert,
    validate_csv_readings_batch,
)

router = APIRouter(prefix="/api", tags=["Core"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        check_database_health(db)
        ready, _ = check_database_schema(db.get_bind())
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database unavailable.") from None
    if not ready:
        raise HTTPException(status_code=503, detail="Database schema is not ready.")
    return {"status": "ok", "database": "connected"}


@router.post("/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = payload.email.strip().lower()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token, expires = create_user_session(db, user.id)
    community = db.get(Community, user.community_id)
    mode = get_workspace_mode(db, user.community_id)
    return {
        "token": token,
        "token_type": "bearer",
        "expires_at": expires,
        "expires_at_utc": epoch_to_iso_utc(expires),
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "community_id": user.community_id,
            "community_name": community.name if community else "",
            "workspace_mode": mode,
            "building_id": user.building_id,
            "unit_id": user.unit_id,
        },
    }


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(actor: ActorContext = Depends(get_current_actor), db: Session = Depends(get_db)) -> Response:
    revoke_session_token(db, actor.token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auth/me")
def get_me(actor: ActorContext = Depends(get_current_actor), db: Session = Depends(get_db)) -> dict[str, Any]:
    community = db.get(Community, actor.community_id)
    building = db.get(Building, actor.building_id) if actor.building_id else None
    unit = db.get(Unit, actor.unit_id) if actor.unit_id else None
    return {
        "id": actor.id,
        "email": actor.email,
        "role": actor.role,
        "community_id": actor.community_id,
        "community_name": community.name if community else "",
        "timezone": community.timezone if community else "Asia/Kolkata",
        "workspace_mode": actor.workspace_mode,
        "building_id": actor.building_id,
        "building_name": building.name if building else None,
        "unit_id": actor.unit_id,
        "unit_name": unit.name if unit else None,
    }


@router.get("/community")
def get_community_hierarchy(
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    community = db.get(Community, actor.community_id)
    if community is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Community not found.")

    b_stmt = select(Building).where(Building.community_id == actor.community_id).order_by(Building.name.asc())
    if actor.role == "facility_manager":
        b_stmt = b_stmt.where(Building.id == actor.building_id)
    elif actor.role == "resident":
        if actor.unit_id is None:
            b_stmt = b_stmt.where(Building.id == -1)
        else:
            res_bldg_id = db.execute(
                select(Building.id)
                .join(Floor, Floor.building_id == Building.id)
                .join(Unit, Unit.floor_id == Floor.id)
                .where(Unit.id == actor.unit_id)
            ).scalar_one_or_none()
            b_stmt = b_stmt.where(Building.id == (res_bldg_id or -1))

    buildings = list(db.execute(b_stmt).scalars().all())
    b_ids = [b.id for b in buildings]

    floors_by_b: dict[int, list[Floor]] = {bid: [] for bid in b_ids}
    units_by_f: dict[int, list[Unit]] = {}
    meters_by_u: dict[int, list[Meter]] = {}
    thresholds_map: dict[int, float] = {}

    if b_ids:
        floors = list(
            db.execute(select(Floor).where(Floor.building_id.in_(b_ids)).order_by(Floor.number.asc())).scalars().all()
        )
        f_ids = [f.id for f in floors]
        for f in floors:
            floors_by_b[f.building_id].append(f)
            units_by_f[f.id] = []

        if f_ids:
            u_stmt = select(Unit).where(Unit.floor_id.in_(f_ids)).order_by(Unit.name.asc())
            if actor.role == "resident":
                u_stmt = u_stmt.where(Unit.id == actor.unit_id)
            units = list(db.execute(u_stmt).scalars().all())
            u_ids = [u.id for u in units]
            for u in units:
                units_by_f[u.floor_id].append(u)
                meters_by_u[u.id] = []

            if u_ids:
                meters = list(
                    db.execute(select(Meter).where(Meter.unit_id.in_(u_ids)).order_by(Meter.code.asc())).scalars().all()
                )
                m_ids = [m.id for m in meters]
                for m in meters:
                    meters_by_u[m.unit_id].append(m)
                if m_ids:
                    for th in db.execute(select(Threshold).where(Threshold.meter_id.in_(m_ids))).scalars().all():
                        thresholds_map[th.meter_id] = th.limit

    tree = []
    for b in buildings:
        b_floors = []
        for f in floors_by_b.get(b.id, []):
            f_units = []
            for u in units_by_f.get(f.id, []):
                u_meters = [
                    {
                        "id": m.id,
                        "code": m.code,
                        "resource": m.resource,
                        "unit_label": "kWh" if m.resource == "electricity" else "L",
                        "threshold_limit": thresholds_map.get(m.id),
                    }
                    for m in meters_by_u.get(u.id, [])
                ]
                f_units.append(
                    {
                        "id": u.id,
                        "name": u.name,
                        "occupants": u.occupants,
                        "meters": u_meters,
                    }
                )
            if actor.role != "resident" or f_units:
                b_floors.append({"id": f.id, "number": f.number, "units": f_units})
        tree.append({"id": b.id, "name": b.name, "kind": b.kind, "floors": b_floors})

    return {
        "community": {
            "id": community.id,
            "name": community.name,
            "timezone": community.timezone,
            "workspace_mode": actor.workspace_mode,
        },
        "buildings": tree,
    }


@router.post("/buildings", status_code=status.HTTP_201_CREATED)
def create_building(
    payload: BuildingCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    b = Building(community_id=actor.community_id, name=payload.name.strip(), kind=payload.kind.strip())
    db.add(b)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Building name already exists in this community.") from exc
    db.refresh(b)
    return {"id": b.id, "community_id": b.community_id, "name": b.name, "kind": b.kind}


@router.post("/floors", status_code=status.HTTP_201_CREATED)
def create_floor(
    payload: FloorCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    b = db.get(Building, payload.building_id)
    if b is None or b.community_id != actor.community_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Building not found.")
    f = Floor(building_id=b.id, number=payload.number)
    db.add(f)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Floor number already exists in this building.") from exc
    db.refresh(f)
    return {"id": f.id, "building_id": f.building_id, "number": f.number}


@router.post("/units", status_code=status.HTTP_201_CREATED)
def create_unit(
    payload: UnitCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    row = db.execute(
        select(Floor, Building).join(Building, Floor.building_id == Building.id).where(Floor.id == payload.floor_id)
    ).first()
    if not row or row[1].community_id != actor.community_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Floor not found.")
    u = Unit(floor_id=row[0].id, name=payload.name.strip(), occupants=payload.occupants)
    db.add(u)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Unit name already exists on this floor.") from exc
    db.refresh(u)
    return {"id": u.id, "floor_id": u.floor_id, "name": u.name, "occupants": u.occupants}


@router.post("/meters", status_code=status.HTTP_201_CREATED)
def create_meter(
    payload: MeterCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin",))
    row = db.execute(
        select(Unit, Floor, Building)
        .join(Floor, Unit.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .where(Unit.id == payload.unit_id)
    ).first()
    if not row or row[2].community_id != actor.community_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unit not found.")
    m = Meter(unit_id=row[0].id, code=payload.code.strip().upper(), resource=payload.resource)
    db.add(m)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Meter code already exists.") from exc
    db.refresh(m)
    return {
        "id": m.id,
        "unit_id": m.unit_id,
        "code": m.code,
        "resource": m.resource,
        "unit_label": "kWh" if m.resource == "electricity" else "L",
    }


@router.get("/meters")
def list_meters(
    building_id: int | None = Query(default=None, gt=0),
    unit_id: int | None = Query(default=None, gt=0),
    resource: str | None = Query(default=None),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = get_authorized_meter_rows(
        db, actor, building_id=building_id, unit_id=unit_id, resource=resource
    )
    m_ids = [r[0].id for r in rows]
    th_map: dict[int, float] = {}
    if m_ids:
        for th in db.execute(select(Threshold).where(Threshold.meter_id.in_(m_ids))).scalars().all():
            th_map[th.meter_id] = th.limit

    return {
        "meters": [
            {
                "id": m.id,
                "code": m.code,
                "resource": m.resource,
                "unit_label": "kWh" if m.resource == "electricity" else "L",
                "unit_id": u.id,
                "unit_name": u.name,
                "floor_id": f.id,
                "floor_number": f.number,
                "building_id": b.id,
                "building_name": b.name,
                "threshold_limit": th_map.get(m.id),
            }
            for m, u, f, b in rows
        ]
    }


@router.get("/readings")
def list_readings(
    meter_id: int | None = Query(default=None, gt=0),
    building_id: int | None = Query(default=None, gt=0),
    unit_id: int | None = Query(default=None, gt=0),
    days: int | None = Query(default=None, ge=1, le=365),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    before: int | None = Query(default=None),
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    meter_rows = get_authorized_meter_rows(
        db, actor, building_id=building_id, unit_id=unit_id, meter_id=meter_id
    )
    if not meter_rows:
        return {"readings": [], "count": 0}
    meta = {r[0].id: r for r in meter_rows}
    m_ids = list(meta.keys())

    stmt = select(Reading).where(Reading.meter_id.in_(m_ids))
    if days is not None:
        cutoff = utc_now_epoch() - days * 86400
        stmt = stmt.where(Reading.timestamp >= cutoff)
    if before is not None:
        stmt = stmt.where(Reading.timestamp < before)

    stmt = stmt.order_by(Reading.timestamp.desc(), Reading.id.desc()).offset(offset).limit(limit)
    rows = list(db.execute(stmt).scalars().all())
    items = []
    for r in rows:
        m, u, f, b = meta[r.meter_id]
        items.append(
            {
                "id": r.id,
                "meter_id": r.meter_id,
                "meter_code": m.code,
                "resource": m.resource,
                "unit_label": "kWh" if m.resource == "electricity" else "L",
                "building": b.name,
                "floor": f.number,
                "unit": u.name,
                "timestamp": r.timestamp,
                "timestamp_utc": epoch_to_iso_utc(r.timestamp),
                "value": r.value,
                "source": r.source,
                "scenario": r.scenario,
            }
        )
    return {"readings": items, "count": len(items)}


@router.post("/readings", status_code=status.HTTP_201_CREATED)
def create_manual_reading(
    payload: ReadingCreate,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    meter, u, f, b = verify_meter_access(db, actor, payload.meter_id)
    try:
        ts = parse_hourly_utc_timestamp(payload.timestamp, allow_future=False)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    existing = db.execute(
        select(Reading.id).where(Reading.meter_id == meter.id, Reading.timestamp == ts)
    ).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A reading already exists for this meter and UTC hour. Overwriting is not allowed.",
        )

    reading = Reading(
        meter_id=meter.id,
        timestamp=ts,
        value=round(payload.value, 4),
        source="manual",
        scenario=None,
    )
    db.add(reading)
    db.flush()
    alert = evaluate_threshold_alert(db, meter, ts, payload.value)
    db.commit()
    db.refresh(reading)
    return {
        "id": reading.id,
        "meter_id": meter.id,
        "meter_code": meter.code,
        "resource": meter.resource,
        "building": b.name,
        "unit": u.name,
        "timestamp": reading.timestamp,
        "timestamp_utc": epoch_to_iso_utc(reading.timestamp),
        "value": reading.value,
        "source": reading.source,
        "threshold_alert_triggered": alert is not None,
    }


@router.post("/readings/preview")
def preview_csv_readings(
    payload: CsvImportRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    res = validate_csv_readings_batch(db, actor, payload.csv_text)
    res.pop("_validated_rows", None)
    return res


@router.post("/readings/import", status_code=status.HTTP_201_CREATED)
def import_csv_readings(
    payload: CsvImportRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_roles(actor, ("admin", "facility_manager"))
    return commit_csv_readings_batch(db, actor, payload.csv_text)


@router.get("/readings/template.csv")
def download_csv_template(
    actor: ActorContext = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> Response:
    require_roles(actor, ("admin", "facility_manager"))
    meters = get_authorized_meter_rows(db, actor)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["meter_id", "timestamp", "value"])
    sample_ts = ((utc_now_epoch() // 3600) - 2) * 3600
    if meters:
        m = meters[0][0]
        w.writerow([m.id, epoch_to_iso_utc(sample_ts), "12.5" if m.resource == "electricity" else "420.0"])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="spark_watch_readings_template.csv"'},
    )
