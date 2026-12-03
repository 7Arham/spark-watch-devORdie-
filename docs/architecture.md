# Spark Watch Architecture

## Same-Origin Modular Monolith

```text
Browser (HTML5 + CSS + Vanilla JS + SVG)
   │  HTTPS / HTTP (Same-Origin) + Bearer Session + WS /ws/live
   ▼
FastAPI Application (app/main.py)
   ├── Security Headers Middleware (CSP, X-Content-Type-Options, no-store on /api/*)
   ├── Routers: core, intelligence, custom_forecast, operations, complaints
   ├── Auth & RBAC Scoping (app/security): scrypt passwords, SHA-256 session tokens, tenant/role scope
   ├── Services (app/services): analytics, slab billing, goals, leaderboard, monitoring, repair verification
   ├── ML Modules (app/ml): causal median/MAD + Isolation Forest; adaptive Weekday vs Random Forest forecasting
   └── SQLAlchemy 2 ORM + Alembic Migrations (0001 -> 0002 -> 0003)
          │
          ▼
   SQLite (WAL + FK) / PostgreSQL (psycopg)
```

## Real-Time Streaming (`/ws/live`)

1. Validates `Origin` against trusted origins/host.
2. Authenticates via initial JSON `{token, cursor}` or raw token message (never URL query strings).
3. Sends latest 12 authorized readings sorted ascending on first connect (`type: "snapshot"`).
4. Streams subsequent bounded pages (up to 200 rows with `id > cursor`, ascending) while re-checking session expiry/revocation and meter scope on every cycle.
