"""Authentication, password hashing (scrypt), session tokens, device keys, and server-side RBAC scoping."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Iterable

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import MIN_PASSWORD_LENGTH, SESSION_TTL_SECONDS, get_session_pepper
from app.database import get_db
from app.models import Building, Floor, Meter, Unit, User, UserSession, WorkspaceMode

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


def hash_password(password: str) -> str:
    """Hash a password with per-record random salt using scrypt."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify password against stored scrypt hash using constant-time comparison."""
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n_val, r_val, p_val = int(parts[1]), int(parts[2]), int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n_val,
            r=r_val,
            p=p_val,
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def hash_token(raw_token: str) -> str:
    pepper = get_session_pepper()
    payload = f"{pepper}:{raw_token}".encode("utf-8") if pepper else raw_token.encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def generate_session_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def generate_device_key() -> tuple[str, str]:
    raw = f"sw_dev_{secrets.token_urlsafe(32)}"
    return raw, hashlib.sha256(raw.encode("utf-8")).hexdigest()


def hash_device_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def create_user_session(db: Session, user_id: int, ttl_seconds: int = SESSION_TTL_SECONDS) -> tuple[str, int]:
    now = int(time.time())
    expires = now + ttl_seconds
    raw_token, token_digest = generate_session_token()
    db.add(UserSession(token_hash=token_digest, user_id=user_id, expires=expires))
    db.commit()
    return raw_token, expires


def revoke_session_token(db: Session, raw_token: str) -> None:
    digest = hash_token(raw_token)
    db.execute(delete(UserSession).where(UserSession.token_hash == digest))
    db.commit()


def revoke_all_user_sessions(db: Session, user_id: int) -> None:
    db.execute(delete(UserSession).where(UserSession.user_id == user_id))
    db.commit()


def resolve_user_from_token(db: Session, raw_token: str | None) -> User | None:
    if not raw_token:
        return None
    digest = hash_token(raw_token.strip())
    now = int(time.time())
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == digest)
    ).first()
    if not row:
        return None
    sess, user = row
    if sess.expires <= now:
        db.delete(sess)
        db.commit()
        return None
    return user


def extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    return None


@dataclass(frozen=True)
class ActorContext:
    user: User
    token: str
    workspace_mode: str

    @property
    def id(self) -> int:
        return self.user.id

    @property
    def email(self) -> str:
        return self.user.email

    @property
    def role(self) -> str:
        return self.user.role

    @property
    def community_id(self) -> int:
        return self.user.community_id

    @property
    def building_id(self) -> int | None:
        return self.user.building_id

    @property
    def unit_id(self) -> int | None:
        return self.user.unit_id


def get_workspace_mode(db: Session, community_id: int) -> str:
    wm = db.get(WorkspaceMode, community_id)
    return wm.mode if wm else "real"


def get_current_actor(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> ActorContext:
    token = extract_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    user = resolve_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or invalid.")
    mode = get_workspace_mode(db, user.community_id)
    return ActorContext(user=user, token=token, workspace_mode=mode)


def require_roles(actor: ActorContext, allowed: Iterable[str]) -> None:
    if actor.role not in set(allowed):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions for this action.")


def get_authorized_meter_rows(
    db: Session,
    actor: ActorContext,
    building_id: int | None = None,
    unit_id: int | None = None,
    meter_id: int | None = None,
    resource: str | None = None,
) -> list[tuple[Meter, Unit, Floor, Building]]:
    """Return authorized (Meter, Unit, Floor, Building) tuples strictly within the actor's tenant and role scope."""
    stmt = (
        select(Meter, Unit, Floor, Building)
        .join(Unit, Meter.unit_id == Unit.id)
        .join(Floor, Unit.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .where(Building.community_id == actor.community_id)
    )
    if actor.role == "facility_manager":
        if actor.building_id is None:
            return []
        stmt = stmt.where(Building.id == actor.building_id)
    elif actor.role == "resident":
        if actor.unit_id is None:
            return []
        stmt = stmt.where(Unit.id == actor.unit_id)

    if building_id is not None:
        if actor.role == "facility_manager" and actor.building_id != building_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Building outside authorized scope.")
        if actor.role == "resident":
            own_bldg = db.execute(
                select(Building.id)
                .join(Floor, Floor.building_id == Building.id)
                .join(Unit, Unit.floor_id == Floor.id)
                .where(Unit.id == actor.unit_id)
            ).scalar_one_or_none()
            if own_bldg != building_id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Building outside authorized scope.")
        bldg = db.get(Building, building_id)
        if not bldg or bldg.community_id != actor.community_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Building not found.")
        stmt = stmt.where(Building.id == building_id)

    if unit_id is not None:
        if actor.role == "resident" and actor.unit_id != unit_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unit outside authorized scope.")
        unit_row = db.execute(
            select(Unit, Building)
            .join(Floor, Unit.floor_id == Floor.id)
            .join(Building, Floor.building_id == Building.id)
            .where(Unit.id == unit_id)
        ).first()
        if not unit_row or unit_row[1].community_id != actor.community_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unit not found.")
        if actor.role == "facility_manager" and unit_row[1].id != actor.building_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unit outside authorized building.")
        stmt = stmt.where(Unit.id == unit_id)

    if meter_id is not None:
        m_row = db.execute(
            select(Meter, Unit, Floor, Building)
            .join(Unit, Meter.unit_id == Unit.id)
            .join(Floor, Unit.floor_id == Floor.id)
            .join(Building, Floor.building_id == Building.id)
            .where(Meter.id == meter_id)
        ).first()
        if not m_row or m_row[3].community_id != actor.community_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meter not found.")
        if actor.role == "facility_manager" and m_row[3].id != actor.building_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Meter outside authorized building.")
        if actor.role == "resident" and m_row[1].id != actor.unit_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Meter outside authorized unit.")
        stmt = stmt.where(Meter.id == meter_id)

    if resource is not None:
        if resource not in ("electricity", "water"):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid resource filter.")
        stmt = stmt.where(Meter.resource == resource)

    stmt = stmt.order_by(Building.name.asc(), Floor.number.asc(), Unit.name.asc(), Meter.code.asc())
    return list(db.execute(stmt).all())


def get_authorized_meter_ids(
    db: Session,
    actor: ActorContext,
    building_id: int | None = None,
    unit_id: int | None = None,
    meter_id: int | None = None,
    resource: str | None = None,
) -> list[int]:
    rows = get_authorized_meter_rows(
        db, actor, building_id=building_id, unit_id=unit_id, meter_id=meter_id, resource=resource
    )
    return [row[0].id for row in rows]


def verify_meter_access(db: Session, actor: ActorContext, meter_id: int) -> tuple[Meter, Unit, Floor, Building]:
    rows = get_authorized_meter_rows(db, actor, meter_id=meter_id)
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meter not found.")
    return rows[0]


def verify_unit_access(db: Session, actor: ActorContext, unit_id: int) -> tuple[Unit, Floor, Building]:
    row = db.execute(
        select(Unit, Floor, Building)
        .join(Floor, Unit.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .where(Unit.id == unit_id)
    ).first()
    if not row or row[2].community_id != actor.community_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unit not found.")
    if actor.role == "facility_manager" and row[2].id != actor.building_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unit outside authorized building.")
    if actor.role == "resident" and row[0].id != actor.unit_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unit outside authorized scope.")
    return row
