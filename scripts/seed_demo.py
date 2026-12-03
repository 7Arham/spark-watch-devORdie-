"""Deterministic demo seeder CLI (`python -m scripts.seed_demo`)."""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import delete, select

from app.config import get_database_url
from app.data_generator import seed_demo_workspace
from app.database import get_session_factory
from app.models import Community, WorkspaceMode
from scripts.setup import prompt_operator_password
from scripts.upgrade_schema import _sqlite_path_from_url, backup_sqlite_file, upgrade_database_schema


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed Spark Watch demo workspace.")
    parser.add_argument("--days", type=int, default=60, help="Number of historical days to generate (default: 60)")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic RNG seed (default: 42)")
    parser.add_argument(
        "--reset-demo",
        action="store_true",
        help="Reset ONLY the DEMO workspace after creating a backup (never touches REAL workspaces).",
    )
    parser.add_argument(
        "--confirm-reset",
        action="store_true",
        help="Explicit confirmation required together with --reset-demo.",
    )
    args = parser.parse_args()

    upgrade_database_schema()
    db = get_session_factory()()
    try:
        if args.reset_demo:
            if not args.confirm_reset:
                print("ERROR: --reset-demo requires explicit --confirm-reset flag.", file=sys.stderr)
                return 2
            sqlite_path = _sqlite_path_from_url(get_database_url())
            if sqlite_path and sqlite_path.exists():
                bak = backup_sqlite_file(sqlite_path)
                print(f"Created backup before demo reset: {bak}")
            demo_ids = list(
                db.execute(select(WorkspaceMode.community_id).where(WorkspaceMode.mode == "demo")).scalars().all()
            )
            if demo_ids:
                db.execute(delete(Community).where(Community.id.in_(demo_ids)))
                db.commit()
                print(f"Removed {len(demo_ids)} demo workspace(s); REAL workspaces untouched.")

        pw = prompt_operator_password()
        res = seed_demo_workspace(db, pw, days=args.days, seed=args.seed)
        print(res)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
