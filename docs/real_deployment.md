# Real Property Deployment Guide

## 1. Create a Blank Real Workspace

Use either the Operations UI (**Create Blank Real Workspace**) or the CLI:

```bash
python -m scripts.create_real_workspace \
  --name "Oakridge Residences" \
  --admin-email admin@oakridge.local \
  --timezone Asia/Kolkata
```

Real workspaces start with zero demo rows and enforce server-side blocking of `/api/simulator`.

## 2. Database Configuration (PostgreSQL)

Set `DATABASE_URL` in `.env` (never commit `.env`):

```env
DATABASE_URL=postgresql://spark_user:strong_password@db-host:5432/spark_watch
SPARK_TRUSTED_ORIGINS=https://meters.oakridge.example
```

Run `python -m alembic upgrade head` before starting Uvicorn behind an HTTPS reverse proxy (Nginx/Caddy/Traefik).

## 3. Connecting Real Smart Meters

1. Register buildings, floors, units, and meters in `/community`.
2. Generate a per-meter `X-Device-Key` in `/operations` (displayed once; only SHA-256 digest stored).
3. Configure your gateway or cron job to push completed UTC-aligned hourly intervals:

```bash
export SPARK_DEVICE_KEY="sw_dev_..."
python -m scripts.send_meter \
  --url https://meters.oakridge.example/api/operations/ingest \
  --timestamp 2026-10-01T10:00:00Z \
  --value 14.75
```

If your hardware reports cumulative register values rather than hourly deltas, run `python -m scripts.convert_register raw_registers.csv hourly_intervals.csv` first, then preview and atomically import via `/meters`.
