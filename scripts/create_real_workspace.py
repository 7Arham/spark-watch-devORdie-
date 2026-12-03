"""Create an isolated blank REAL workspace CLI (`python -m scripts.create_real_workspace`)."""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select

from app.config import MIN_PASSWORD_LENGTH
from app.database import get_session_factory
from app.models import Community, Tariff, User, WorkspaceMode
from app.security import hash_password
from app.services import log_audit
from scripts.upgrade_schema import upgrade_database_schema


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an isolated blank REAL workspace with an admin account.")
    parser.add_argument("--name", required=True, help="Community / property workspace name")
    parser.add_argument("--admin-email", required=True, help="New administrator email")
    parser.add_argument("--timezone", default="Asia/Kolkata", help="IANA timezone label (default: Asia/Kolkata)")
    args = parser.parse_args()

    pw1 = getpass.getpass(f"Admin password for {args.admin_email} (min {MIN_PASSWORD_LENGTH} chars): ")
    if len(pw1) < MIN_PASSWORD_LENGTH:
        print(f"ERROR: Password must be at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr)
        return 1
    pw2 = getpass.getpass("Confirm admin password: ")
    if pw1 != pw2:
        print("ERROR: Passwords do not match.", file=sys.stderr)
        return 1

    upgrade_database_schema()
    db = get_session_factory()()
    try:
        name = args.name.strip()
        email = args.admin_email.strip().lower()
        if db.execute(select(Community.id).where(Community.name == name)).first():
            print(f"ERROR: Community '{name}' already exists.", file=sys.stderr)
            return 1
        if db.execute(select(User.id).where(User.email == email)).first():
            print(f"ERROR: User email '{email}' already exists.", file=sys.stderr)
            return 1

        comm = Community(name=name, timezone=args.timezone.strip())
        db.add(comm)
        db.flush()
        db.add(WorkspaceMode(community_id=comm.id, mode="real"))
        db.add(
            Tariff(
                community_id=comm.id,
                electricity_first=5.0,
                electricity_second=7.0,
                electricity_third=9.0,
                water_per_kl=30.0,
                emission_factor=0.7,
            )
        )
        db.add(
            User(
                email=email,
                password_hash=hash_password(pw1),
                role="admin",
                community_id=comm.id,
            )
        )
        log_audit(db, comm.id, "cli", "workspace_created", f"Created blank REAL workspace '{name}' via CLI.")
        db.commit()
        print(f"Created blank REAL workspace '{name}' (community_id={comm.id}) with administrator {email}.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
