# Spark Watch
#deployed link : 
https://spark-watch.onrender.com
#pass: aranyak12345
**Monitor smarter. Detect earlier. Consume responsibly.**

Spark Watch is a Community & Operational Resource Intelligence Platform for residential societies, campuses, offices, and multi-building properties. It closes the full operational loop:

`Set up -> Record -> Analyse -> Alert -> Assign -> Repair -> Verify -> Prevent`

## Technology Stack

- **Backend**: Python 3.12, FastAPI, Uvicorn, SQLAlchemy 2 ORM, Alembic, Pydantic, Jinja2, WebSockets
- **Database**: SQLite (local default with foreign keys & WAL enabled), PostgreSQL via `psycopg` (production configuration)
- **Machine Learning**: NumPy, scikit-learn (causal median/MAD + Isolation Forest anomaly detection; adaptive Weekday Baseline vs RandomForestRegressor 30-day forecasting)
- **Frontend**: HTML5 Jinja2 templates, custom CSS (dark-first emerald & coherent light themes), vanilla JavaScript, native responsive SVG charts (zero mandatory CDN or frontend build pipeline)

## Quick Start (Linux / macOS)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

# 1. Migrate schema and interactively set demo account password (min 12 chars)
python -m scripts.setup

# 2. Optional: export reproducible datasets & run chronological ML evaluation
python -m scripts.export_dataset --mumbai
python -m app.ml.training

# 3. Run the web application
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/login` and sign in with `admin@sparkwatch.local`, `manager@sparkwatch.local`, or `resident@sparkwatch.local` using the password you entered during setup.

## Quick Start (Windows)

Double-click `START_SPARK_WATCH.bat`, or run in PowerShell:

```powershell
.\setup.ps1
.\run.ps1
```

## Hosted deployment (PostgreSQL)

See [deployment checklist](docs/DEPLOYMENT_CHECKLIST.md) for Render setup, database configuration, first-run secrets and verification. Use `python -m scripts.deploy` as the hosted start command. It refuses SQLite for hosted deployments. The local SQLite workflow remains unchanged. The supplied Dockerfile uses the same PostgreSQL-only entry point; provide DATABASE_URL and a private SPARK_SETUP_PASSWORD via environment variables. Do not use the AI Studio preview bootstrap for hosting.

## Running Tests & Migrations

```bash
python -m pytest -q
python -m alembic check
python -m app.ml.training
```

## Key CLI Utilities

- `python -m scripts.setup` — Safe Alembic upgrade + interactive demo password setup (preserves existing data).
- `python -m scripts.create_real_workspace --name "Oakridge Towers" --admin-email admin@oakridge.local` — Create a blank, isolated REAL property workspace.
- `python -m scripts.send_meter --url http://127.0.0.1:8000/api/operations/ingest --timestamp 2026-10-01T10:00:00Z --value 14.2` — Push device telemetry using `SPARK_DEVICE_KEY`.
- `python -m scripts.convert_register input_registers.csv output_intervals.csv` — Strictly convert cumulative meter registers to UTC hourly interval consumption.
- `python -m scripts.reset_password user@example.local` — Reset a password and revoke active sessions without deleting readings.
- `python -m scripts.upgrade_schema` — Backup and migrate an unversioned SQLite V1/V2 schema to Alembic `head`.
- `python -m scripts.export_dataset [--mumbai]` — Generate Campus, Independent 270+30-day Daily, and Mumbai 365-day synthetic datasets.

## Scientific Honesty & Limitations

- Electricity (`kWh`) and water (`L`) are never mixed. Carbon emissions apply strictly to electricity (`kWh x emission_factor`).
- Missing hourly readings are treated as unknown, never zero-filled. Goals, leaderboards, and repair verifications require complete equal UTC windows.
- Anomaly alerts identify unusually high consumption or sustained elevated water flow requiring inspection; they never claim a confirmed physical leak.
- All metrics in `trained_models/evaluation.json` are evaluated chronologically on deterministic synthetic datasets, not field telemetry.
