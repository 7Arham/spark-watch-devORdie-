"""Safe schema migration & V2 SQLite upgrade utility (`python -m scripts.upgrade_schema`)."""

from __future__ import annotations

import datetime as dt
import shutil
import sqlite3
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.config import BASE_DIR, get_database_url
from app.database import create_app_engine, reset_engine_cache

V1_TABLES = {
    "communities",
    "buildings",
    "floors",
    "units",
    "meters",
    "readings",
    "users",
    "sessions",
    "thresholds",
    "alerts",
    "goals",
    "tariffs",
}
V2_TABLES = V1_TABLES | {
    "workspace_modes",
    "device_keys",
    "work_orders",
    "operations_audit",
}
V3_TABLES = V2_TABLES | {
    "complaints",
    "complaint_events",
}


def _alembic_config() -> Config:
    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", get_database_url().replace("%", "%%"))
    return cfg


def backup_sqlite_file(db_path: Path) -> Path:
    """Create a WAL-safe timestamped SQLite backup using SQLite online backup API."""
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_path = db_path.with_name(f"{db_path.name}.bak_{stamp}")
    if db_path.exists():
        src = sqlite3.connect(str(db_path))
        dst = sqlite3.connect(str(backup_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    else:
        shutil.copy2(db_path, backup_path)
    return backup_path


def _sqlite_path_from_url(url: str) -> Path | None:
    if not url.startswith("sqlite:///"):
        return None
    raw = url[len("sqlite:///") :]
    if raw == ":memory:":
        return None
    p = Path(raw)
    return p if p.is_absolute() else (BASE_DIR / p).resolve()


def upgrade_database_schema(database_url: str | None = None) -> dict[str, str]:
    """Upgrade fresh or recognized V1/V2/V3 databases to Alembic head; refuse unrecognized schemas."""
    url = database_url or get_database_url()
    eng = create_app_engine(url)
    try:
        insp = inspect(eng)
        existing = set(insp.get_table_names())
    finally:
        eng.dispose()

    cfg = _alembic_config()
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))

    # Fresh database (no tables yet)
    if not existing:
        command.upgrade(cfg, "head")
        reset_engine_cache()
        return {"action": "fresh_upgrade", "revision": "head"}

    # Already Alembic-versioned
    if "alembic_version" in existing:
        command.upgrade(cfg, "head")
        reset_engine_cache()
        return {"action": "alembic_upgrade", "revision": "head"}

    # Unversioned database: only allowed for recognized SQLite V1/V2/V3 schemas
    sqlite_path = _sqlite_path_from_url(url)
    if sqlite_path is None:
        raise RuntimeError(
            "Unversioned non-SQLite database detected. Perform a DBA-authorized backup and manual Alembic stamp/upgrade."
        )

    non_internal = {t for t in existing if not t.startswith("sqlite_")}
    if non_internal == V3_TABLES:
        stamp_rev = "0003_complaints"
    elif non_internal == V2_TABLES:
        stamp_rev = "0002_operations"
    elif non_internal == V1_TABLES:
        stamp_rev = "0001_initial_schema"
    else:
        raise RuntimeError(
            f"Refusing to upgrade unrecognized unversioned schema. Found tables: {sorted(non_internal)}"
        )

    backup_path = backup_sqlite_file(sqlite_path)
    command.stamp(cfg, stamp_rev)
    command.upgrade(cfg, "head")
    reset_engine_cache()
    return {
        "action": "upgraded_unversioned_sqlite",
        "stamped_from": stamp_rev,
        "revision": "head",
        "backup": str(backup_path),
    }


def main() -> int:
    try:
        result = upgrade_database_schema()
        print(f"Schema upgrade complete: {result}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
