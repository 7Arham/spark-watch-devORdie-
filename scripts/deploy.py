"""Start a single-instance hosted competition demo, using PostgreSQL only."""
from __future__ import annotations

import os
import sys
from sqlalchemy import select
from app.config import get_database_url, MIN_PASSWORD_LENGTH
from app.database import get_session_factory
from app.models import Community
from scripts.upgrade_schema import upgrade_database_schema
from scripts.setup import main as setup


def prepare() -> None:
    if not get_database_url().startswith('postgresql+psycopg://'):
        raise RuntimeError('Hosted deployment requires DATABASE_URL pointing to PostgreSQL. SQLite remains available for local use.')
    os.environ['SPARK_ALLOW_IFRAME'] = '0'
    upgrade_database_schema()
    with get_session_factory()() as db:
        empty = db.execute(select(Community.id).limit(1)).first() is None
    if empty:
        password = os.getenv('SPARK_SETUP_PASSWORD', '')
        if len(password.strip()) < MIN_PASSWORD_LENGTH or password.strip() == 'SparkWatch@2026':
            raise RuntimeError('Set a unique SPARK_SETUP_PASSWORD (12+ characters) before first hosted setup; do not use the published demo password.')
        if setup() != 0:
            raise RuntimeError('Initial demo setup failed.')
    os.environ.pop('SPARK_SETUP_PASSWORD', None)


def main() -> None:
    prepare()
    import uvicorn
    uvicorn.run('app.main:app', host='0.0.0.0', port=int(os.getenv('PORT', '8000')), workers=1)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'Deployment startup failed ({type(exc).__name__}). Check PostgreSQL connection, migrations and first-run secret configuration.', file=sys.stderr)
        raise SystemExit(1) from None
