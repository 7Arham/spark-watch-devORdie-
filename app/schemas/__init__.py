"""Pydantic v2 request and response validation schemas."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.config import MIN_PASSWORD_LENGTH


def _validate_finite_nonneg(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("Value must be finite (NaN/Infinity rejected).")
    if value < 0:
        raise ValueError("Value must be non-negative.")
    return float(value)


def _validate_finite_pos(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("Value must be finite.")
    if value <= 0:
        raise ValueError("Value must be strictly positive.")
    return float(value)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class BuildingCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(default="residential", min_length=1, max_length=64)


class FloorCreate(BaseModel):
    building_id: int = Field(gt=0)
    number: int


class UnitCreate(BaseModel):
    floor_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=120)
    occupants: int = Field(default=0, ge=0, le=100000)


class MeterCreate(BaseModel):
    unit_id: int = Field(gt=0)
    code: str = Field(min_length=2, max_length=64)
    resource: Literal["electricity", "water"]


class ReadingCreate(BaseModel):
    meter_id: int = Field(gt=0)
    timestamp: str | int
    value: float

    @field_validator("value")
    @classmethod
    def check_value(cls, v: float) -> float:
        return _validate_finite_nonneg(v)


class CsvImportRequest(BaseModel):
    csv_text: str = Field(min_length=1)


class ThresholdCreate(BaseModel):
    meter_id: int = Field(gt=0)
    limit: float

    @field_validator("limit")
    @classmethod
    def check_limit(cls, v: float) -> float:
        return _validate_finite_pos(v)


class AlertScanRequest(BaseModel):
    days: int = Field(default=7, ge=1, le=90)
    meter_id: int | None = Field(default=None, gt=0)


class SimulatorRequest(BaseModel):
    meter_id: int = Field(gt=0)
    scenario: Literal["normal", "spike", "leak"] = "normal"


class TariffUpdate(BaseModel):
    electricity_first: float = Field(ge=0)
    electricity_second: float = Field(ge=0)
    electricity_third: float = Field(ge=0)
    water_per_kl: float = Field(ge=0)
    emission_factor: float = Field(ge=0)

    @field_validator("electricity_first", "electricity_second", "electricity_third", "water_per_kl", "emission_factor")
    @classmethod
    def check_finite(cls, v: float) -> float:
        return _validate_finite_nonneg(v)


class GoalCreate(BaseModel):
    resource: Literal["electricity", "water"]
    reduction_target_pct: float = Field(gt=0, le=100)
    days: int = Field(ge=1, le=365)
    start_date: str | None = None

    @field_validator("reduction_target_pct")
    @classmethod
    def check_pct(cls, v: float) -> float:
        if not math.isfinite(v) or v <= 0 or v > 100:
            raise ValueError("reduction_target_pct must be > 0 and <= 100.")
        return float(v)


class CustomForecastRequest(BaseModel):
    csv_text: str = Field(min_length=1)
    resource: Literal["electricity", "water"] = "electricity"
    building: str | None = None


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    timezone: str = Field(default="Asia/Kolkata", min_length=2, max_length=64)
    admin_email: str = Field(min_length=5, max_length=255)
    admin_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=256)


class StaffCreateRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=256)
    role: Literal["facility_manager", "resident"]
    building_id: int | None = Field(default=None, gt=0)
    unit_id: int | None = Field(default=None, gt=0)


class DeviceKeyCreateRequest(BaseModel):
    meter_id: int = Field(gt=0)
    label: str = Field(min_length=2, max_length=120)


class DeviceIngestRequest(BaseModel):
    timestamp: str
    value: float

    @field_validator("value")
    @classmethod
    def check_val(cls, v: float) -> float:
        return _validate_finite_nonneg(v)


class WorkOrderCreateRequest(BaseModel):
    meter_id: int = Field(gt=0)
    alert_id: int | None = Field(default=None, gt=0)
    title: str = Field(min_length=3, max_length=200)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    assignee_label: str = Field(default="", max_length=120)
    due: str | int | None = None


class WorkOrderUpdateRequest(BaseModel):
    status: Literal["open", "in_progress", "closed"] | None = None
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    assignee_label: str | None = Field(default=None, max_length=120)
    due: str | int | None = None
    resolution: str | None = Field(default=None, max_length=3000)


class ComplaintCreateRequest(BaseModel):
    unit_id: int = Field(gt=0)
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=10, max_length=3000)
    category: Literal["electricity", "water", "meter", "maintenance", "other"] = "maintenance"
    priority: Literal["low", "normal", "high", "urgent"] = "normal"


class ComplaintUpdateRequest(BaseModel):
    status: Literal["open", "in_progress", "resolved"] | None = None
    assignee_id: int | None = Field(default=None, gt=0)
    clear_assignee: bool = False
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    note: str = Field(min_length=3, max_length=2000)


class ComplaintCommentRequest(BaseModel):
    note: str = Field(min_length=1, max_length=2000)
