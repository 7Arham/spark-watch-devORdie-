"""Application configuration and environment normalization."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEFAULT_SQLITE_URL = f"sqlite:///{(BASE_DIR / 'spark_watch.db').as_posix()}"


def normalize_database_url(raw_url: str | None) -> str:
    """Normalize PostgreSQL URLs to psycopg v3 dialect and default to local SQLite."""
    if not raw_url or not raw_url.strip():
        return DEFAULT_SQLITE_URL
    url = raw_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def get_database_url() -> str:
    return normalize_database_url(os.getenv("DATABASE_URL"))


def get_trusted_origins() -> set[str]:
    raw = os.getenv(
        "SPARK_TRUSTED_ORIGINS",
        "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:3000,http://localhost:3000",
    )
    return {item.strip().rstrip("/") for item in raw.split(",") if item.strip()}


def get_session_pepper() -> str:
    return os.getenv("SPARK_SESSION_PEPPER", "")


def allow_iframe_embedding() -> bool:
    return os.getenv("SPARK_ALLOW_IFRAME", "0") == "1"


SESSION_TTL_SECONDS = 8 * 3600  # 8-hour bearer session lifetime
MIN_PASSWORD_LENGTH = 12
IST_OFFSET_SECONDS = 5 * 3600 + 30 * 60  # Asia/Kolkata UTC+05:30

CSV_MAX_ROWS = 5000
CSV_MAX_CHARS = 1_000_000

CUSTOM_FORECAST_MAX_BYTES = 22 * 1024 * 1024
CUSTOM_FORECAST_MAX_DAILY_ROWS = 3660
CUSTOM_FORECAST_MAX_HOURLY_ROWS = 150_000
