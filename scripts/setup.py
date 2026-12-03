"""Interactive first-run setup (`python -m scripts.setup`).

Applies Alembic migrations safely, prompts the operator for a demo account password
(minimum 12 characters, hidden input with retry; never hardcoded), and seeds the
deterministic Greenview Campus demo workspace only on a fresh database.
"""

from __future__ import annotations

import getpass
import os
import sys

from sqlalchemy import select

from app.config import MIN_PASSWORD_LENGTH
from app.data_generator import seed_demo_workspace
from app.database import get_session_factory
from app.models import Community
from scripts.upgrade_schema import upgrade_database_schema


def prompt_operator_password() -> str:
    env_pw = os.getenv("SPARK_SETUP_PASSWORD", "").strip()
    if env_pw:
        if len(env_pw) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"SPARK_SETUP_PASSWORD must be at least {MIN_PASSWORD_LENGTH} characters.")
        return env_pw

    print("")
    print("Spark Watch Demo Account Password Setup")
    print("---------------------------------------")
    print(f"Choose a local password (minimum {MIN_PASSWORD_LENGTH} characters) for the three seeded demo accounts:")
    print("  - admin@sparkwatch.local")
    print("  - manager@sparkwatch.local")
    print("  - resident@sparkwatch.local")
    print("Suggested local-only example format (not a default): SparkWatch@2026")
    print("")

    for _attempt in range(5):
        pw1 = getpass.getpass("Enter password (hidden): ")
        if len(pw1) < MIN_PASSWORD_LENGTH:
            print(f"Password too short. Must be at least {MIN_PASSWORD_LENGTH} characters. Please retry.")
            continue
        pw2 = getpass.getpass("Confirm password (hidden): ")
        if pw1 != pw2:
            print("Passwords did not match. Please retry.")
            continue
        return pw1

    raise RuntimeError("Exceeded maximum password entry attempts.")


def main() -> int:
    print("Step 1/2: Checking and upgrading database schema via Alembic...")
    try:
        res = upgrade_database_schema()
        print(f"  Schema ready: {res}")
    except Exception as exc:
        print(f"ERROR during schema migration: {exc}", file=sys.stderr)
        return 1

    session_factory = get_session_factory()
    db = session_factory()
    try:
        existing = db.execute(select(Community.id)).first()
        if existing is not None:
            print("Step 2/2: Existing workspace detected. Preserving all accounts, passwords, and readings.")
            return 0

        password = prompt_operator_password()
        print("Step 2/2: Seeding deterministic 60-day Greenview Campus (Demo) workspace...")
        summary = seed_demo_workspace(db, password)
        print(
            f"  Seeded community_id={summary['community_id']} with {summary['meters']} meters, "
            f"{summary['readings']} hourly readings, {summary['initial_alerts']} initial alerts."
        )
        print("")
        print("Setup complete. Start the server with:")
        print("  uvicorn app.main:app --host 127.0.0.1 --port 8000")
        return 0
    except Exception as exc:
        print(f"ERROR during setup: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
