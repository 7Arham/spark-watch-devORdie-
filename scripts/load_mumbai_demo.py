"""Safe loader for the fictional 365-day Mumbai stress-test dataset into an isolated DEMO workspace."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import getpass
import sys
from pathlib import Path

from sqlalchemy import select

from app.config import BASE_DIR, MIN_PASSWORD_LENGTH
from app.database import get_session_factory
from app.models import Building, Community, Floor, Meter, Reading, Tariff, Unit, User, WorkspaceMode
from app.security import hash_password
from app.services import log_audit
from scripts.upgrade_schema import upgrade_database_schema


def load_mumbai_workspace(mumbai_dir: Path, admin_email: str, admin_password: str, workspace_name: str = "Mumbai Multi-Site Stress Test (Demo)") -> dict[str, int | str]:
    readings_csv = mumbai_dir / "mumbai_hourly_readings.csv"
    meters_csv = mumbai_dir / "meters.csv"
    if not readings_csv.exists() or not meters_csv.exists():
        raise FileNotFoundError(f"Mumbai dataset not found in {mumbai_dir}. Run `python -m scripts.export_dataset --mumbai` first.")

    upgrade_database_schema()
    db = get_session_factory()()
    try:
        if db.execute(select(Community.id).where(Community.name == workspace_name)).first():
            raise RuntimeError(f"Workspace '{workspace_name}' already exists. Leaving existing data untouched.")
        if db.execute(select(User.id).where(User.email == admin_email.lower())).first():
            raise RuntimeError(f"Admin email '{admin_email}' already exists.")

        comm = Community(name=workspace_name, timezone="Asia/Kolkata")
        db.add(comm)
        db.flush()
        db.add(WorkspaceMode(community_id=comm.id, mode="demo"))
        db.add(Tariff(community_id=comm.id, electricity_first=5.0, electricity_second=7.0, electricity_third=9.0, water_per_kl=30.0, emission_factor=0.7))
        db.add(User(email=admin_email.lower(), password_hash=hash_password(admin_password), role="admin", community_id=comm.id))

        b_map: dict[str, Building] = {}
        u_map: dict[str, Unit] = {}
        m_map: dict[str, Meter] = {}

        with meters_csv.open("r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                bname = row["building"]
                if bname not in b_map:
                    b = Building(community_id=comm.id, name=bname, kind=row["building_type"])
                    db.add(b)
                    db.flush()
                    b_map[bname] = b
                    fl = Floor(building_id=b.id, number=1)
                    db.add(fl)
                    db.flush()
                    u = Unit(floor_id=fl.id, name=f"{bname} Main", occupants=int(row["occupants"]))
                    db.add(u)
                    db.flush()
                    u_map[bname] = u
                m = Meter(unit_id=u_map[bname].id, code=row["meter_code"], resource=row["resource"])
                db.add(m)
                db.flush()
                m_map[row["meter_code"]] = m

        batch: list[Reading] = []
        total = 0
        with readings_csv.open("r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                code = row["meter_code"]
                if code not in m_map:
                    continue
                ts_iso = row["timestamp_utc"].replace("Z", "+00:00")
                ts_epoch = int(dt.datetime.fromisoformat(ts_iso).timestamp())
                batch.append(
                    Reading(
                        meter_id=m_map[code].id,
                        timestamp=ts_epoch,
                        value=float(row["value"]),
                        source="simulated",
                        scenario=row["scenario"] or None,
                    )
                )
                total += 1
                if len(batch) >= 5000:
                    db.bulk_save_objects(batch)
                    batch.clear()
        if batch:
            db.bulk_save_objects(batch)

        log_audit(db, comm.id, "cli", "mumbai_loaded", f"Loaded {total} synthetic Mumbai readings across {len(m_map)} meters.")
        db.commit()
        return {"community_id": comm.id, "workspace_name": workspace_name, "meters": len(m_map), "readings": total}
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Load Mumbai stress-test dataset into an isolated DEMO workspace.")
    parser.add_argument("--dir", type=Path, default=BASE_DIR / "datasets" / "mumbai")
    parser.add_argument("--admin-email", default="mumbai-admin@sparkwatch.local")
    args = parser.parse_args()

    pw = getpass.getpass(f"Password for {args.admin_email} (min {MIN_PASSWORD_LENGTH} chars): ")
    if len(pw) < MIN_PASSWORD_LENGTH:
        print(f"ERROR: Password must be at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr)
        return 1
    try:
        res = load_mumbai_workspace(args.dir, args.admin_email, pw)
        print(res)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
