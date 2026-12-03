"""Password reset recovery CLI (`python -m scripts.reset_password <email>`)."""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select

from app.config import MIN_PASSWORD_LENGTH
from app.database import get_session_factory
from app.models import User
from app.security import hash_password, revoke_all_user_sessions


def reset_user_password(email: str, new_password: str) -> bool:
    """Update user password hash and revoke all existing sessions without deleting any readings or records."""
    db = get_session_factory()()
    try:
        user = db.execute(select(User).where(User.email == email.strip().lower())).scalar_one_or_none()
        if user is None:
            return False
        user.password_hash = hash_password(new_password)
        db.commit()
        revoke_all_user_sessions(db, user.id)
        return True
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset a Spark Watch user password and revoke active sessions.")
    parser.add_argument("email", help="User email address")
    args = parser.parse_args()

    pw1 = getpass.getpass(f"New password for {args.email} (min {MIN_PASSWORD_LENGTH} chars): ")
    if len(pw1) < MIN_PASSWORD_LENGTH:
        print(f"ERROR: Password must be at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr)
        return 1
    pw2 = getpass.getpass("Confirm new password: ")
    if pw1 != pw2:
        print("ERROR: Passwords do not match.", file=sys.stderr)
        return 1

    ok = reset_user_password(args.email, pw1)
    if not ok:
        print(f"ERROR: No account found for '{args.email}'.", file=sys.stderr)
        return 1
    print(f"Password updated and all active sessions revoked for {args.email}. All meter readings preserved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
