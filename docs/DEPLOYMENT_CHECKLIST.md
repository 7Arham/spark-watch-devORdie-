# Competition deployment checklist

This release preserves the uploaded Google AI Studio project's actual FastAPI/Jinja2 frontend and backend. The React/Vite preview scaffolding remains for compatibility but is not needed for hosting. Use the Python runtime, not npm or the AI Studio preview bootstrap.

## Local verification (Windows)
Extract to a new folder. Keep your existing database and original source as a backup. Run these from the folder containing requirements.txt:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m scripts.setup
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Choose a private 12+ character password. For a copied existing database, its old accounts/passwords remain; setup does not reset them. Use `python -m scripts.reset_password admin@sparkwatch.local` in the project environment if needed. Never commit .env or database files.

## Host on Render with a new PostgreSQL database
1. Push this project's source to an empty GitHub repository. No .env, database, virtual environment or secrets.
2. Create Render Postgres. Select a plan appropriate for the demo, check price and expiration. Choose the same region as the web service. Copy the internal database URL privately.
3. Create a Render Web Service from your repository. Runtime Python 3. Build command `pip install -r requirements.txt`. Start command `python -m scripts.deploy`. Health check `/api/health`. One instance.
4. In the service Environment settings, set DATABASE_URL to the internal PostgreSQL URL and SPARK_SETUP_PASSWORD to a new strong unique private demo password (not the public example). Optionally set SPARK_SESSION_PEPPER to a persistent random secret before first setup; changing it invalidates existing sessions. Set SPARK_ALLOW_IFRAME=0. Set SPARK_TRUSTED_ORIGINS to the actual service HTTPS origin when assigned.
5. Deploy. The hosted launcher requires PostgreSQL, applies migrations and seeds the demo only if there are no communities. It does not transfer your local SQLite data. On later starts it preserves existing accounts/data. Remove the first-run setup password from hosting settings after success if desired. Do not share admin credentials publicly.
6. Open the service HTTPS URL /api/health; expect status ok and database connected. Log in at /login as admin@sparkwatch.local using the chosen hosted password. The demo manager and resident share that initial password; change them separately via the reset CLI in an authorized host shell if sharing accounts beyond a private demo.
7. Submit a resident complaint, change its status as administrator, restart/redeploy and check that the record persists. Test resident scope, custom forecast CSV, meter simulation, and report downloads.

Render docs: https://render.com/docs/deploy-fastapi and https://render.com/docs/postgresql-creating-connecting

## Local PostgreSQL test before hosting (optional)
Install PostgreSQL and create an empty database and least-privilege application owner. In an isolated terminal set DATABASE_URL to its connection URL; set SPARK_SETUP_PASSWORD privately, run `python -m scripts.deploy`. Do not use production data for testing. SQLite automated tests deliberately use isolated temporary databases, not your configured hosted database.

## Verification performed on 2026-12-03
- Original suite: 15 passed.
- Updated suite: 20 passed (8 deprecation warnings). New checks: individual password salts, 12 HTML routes and assets, auth API access, percent-encoded PostgreSQL URLs, hosted SQLite refusal, incomplete-schema readiness.
- JavaScript syntax check passed.
- Offline PostgreSQL Alembic SQL generation passed (three revisions). No running PostgreSQL server or psycopg driver was available in this environment. Live PostgreSQL migration/seed/API execution remains unverified.
- Fresh SQLite setup and local HTTP health check succeeded. Chromium navigation blocked with ERR_BLOCKED_BY_ADMINISTRATOR; browser interactions remain unverified.
- Docker image build, Windows launcher execution and actual cloud deployment not performed.

## Changes
- Seed each demo password independently, ensuring unique salts. Existing hashes are not rewritten automatically: use reset_password for each existing account to rotate salts and revoke sessions.
- Escape percent characters in database URL values passed through Alembic ConfigParser.
- Add schema-aware readiness check with HTTP 503 for unavailable or incomplete database.
- Add PostgreSQL-only hosted entry point, Dockerfile and private first-run secret requirement.
- Improve Windows launcher working directory, pip recovery and failure handling.
- Add five automated regression tests.

## Release caveats
Competition demo, not a production security certification. Browser bearer sessions remain in sessionStorage, and production-grade login throttling, cookie/CSRF migration, load testing and physical device field validation are not completed. Do not host sensitive resident information yet. The legacy AI Studio preview bootstrap uses a demo password and allows embedding; do not use that bootstrap for public hosting. The new hosted entry point avoids it. Use HTTPS and restrict database access. No actual cloud resources were provisioned.
