"""SQLAlchemy 2 ORM models matching the Spark Watch V3 relational contract."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Community(Base):
    __tablename__ = "communities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")

    buildings: Mapped[list["Building"]] = relationship(back_populates="community", cascade="all, delete-orphan")
    tariff: Mapped["Tariff | None"] = relationship(back_populates="community", uselist=False, cascade="all, delete-orphan")
    workspace_mode: Mapped["WorkspaceMode | None"] = relationship(back_populates="community", uselist=False, cascade="all, delete-orphan")


class Building(Base):
    __tablename__ = "buildings"
    __table_args__ = (UniqueConstraint("community_id", "name", name="uq_buildings_community_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False, default="residential")

    community: Mapped["Community"] = relationship(back_populates="buildings")
    floors: Mapped[list["Floor"]] = relationship(back_populates="building", cascade="all, delete-orphan")


class Floor(Base):
    __tablename__ = "floors"
    __table_args__ = (UniqueConstraint("building_id", "number", name="uq_floors_building_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)

    building: Mapped["Building"] = relationship(back_populates="floors")
    units: Mapped[list["Unit"]] = relationship(back_populates="floor", cascade="all, delete-orphan")


class Unit(Base):
    __tablename__ = "units"
    __table_args__ = (
        UniqueConstraint("floor_id", "name", name="uq_units_floor_name"),
        CheckConstraint("occupants >= 0", name="ck_units_occupants_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    floor_id: Mapped[int] = mapped_column(ForeignKey("floors.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    occupants: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    floor: Mapped["Floor"] = relationship(back_populates="units")
    meters: Mapped[list["Meter"]] = relationship(back_populates="unit", cascade="all, delete-orphan")


class Meter(Base):
    __tablename__ = "meters"
    __table_args__ = (
        CheckConstraint("resource IN ('electricity', 'water')", name="ck_meters_resource"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    resource: Mapped[str] = mapped_column(String(16), nullable=False)

    unit: Mapped["Unit"] = relationship(back_populates="meters")
    readings: Mapped[list["Reading"]] = relationship(back_populates="meter", cascade="all, delete-orphan")
    threshold: Mapped["Threshold | None"] = relationship(back_populates="meter", uselist=False, cascade="all, delete-orphan")
    alerts: Mapped[list["Alert"]] = relationship(back_populates="meter", cascade="all, delete-orphan")
    device_keys: Mapped[list["DeviceKey"]] = relationship(back_populates="meter", cascade="all, delete-orphan")


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (
        UniqueConstraint("meter_id", "timestamp", name="uq_readings_meter_timestamp"),
        CheckConstraint("value >= 0", name="ck_readings_value_nonneg"),
        CheckConstraint("source IN ('manual', 'csv', 'simulated', 'device')", name="ck_readings_source"),
        Index("ix_readings_timestamp", "timestamp"),
        Index("ix_readings_meter_timestamp", "meter_id", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meter_id: Mapped[int] = mapped_column(ForeignKey("meters.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[int] = mapped_column(Integer, nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(24), nullable=False)
    scenario: Mapped[str | None] = mapped_column(String(64), nullable=True)

    meter: Mapped["Meter"] = relationship(back_populates="readings")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'facility_manager', 'resident')", name="ck_users_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), nullable=False, index=True)
    building_id: Mapped[int | None] = mapped_column(ForeignKey("buildings.id", ondelete="SET NULL"), nullable=True)
    unit_id: Mapped[int | None] = mapped_column(ForeignKey("units.id", ondelete="SET NULL"), nullable=True)

    sessions: Mapped[list["UserSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UserSession(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    expires: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    user: Mapped["User"] = relationship(back_populates="sessions")


class Threshold(Base):
    __tablename__ = "thresholds"
    __table_args__ = (CheckConstraint('"limit" > 0', name="ck_thresholds_limit_pos"),)

    meter_id: Mapped[int] = mapped_column(ForeignKey("meters.id", ondelete="CASCADE"), primary_key=True)
    limit: Mapped[float] = mapped_column("limit", Float, nullable=False)

    meter: Mapped["Meter"] = relationship(back_populates="threshold")


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint("meter_id", "timestamp", "kind", name="uq_alerts_meter_time_kind"),
        CheckConstraint("status IN ('open', 'resolved')", name="ck_alerts_status"),
        Index("ix_alerts_meter_status", "meter_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meter_id: Mapped[int] = mapped_column(ForeignKey("meters.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    expected: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")

    meter: Mapped["Meter"] = relationship(back_populates="alerts")


class Goal(Base):
    __tablename__ = "goals"
    __table_args__ = (
        CheckConstraint("resource IN ('electricity', 'water')", name="ck_goals_resource"),
        CheckConstraint("reduction_target_pct > 0 AND reduction_target_pct <= 100", name="ck_goals_pct"),
        CheckConstraint("days > 0", name="ck_goals_days_pos"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), nullable=False, index=True)
    resource: Mapped[str] = mapped_column(String(16), nullable=False)
    reduction_target_pct: Mapped[float] = mapped_column(Float, nullable=False)
    start: Mapped[int] = mapped_column(Integer, nullable=False)
    days: Mapped[int] = mapped_column(Integer, nullable=False)


class Tariff(Base):
    __tablename__ = "tariffs"

    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), primary_key=True)
    electricity_first: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    electricity_second: Mapped[float] = mapped_column(Float, nullable=False, default=7.0)
    electricity_third: Mapped[float] = mapped_column(Float, nullable=False, default=9.0)
    water_per_kl: Mapped[float] = mapped_column(Float, nullable=False, default=30.0)
    emission_factor: Mapped[float] = mapped_column(Float, nullable=False, default=0.7)

    community: Mapped["Community"] = relationship(back_populates="tariff")


class WorkspaceMode(Base):
    __tablename__ = "workspace_modes"
    __table_args__ = (
        CheckConstraint("mode IN ('demo', 'real')", name="ck_workspace_modes_mode"),
    )

    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="real")

    community: Mapped["Community"] = relationship(back_populates="workspace_mode")


class DeviceKey(Base):
    __tablename__ = "device_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meter_id: Mapped[int] = mapped_column(ForeignKey("meters.id", ondelete="CASCADE"), nullable=False, index=True)
    digest: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created: Mapped[int] = mapped_column(Integer, nullable=False)
    last_seen: Mapped[int | None] = mapped_column(Integer, nullable=True)

    meter: Mapped["Meter"] = relationship(back_populates="device_keys")


class WorkOrder(Base):
    __tablename__ = "work_orders"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'in_progress', 'closed')", name="ck_work_orders_status"),
        CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="ck_work_orders_priority"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meter_id: Mapped[int] = mapped_column(ForeignKey("meters.id", ondelete="CASCADE"), nullable=False, index=True)
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("alerts.id", ondelete="SET NULL"), unique=True, nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    assignee_label: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    due: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created: Mapped[int] = mapped_column(Integer, nullable=False)
    updated: Mapped[int] = mapped_column(Integer, nullable=False)
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)


class OperationsAudit(Base):
    __tablename__ = "operations_audit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(255), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    created: Mapped[int] = mapped_column(Integer, nullable=False, index=True)


class Complaint(Base):
    __tablename__ = "complaints"
    __table_args__ = (
        CheckConstraint("category IN ('electricity', 'water', 'meter', 'maintenance', 'other')", name="ck_complaints_category"),
        CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="ck_complaints_priority"),
        CheckConstraint("status IN ('open', 'in_progress', 'resolved')", name="ck_complaints_status"),
        Index("ix_complaints_community_status", "community_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    community_id: Mapped[int] = mapped_column(ForeignKey("communities.id", ondelete="CASCADE"), nullable=False)
    unit_id: Mapped[int] = mapped_column(ForeignKey("units.id", ondelete="CASCADE"), nullable=False, index=True)
    reporter_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created: Mapped[int] = mapped_column(Integer, nullable=False)
    updated: Mapped[int] = mapped_column(Integer, nullable=False)

    events: Mapped[list["ComplaintEvent"]] = relationship(
        back_populates="complaint", cascade="all, delete-orphan", order_by="ComplaintEvent.created.asc(), ComplaintEvent.id.asc()"
    )


class ComplaintEvent(Base):
    __tablename__ = "complaint_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created: Mapped[int] = mapped_column(Integer, nullable=False)

    complaint: Mapped["Complaint"] = relationship(back_populates="events")
