import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.config import normalize_database_url
from app.database import get_session_factory, reset_engine_cache
from app.main import app
from app.models import User
from app.security import hash_password, verify_password
from scripts.deploy import prepare
from scripts.upgrade_schema import _alembic_config
from tests.conftest import TEST_PASSWORD, auth_headers


def test_password_storage_and_salt(seeded_client):
    with get_session_factory()() as db:
        users = db.execute(select(User)).scalars().all()
        assert len(users) == 3
        hashes = [u.password_hash for u in users]
        assert len(set(hashes)) == 3
        assert all(h.startswith('scrypt$') and TEST_PASSWORD not in h and verify_password(TEST_PASSWORD, h) for h in hashes)
    assert hash_password(TEST_PASSWORD) != hash_password(TEST_PASSWORD)


def test_frontend_routes_assets_and_api(seeded_client):
    for page in ('login','dashboard','analytics','live_monitor','community','meters','alerts','billing','sustainability','reports','operations','complaints'):
        response = seeded_client.get('/'+page)
        assert response.status_code == 200
        assert 'text/html' in response.headers['content-type']
        assert '/static/js/app.js' in response.text
    assert seeded_client.get('/static/js/app.js').status_code == 200
    assert seeded_client.get('/static/css/main.css').status_code == 200
    assert seeded_client.get('/api/meters').status_code == 401
    assert seeded_client.get('/api/meters', headers=auth_headers(seeded_client, 'admin@sparkwatch.local')).status_code == 200


def test_postgres_url_normalization_and_escaped_password(monkeypatch):
    url = 'postgres://demo:p%40ss%25word@localhost:5432/spark'
    monkeypatch.setenv('DATABASE_URL', url)
    expected = 'postgresql+psycopg://demo:p%40ss%25word@localhost:5432/spark'
    assert normalize_database_url(url) == expected
    assert _alembic_config().get_main_option('sqlalchemy.url') == expected


def test_hosted_start_refuses_sqlite(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///:memory:')
    with pytest.raises(RuntimeError, match='PostgreSQL'):
        prepare()


def test_health_fails_when_schema_missing(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path / "empty.db"}')
    reset_engine_cache()
    try:
        with TestClient(app) as client:
            assert client.get('/api/health').status_code == 503
    finally:
        reset_engine_cache()
