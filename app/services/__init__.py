"""Shared timestamp parsing, CSV sanitization, and audit logging helpers."""

from __future__ import annotations

import datetime as dt
import math
import time
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models import OperationsAudit


def utc_now_epoch() -> int:
    return int(time.time())


def epoch_to_iso_utc(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_hourly_utc_timestamp(raw: str | int, *, allow_future: bool = False) -> int:
    """Parse an explicit-timezone ISO-8601 string (or int epoch) and validate UTC hourly alignment & non-future."""
    if isinstance(raw, bool):
        raise ValueError("Timestamp must be an ISO-8601 string with timezone or UTC epoch integer.")
    if isinstance(raw, int):
        ts = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            raise ValueError("Timestamp is required.")
        if text.isdigit():
            ts = int(text)
        else:
            normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
            try:
                parsed = dt.datetime.fromisoformat(normalized)
            except ValueError as exc:
                raise ValueError(f"Invalid ISO-8601 timestamp: {raw}") from exc
            if parsed.tzinfo is None:
                raise ValueError("Timestamp must include an explicit timezone offset or 'Z' (UTC).")
            ts_float = parsed.astimezone(dt.timezone.utc).timestamp()
            if not math.isfinite(ts_float) or abs(ts_float - round(ts_float)) > 1e-6:
                raise ValueError("Timestamp must align to whole seconds.")
            ts = int(round(ts_float))
    else:
        raise ValueError("Unsupported timestamp format.")

    if ts < 946684800:  # 2000-01-01T00:00:00Z
        raise ValueError("Timestamp is out of supported range (must be >= 2000-01-01 UTC).")
    if ts % 3600 != 0:
        raise ValueError("Timestamp must be UTC hour-aligned (minutes and seconds must be 00:00).")

    now = utc_now_epoch()
    if not allow_future and ts > now:
        raise ValueError("Timestamp cannot be in the future.")
    return ts


def parse_optional_due_timestamp(raw: str | int | None) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, int):
        return raw
    text = str(raw).strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        try:
            d = dt.date.fromisoformat(text)
            return int(dt.datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=dt.timezone.utc).timestamp())
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid due date.") from exc
    normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = dt.datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid due timestamp.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return int(parsed.astimezone(dt.timezone.utc).timestamp())


def sanitize_csv_cell(value: Any) -> str:
    """Protect against spreadsheet formula injection (=, +, -, @, tab, CR)."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def log_audit(db: Session, community_id: int, actor: str, action: str, detail: str) -> OperationsAudit:
    entry = OperationsAudit(
        community_id=community_id,
        actor=actor,
        action=action,
        detail=detail,
        created=utc_now_epoch(),
    )
    db.add(entry)
    return entry
