# SPARK WATCH — Master Product Requirements & Single-Prompt Implementation Specification

**Release target:** faithful Spark Watch V3 recreation, with explicit optional hardening roadmap.  
**Product:** Community & Adaptive Intelligence / Operational Resource Intelligence Platform.  
**Tagline:** Monitor smarter. Detect earlier. Consume responsibly.  
**Audience:** Google AI Studio / Gemini coding agent.  
**Priority:** working integrated software, strong visual design, practical utility, reproducibility and competition demonstration.

## 0. EXECUTION MANDATE — read before generating anything

Act as a senior full-stack Python engineer, ML engineer, database architect, product designer and QA lead. Build the entire editable, runnable Spark Watch repository in this task. This is an implementation request, not a request for a plan, mockup, product description, static dashboard or isolated snippets. Implement every CORE requirement below with genuine backend persistence, scoped API access, validation and working frontend controls. Use reasonable reversible defaults; ask only for a genuine external blocker. No paid API, external account, hardware or internet connection is required for the local demo after dependencies have been installed.

**The technology stack is non-negotiable.** Google AI Studio's native web preview may be Node.js-oriented. Do not replace Python/FastAPI with Node, Express, Firebase, React, Next.js, TypeScript, Supabase or browser-only mock storage to make a preview work. If Python cannot execute in the available environment, still generate and export the complete Python repository and provide exact local launch instructions; explicitly disclose that the preview/tests could not run. If the environment only supports textual output, generate actual source files or an exportable artifact rather than misrepresenting a preview as the finished product. Do not introduce Gemini calls for ML or require a Gemini API key. An optional LLM integration is outside CORE.

If an existing Spark Watch archive/repository is attached, inspect its source and use it as the compatibility reference. Keep existing V2/V3 appearance, routes, data and features; do not delete or reseed existing databases. If no source is available, recreate from this self-contained specification. Build in dependency order: schema/auth → ingestion → analytics/ML → operations/complaints → frontend → verification. Do not stop after scaffolding. No dead buttons, hardcoded computed KPIs, pretend APIs, fabricated accuracy, fictitious hardware connectivity, or unexecuted test claims. Preserve secrets in local environment variables; never push, publish, spend money or deploy without permission.

**CORE** means recreate functionality present in the V3 competition candidate, including V1/V2 inheritance. **HARDENING** means the additional original PRD ambitions which were not fully delivered in V3. Do not silently mark HARDENING done. Finish and verify CORE first; implement hardening where possible without changing the stack or breaking compatibility. The complete original P0 release gates would require additional work beyond V3. Do not claim industry certification or guarantee a competition podium.

## 1. Product definition and users

Spark Watch helps residential societies, campuses, offices, hospitals and other multi-building properties measure electricity/water, predict demand, detect waste, engage occupants, coordinate repairs and measure outcomes. It closes the loop: Set up → Record → Analyse → Alert → Improve; Collect → Detect → Assign → Repair → Verify → Prevent.

Primary users:
- Administrator (`admin`): manages one community, its assets, users, meter credentials, tariffs, thresholds, goals, complaints, work orders and reports. Can create a separate real workspace with a new administrator.
- Facility manager (`facility_manager`): assigned building only; read/write authorised meter readings, run demo simulation, scan and resolve alerts, create/update maintenance orders, manage complaints in assigned building. Cannot create arbitrary users, change tariffs or thresholds or access other buildings.
- Resident (`resident`): assigned unit only; read own usage, goals, authorised reports, and submit/track/comment on own complaints. Cannot mutate metering, tariffs, alerts, work orders or complaint status. Other residents' complaints must remain private even in the same unit.

Official DEV OR DIE Spark Watch scope, as recorded in the earlier project PRD: role-based login; community hierarchy; manual/CSV/simulated readings; daily/weekly/monthly charts; admin thresholds; targets and reports. Advanced groups: smart anomalies, slab billing/what-if, eco challenges, carbon/sustainability rating, live simulated stream/next-month prediction. The project additionally includes real meter ingestion, isolated real properties, repair verification, data quality, staff provisioning, complaint tracking, custom CSV forecasting, migration and recovery tools.

## 2. Required stack and architecture

Python 3.12 (compatible supported dependencies), FastAPI, Uvicorn, SQLAlchemy 2 ORM, Alembic, Pydantic, Jinja2, SQLite for local use, PostgreSQL via psycopg for production configuration, python-dotenv, NumPy, scikit-learn, Python CSV/date/statistics utilities (Pandas optional), WebSockets. HTML5 templates, custom CSS, vanilla JS and locally authored SVG charts/icons. No mandatory CDN or frontend build pipeline. Pytest/HTTPX for API tests; Playwright for browser acceptance when available. Dockerfile and local Windows/Linux launch instructions.

Use one same-origin modular monolith: browser → FastAPI routes → validation/auth/scope → services and ML → SQLAlchemy database. Device gateway → scoped ingestion endpoint → persisted readings → threshold/statistical alert → live dashboard. API JSON, downloadable CSV, WebSocket live stream. Serve static assets and Jinja pages from the same FastAPI server. Separate UI from data and ML logic. Native SVG charts use responsive viewBox and accessible text/table equivalents. Keep local operation independent of cloud providers.

Required project structure (submodules may be added without changing interfaces):

```text
spark-watch/
  app/
    __init__.py
    main.py
    config.py
    database.py
    data_generator.py
    models/__init__.py
    schemas/__init__.py
    routers/{__init__,core,intelligence,operations,complaints,custom_forecast}.py
    services/{__init__,analytics,monitoring}.py
    security/__init__.py
    ml/{__init__,anomaly_detection,forecasting,feature_engineering,training}.py
    templates/{base,login,dashboard,analytics,live_monitor,community,meters,alerts,billing,sustainability,reports,operations,complaints}.html
    static/css/main.css
    static/js/app.js
    static/icons/spark.svg
    static/images/
  migrations/env.py
  migrations/script.py.mako
  migrations/versions/{0001_initial_schema,0002_operations,0003_complaints}.py
  scripts/{setup,seed_demo,export_dataset,create_real_workspace,send_meter,convert_register,reset_password,upgrade_schema}.py
  datasets/{README.md,synthetic_readings.csv,custom_daily_example.csv}
  trained_models/{README.md,evaluation.json}
  tests/{conftest,test_api,test_intelligence,test_operations,test_v3}.py
  docs/{ARCHITECTURE,OPERATIONS,DEMO,V3_UPGRADE,IMPLEMENTATION_STATUS,TEST_REPORT}.md
  requirements.txt
  requirements-dev.txt
  alembic.ini
  .env.example
  .gitignore
  .dockerignore
  Dockerfile
  START_SPARK_WATCH.bat
  setup.ps1
  run.ps1
  README.md
  AGENTS.md
  PRD.md
```

## 3. UX and visual specification

Preserve the V2/V3 premium dark-first emerald design: near-black green background (#090E0D), deep green surface (#121B17), subtle borders, mint primary (#53E3A4), electricity amber (#F4C66B), water cyan (#52C9F6), danger coral (#FF8585). Provide a coherent light theme and persist the selection. Use clear sans-serif typography, compact data-rich cards, restrained animation, clean line/bar charts, rounded panels, consistent spacing and visible focus. Avoid generic AI gradients, noisy decorations or excessive whitespace. Use local SVG assets, not external image dependencies.

Desktop left sidebar with Spark Watch logo, navigation, online status and API link; top header with breadcrumb, workspace DEMO/REAL label, current user/role, theme toggle and sign out. Mobile collapsible navigation, scrollable tables and readable charts. Maintain accessible contrast, semantic labels, keyboard interactions, responsive layout at 360px and 1440px. Display errors/success inline, loading skeletons, useful empty states, retry and confirmations. Render untrusted strings safely using DOM text nodes or escaping. Never place real-looking fake data in a blank real workspace.

All pages must be fully connected to the API:

| Route | Page | Required interactions |
|---|---|---|
| `/login` | Login | Role demo email shortcuts, editable custom email, password, generic error, sign in |
| `/dashboard` | Overview | Scope/period filters, electricity/water KPIs, estimated costs, carbon, trends, alerts, goal progress, complaint counts and navigation |
| `/analytics` | Analytics | Scope, period, hourly/daily/weekly/monthly grouping, resource charts, building comparison, run society forecast, custom CSV forecast, metrics and uncertainty |
| `/live_monitor` | Live monitor | Connection status, recent streaming readings, source labels, meter and scenario selection, generate demo event |
| `/community` | Community | Expandable building/floor/unit/meter inventory, admin forms for each hierarchy level |
| `/meters` | Meters & readings | Meter selection, reading entry, recent records, CSV template/preview/confirm |
| `/alerts` | Alert centre | Open/resolved alerts, severity, expected vs actual, scan, threshold forms, resolve and maintenance linkage |
| `/billing` | Bill simulator | Scope/period, editable admin tariff settings, what-if reduction slider, costs and savings, emissions avoided |
| `/sustainability` | Sustainability | Goal setup, progress, coverage, descriptive sustainability rating, improvement leaderboard |
| `/reports` | Reports | Authorised period summaries and CSV download |
| `/operations` | Operations centre | Real workspace creation, staff provisioning, device keys, meter reliability, work orders, repair verification, audit trail |
| `/complaints` | Community complaints | Submit, status counters/filter, search, list/detail, staff assignment, progress notes, timeline, resolve/reopen |

Persist applicable period/scope filters across Overview and Analytics, refresh when user changes selection, and avoid mixing resource units. Other pages must apply their own stated filters correctly. Every data card derives from API data; charts never show fabricated production readings. Show units, reporting period, data source and freshness. Keep all functionality discoverable, including custom forecast and complaints (not hidden behind unrelated menus).

## 4. Database contract and isolation (CORE)

Use relational constraints, transactions, indexes and foreign keys (enable SQLite foreign keys). Preserve compatible integer primary keys and UTC epoch timestamps in existing schemas. Tables:

| Table | Key columns/relationships |
|---|---|
| communities | id, unique name, timezone (Asia/Kolkata default) |
| buildings | id, community_id, name, kind; unique community/name |
| floors | id, building_id, number; unique building/number |
| units | id, floor_id, name, occupants >=0; unique floor/name |
| meters | id, unit_id, unique code, resource electricity/water |
| readings | id, meter_id, timestamp, value, source, nullable scenario; unique meter/timestamp, time index |
| users | id, unique email, password_hash, role, community_id, nullable building_id/unit_id |
| sessions | token_hash, user_id, expires |
| thresholds | meter_id, positive limit |
| alerts | id, meter_id, timestamp, kind, severity, message, value, expected, status; unique meter/time/kind |
| goals | id, community_id, resource, reduction target %, start, days |
| tariffs | community_id, electricity_first/second/third, water_per_kl, emission_factor |
| workspace_modes | community_id, mode demo/real |
| device_keys | id, meter_id, unique digest, label, revoked, created, last_seen |
| work_orders | id, meter_id, optional unique alert_id, title, priority, assignee label, status, due, created, updated, resolution |
| operations_audit | id, community_id, actor, action, detail, created |
| complaints | id, community_id, unit_id, reporter_id, title, description, category, priority, status, optional assignee_id, created, updated |
| complaint_events | id, complaint_id, actor_id, status, note, created |

Community → building → floor → unit → meter → readings. Never trust a client-supplied community ID or role. Resolve authorised scope server-side on every endpoint including nested asset references, exports, complaints, model forecasts and live stream. Enforce tenant and building/unit restrictions on all create/update/read operations. Return 404 or 403 for unauthorised objects without leaking details. Separate simulation workspaces from actual measurements. Use parameterised ORM queries.

## 5. Setup, identity and onboarding (CORE)

Provide three seeded local demo accounts: admin@sparkwatch.local, manager@sparkwatch.local and resident@sparkwatch.local. Setup asks operator for a password (minimum 12 characters), hidden input with retry and clear instructions. Suggested local-only example `SparkWatch@2026` is NOT a hardcoded default. Existing accounts keep passwords. Hash using a suitable salted KDF; opaque random bearer sessions stored hashed in DB, eight-hour expiration, revocation on logout/reset. SessionStorage is the V3 local-demo compatibility mechanism; do not represent it as public-production-safe. If implementing cookie+CSRF upgrade, retain explicit bearer API compatibility and verify all UI workflows. Never put tokens in URLs/logs. Login returns generic invalid-credentials error.

Admin can create isolated real workspace with name and a separate administrator email/password; no demo rows copied. Sign out and sign in as the new admin. Support blank workspace CLI `scripts.create_real_workspace`. Admin provisions facility manager with authorised building and resident with authorised unit. Show onboarding help when no meters exist. Deny simulation on real workspace server-side, irrespective of UI. Manual/CSV data are user supplied, not certified sensor measurements. No open public signup by default.

Provide `python -m scripts.reset_password <email>` with hidden password confirmation, session revocation, no reading deletion. Add safe startup validation, security headers, request ID, no-store API responses, CSP, clickjacking protection. For public deployment require further security hardening (section 16).

## 6. Reading semantics, ingestion and data quality (CORE)

Electricity in kWh, water in litres; each reading is interval consumption, not instantaneous kW or a cumulative register. UTC-aligned hourly timestamps with explicit timezone on input. Persist start of interval as integer UTC epoch. Reporting/forecast aggregation uses complete UTC days for V3 compatibility; anomaly context is India-local (UTC+05:30). Clearly disclose this; multi-timezone/DST and subhourly support are hardening. Validate finite nonnegative values, alignment, past/nonfuture timestamp, existing meter and access rights. Unique `(meter_id,timestamp)`; never overwrite readings silently. Preserve `manual`, `csv`, `simulated`, `device` provenance; missing readings are unknown, not zero. Show units and source. Real ingestion should use completed intervals.

Manual reading: manager/admin choose meter, timestamp, consumption, submit; automatically apply threshold logic. CSV import uses exact `meter_id,timestamp,value` header, at most 5,000 rows and 1,000,000 characters. Preview/dry-run checks row-level errors, duplicates in file, existing intervals and scoped meters without persisting. Show counts and preview rows, require confirmation; commit revalidates entire file transactionally and rejects invalid batch with no partial writes. Download template. Residents cannot import. Separate custom forecasting CSV format in section 9.

Cumulative converter CLI: input `meter_id,timestamp,register_value`; calculate successive differences per meter into normal interval CSV, reject duplicate timestamps, missing/non-hourly intervals and register resets (no fabricated usage). Convert water registers to litres before use.

Device API: create unique random meter-specific key, display once, store only digest, list metadata without secret, revoke key. Header `X-Device-Key` authenticates POST `/api/operations/ingest` with JSON `{"timestamp":"2026-10-01T10:00:00Z","value":12.5}`. Exact repeat of accepted device interval returns idempotent acknowledgement; conflicting value or source returns 409; revoked/invalid credentials return 401; validate complete UTC interval, value and key scope. Apply threshold and causal statistical detector on new reading if sufficient history. Update device last seen. Include `scripts.send_meter` with key from `SPARK_DEVICE_KEY`, endpoint URL, timestamp and value; document HTTPS for remote use. No physical device adapters are implied.

Meter health: registered/reporting/stale/no data, latest timestamp, coverage of recent 24 hours, missing intervals, source and last device activity. Stale if most recent interval >2 hours behind per V3 definition. No-data state must remain distinct from measured zero. Scope all reliability statistics. Forecast includes all registered meters in the selected resource/scope, not just those which happen to report.

## 7. Simulator, seeded data and real-time monitor (CORE)

Create deterministic 60-day simulated campus: Hostel A, Hostel B, Academic Block, Research Labs; two floors/wings per building, two resource meters per wing, 16 meters total. Daily activity patterns, weekend changes, occupancy, seasonality, realistic random variation. Inject labelled electricity spikes and persistent water flow; reserve empty recent intervals for demonstrable incidents. V3 reference dataset contains 23,038 hourly readings and 17 initial anomaly labels; generation counts may vary if intentionally using a different reserved-slot scheme, but document and verify actual counts. Seed is repeatable and only runs for a fresh database; no fake data in real workspaces.

Simulator supports normal consumption, electricity/water spike and possible leak (water only, three consecutive empty hourly slots); choose scoped meter and generate realistic value. Never overwrite or insert future intervals; if no suitable slots, return clear 409. Persist simulated source and scenario; scan affected meter and update alerts. Allow demo reset only with explicit confirmation and backup; real data must not be touched.

WebSocket `/ws/live`: authenticated initial message (legacy raw bearer or JSON `{token,cursor}`), validate Origin against trusted host, recheck session expiry/revocation and meter scope throughout. Initial snapshot latest 12 readings sorted ascending; subsequent bounded pages up to 200 IDs greater than cursor sorted ascending; advance after delivery; client deduplicates and reconnects using last seen ID. Never use newest-only polling that silently skips bursts. Show connection/reconnect state and live feed without reload. Do not claim historical replay beyond cursor semantics; document initial snapshot limit. Verify with burst/reconnect test where possible.

## 8. Analytics, anomaly engine and alerts (CORE)

Overview and analytics query actual scoped readings, separate electricity/water, display totals, time series, building comparisons and sources. Period selections (e.g. 1/7/30/90 days) and scope (community/building/unit/meter). Daily/weekly/monthly and hourly aggregation, UTC labels. Charts with tooltips/accessible equivalent. Include freshness, coverage and partial-data caveats; do not compare incompatible units. Export actual data. Summary API supports bounded time range; avoid unbounded queries.

Anomaly algorithm reference: compare each reading only with earlier history for same meter. Use IST local hour and weekday/weekend grouping; median baseline and MAD spread `max(1.4826*MAD, 0.10*median, 0.01)`; fallback to same hour if fewer than 3 comparable points; no prediction when insufficient context. Isolation Forest trained on causal historical residual features (robust deviation and log ratio), not raw anomaly labels, with deterministic random state. Reference parameters 48 trees, contamination 0.025, minimum 80 residual features. Detect unusually high usage (robust z >=4 or z>=3 plus IF outlier, with relative uplift >=45%); classify nighttime electricity, spike, unusual water, possible leak when sustained prior elevation. Persistent flow must be assessed across consecutive valid hourly readings; missing data cannot be proof of leakage. Alert includes observed, expected, severity, kind, timestamp, explanation and inspection recommendation. Critical for very large deviations or persistent flow. Do not claim a confirmed physical leak. Existing V3 detects high-side anomalies; low consumption, subtle drift, stuck sensor and outages require expanded detector work, although reliability UI reports missing/stale data.

Thresholds: per meter positive admin-configured hourly limit; automatically evaluate new readings from manual/import/device ingestion and simulator. Deduplicate alerts by meter/time/kind. On-demand smart scan for manager/admin (default recent seven days), bounded history and causal features; simulator triggers scan; device ingestion uses lightweight online statistical detection. Residents view only authorised alerts. Staff resolve open alerts without deleting evidence. Do not allow direct resolve while a linked maintenance order remains active. Show actual vs expected and source, severity/status filters where useful.

## 9. Adaptive society-specific ML and custom dataset forecasting (CORE)

This is a principal differentiator. Never train a single fixed campus model and reuse predictions for all societies. Two independent modes:

A. **Society forecast:** logged-in community's authorised meter history, up to 365 days; select building/unit/meter or all visible meters. Group by resource and actual UTC date; only complete past days across all expected meters (24 hourly observations per meter). Include registered but nonreporting meters when computing coverage. Missing days excluded, not zero-filled; report incomplete/missing days and stale history. Return separate electricity and water results.

B. **Custom dataset forecast:** accept CSV as independent analysis, do not save raw uploaded data or merge into DB. Resource selector (electricity/water), optional exact building name filter for hourly data. Daily format:

```csv
date,value
2026-10-01,1250.5
2026-10-02,1380.2
```

Hourly format:

```csv
timestamp_utc,meter_code,resource,value,building,unit
2026-10-01T00:00:00Z,WATER-01,water,250,Block A,L
2026-10-01T01:00:00Z,WATER-01,water,180,Block A,L
```

Accept meter_code or meter or meter_id; support V3 exported report CSV and full Mumbai hourly data. Validate optional measurement_unit (or unit when actually a measurement-unit column), allow kWh/L only as appropriate; report exports may use `unit` for the location name. Resource filtering, case-insensitive exact building filter, reject missing IDs, duplicate dates or meter/hour, nonfinite/negative values, invalid/future timestamps, timezone-less/nonaligned hourly values. Daily data must represent complete historical daily totals of one resource, not cumulative data; reject today/future dates. Hourly complete day requires all distinct selected meters reporting 24 hours; exclude incomplete days. All selected meters are assumed active throughout upload; disclose limitation. Limits: 22 MB content, 3,660 daily rows or 150,000 hourly rows. Minimum 14 complete days; recommend 60–90+. Explain cold start with no fabricated forecast. Ignore anomaly labels, scenario, event_id, counterfactual values and weather in CORE model. Uploaded data cannot affect other societies or persisted readings.

### Forecast model and evaluation

Use actual sorted calendar dates, not compressed row positions. Candidate 1: historical weekday average over last 56 observations, fallback to last 28 mean. Candidate 2: RandomForestRegressor (reference 64 trees, depth 6, min leaf 2, seed 42, one worker). Features: weekday, sine/cosine weekday, elapsed days from first date, annual sine/cosine. No future observations or target labels as inputs. Chronological train/validation/test; reference holdout length max(7, floor(0.15*N)) each, use validation MAE to choose winner if at least 14 initial training observations; otherwise baseline. Evaluate selected candidate on untouched final holdout after refit on preceding data; refit on all data for final forecast. Predict 30 consecutive dates starting immediately after latest complete historical date, not blindly from today. Clamp consumption nonnegative. Clearly label historical/stale origin. Return MAE, RMSE, WAPE (null when actual sum is zero), candidate validation scores, training start/end/count, test count, missing/incomplete days, model, dated predictions and total. When >=20 holdout residuals, calculate descriptive 90th-percentile absolute residual band, lower clipped to zero; otherwise uncertainty unavailable. Do not call this a guaranteed confidence interval.

Response fields compatible with V3: `available`, `reason`, `model`, `test_mae`, `test_rmse`, `test_wape`, `validation_mae`, `training_days`, `missing_days`, `training_start`, `training_end`, `forecast_dates`, `next_days`, `lower`, `upper`, `total`, `test_days`, `interval_note`, `incomplete_days`, `stale_days` where applicable. Custom result adds resource, unit, source=`custom_upload_not_saved`, building, format, meter_count, origin_note. UI shows chart with dated predictions and band, daily/30-day totals, selected model and metrics, comparison with baseline and coverage explanation. No invented model accuracy. Baseline winning is acceptable. Forecasts may be synchronous in CORE with bounded workloads; persistent cache/background jobs are hardening.

## 10. Billing, sustainability and reports (CORE)

Tariff admin settings: first 100 kWh at first rate, next 200 at second, above 300 at third; default illustrative INR 5/7/9 per kWh. Water default INR 30 per kilolitre. Compute marginal slabs on selected aggregate scope, not total times last slab. Explicitly exclude fixed charges/taxes from V3 estimate; not utility invoice. What-if slider 0–100% reduces electricity and water, recalculates full slabs, returns current/projected cost, savings, estimated electricity emissions and avoided kgCO2e. Carbon = electricity kWh × configured factor (illustrative 0.7 kgCO2e/kWh default); never apply electricity factor to water. Show assumptions, resource units and estimate label.

Admin saving goal: resource, target reduction percent (>0, <=100), duration days, start UTC day. Compare equal elapsed baseline/current windows; require complete observations across authorised meters and positive baseline; otherwise progress unavailable with coverage explanation. Sustainability score descriptive, formula documented, no rewards for missing telemetry. Improvement leaderboard compares two complete previous seven-day periods per building/wing and resource, ranks percent improvement not absolute usage; do not rank incomplete periods. CORE has continuous eco ranking, not dedicated challenge registration. Add challenge lifecycle only as hardening.

Reports page provides scoped daily/weekly/monthly consumption summaries, totals and CSV export for selected period. Export columns `timestamp_utc,building,unit,meter,resource,value,source`. Protect formula injection in text columns, no cross-tenant records or secrets. Browser print-friendly summary desirable; dedicated scheduled PDF reporting is optional.

## 11. Operational maintenance, audit and repair verification (CORE)

Operations centre displays workspace type, meter health, staff creation, keys, work orders and audit events. Staff create scoped maintenance order optionally linked to an alert (one order per linked alert), title, priority, assignee technician/team label, due date. States `open → in_progress → closed`, require repair/resolution documentation on closure. Mark overdue active work. Linked alert resolves on valid closure, never silently remove evidence. Preserve V2 legacy free-text assignment: not an actual notification or account grant. Registered staff assignment exists in complaints (section 12). Avoid conflating the two. Staff cannot modify orders outside authorised scope.

Verify outcome after closure: compare two complete 24-hour hourly consumption windows (before order opened, after closed), same meter/resource, require all expected intervals. Show actual before/after, absolute and percent observed reduction (positive baseline required), pending-data state when incomplete. Explain occupancy, weather and schedules may confound attribution; observed reduction is not proven causal savings. Audit workspace/staff creation, device registration/revocation, work-order creation/update and complaint mutations with actor, target, action and UTC time; do not store raw secrets. Full audit coverage is hardening.

## 12. Community complaints / resident service desk (CORE)

Dedicated interactive route, accessible to every role. Human-reported issues separate from sensor alerts and legacy maintenance work orders. Resident reports water leakage, electrical problem, faulty meter, maintenance or other concern; manager/admin may also submit for authorised units. Form: unit/location (restricted selector), subject 3–160 chars, description 10–3000 chars, category (`electricity`,`water`,`meter`,`maintenance`,`other`), priority (`low`,`normal`,`high`,`urgent`, default normal). Persist reporter from authenticated user, community/unit, status `open`, created/updated timestamps and a first event. Stable complaint ID. No fake data.

Queue: scoped status count cards open/in progress/resolved, status dropdown, searchable visible list, pagination (100 default, max 200), priority/location/reporter/assignee, timestamps and detail panel with activity timeline. Resident sees only own complaints; managers only assigned building, admin all tenant. Allow authorised participants to add comments (1–2000 chars) and see chronological actor/status/note/time. Staff only may PATCH status and assign actual registered admin/manager account scoped to complaint property; reject resident/cross-tenant/incorrect-building assignee. Status values `open`, `in_progress`, `resolved`; support reopen from resolved and progress updates, mandatory note 3–2000 chars, preserve history and audit. UI shows human-friendly “Work in progress”, “Resolved”, “Open”. No silent overwrites or deletion of historical events. Status/comment updates reflect in dashboard counts. Resident cannot patch status even using direct API; cross-tenant and other-resident IDs return no data. No external notifications in CORE; in-app timeline is real persisted functionality.

## 13. API compatibility surface

Use `/api` prefix and maintain existing contracts. Pydantic schemas, safe validation errors (422), proper 401/403/404/409, 201 create, 204 logout, bounded query limits. Expose Swagger locally at `/docs`. Document examples and generated OpenAPI. Do not change established URLs when extending.

| Method | Path | Purpose |
|---|---|---|
| GET | /api/health | database health |
| POST | /api/auth/login, /api/auth/logout | sessions |
| GET | /api/auth/me | actor and role |
| GET | /api/community | scoped hierarchy |
| POST | /api/buildings, /api/floors, /api/units, /api/meters | admin asset creation |
| GET | /api/meters, /api/readings | inventory and readings |
| POST | /api/readings, /api/readings/preview, /api/readings/import | manual and CSV |
| GET | /api/analytics/summary, /api/usage | scoped analytics |
| GET/POST | /api/thresholds | view/set limits |
| GET | /api/alerts | alert list |
| POST | /api/alerts/scan, /api/alerts/{alert_id}/resolve | detect/resolve |
| POST | /api/simulator | demo-only scenario |
| GET | /api/forecast | stored society forecast |
| POST | /api/forecast/custom | JSON {csv_text,resource,building} CSV forecast |
| GET | /api/billing | scope/period/reduction estimate |
| POST | /api/tariffs | admin settings |
| GET/POST | /api/goals | view/create targets |
| GET | /api/leaderboard, /api/reports.csv | rankings/export |
| POST | /api/operations/workspaces, /api/operations/staff | onboarding |
| GET | /api/operations/status | meter health/workspace mode |
| GET/POST | /api/operations/devices | list/create keys |
| POST | /api/operations/devices/{kid}/revoke, /api/operations/ingest | revoke/ingest |
| GET/POST | /api/operations/orders | work order list/create |
| POST | /api/operations/orders/{oid} | state/update |
| GET | /api/operations/orders/{oid}/verification, /api/operations/audit | outcome/audit |
| GET/POST | /api/complaints | scoped list/counts/create |
| GET/PATCH | /api/complaints/{cid} | detail/update |
| POST | /api/complaints/{cid}/comments | append note |
| WS | /ws/live | scoped live readings |

Use `days`, `group`, `meter_id`, `building_id`, `unit_id`, `limit`, `offset`, `before` where relevant. Check existing source for exact request/response schema if attached. Include scope metadata and stable errors in any new routes.

## 14. Dataset package, evaluation and demo

Include a reproducible data generator and dataset card. Besides campus seed, provide a separate fictional Mumbai stress-test generator/loader (optional separate ZIP) with 365 days hourly, six property types (Andheri residential, BKC office, Powai hostel, Dadar retail, Parel healthcare, Chembur mixed residence), 12 meters, roughly 105k rows, seasonal heat/monsoon and occupancy effects, weekday/weekend demand, subtle/large leaks, HVAC waste, tank overflow, spikes, power/water interruption, sensor outages and stuck readings. Clearly synthetic climate-informed assumptions, not real site measurements. Original package had 105,108 readings, 132 labelled abnormal readings and 12 missing intervals; don't hardcode these as actual if regenerated differently. Include `meters.csv`, `events.csv`, `missing_intervals.csv`, `weather_hourly.csv`, `mumbai_hourly_readings.csv`, generator, safe loader, summary and README. Loader maps meter IDs and creates isolated DEMO workspace, leaves existing data alone. CSV fields: meter_code, timestamp_utc, timestamp_ist, building, building_type, occupants, resource, unit, value, counterfactual_normal_value, is_anomaly, scenario, event_id, temperature_c, humidity_pct, daily_rainfall_mm, source. Ground truth only for evaluation. No mandatory weather API; CORE ignores weather as model input.

Include independent daily forecast test dataset: 270 historical days plus separate 30-day holdout, deterministic but distinct society pattern with seasonality, trends, noise and spikes. Do not train on holdout. CLI evaluation `python -m app.ml.training`: chronological anomaly precision/recall/F1/confusion matrix and forecast MAE/RMSE/WAPE as applicable, compare against baseline, record seed, window, sample count, version and limitations in evaluation JSON. Never treat synthetic accuracy as field accuracy. Historical V3 reported Mumbai WAPE 6.73% electricity, 5.12% water; these are reference results, not required target values or proof of new implementation accuracy. Recalculate honestly on actual generated data.

Four-to-five-minute demo: login admin → dashboard → generate demo water leak on B1-F1-W → live feed → anomaly explanation → create work order → update/close with repair note → verify outcome or show pending-data → upload custom dataset and show forecast/metrics → login resident → submit complaint → admin assigns manager and marks in progress/resolved → resident views timeline → show blank real workspace and device API. Show missing telemetry as unknown, not zero. Include fallback offline instructions. Never fake a completed post-repair window.

## 15. Installation, migrations and deliverables (CORE)

Provide `.env.example` with DATABASE_URL and blank optional secrets, SQLite default `spark_watch.db`; PostgreSQL URL normalization to psycopg. Alembic migration chain 0001 baseline, 0002 operations, 0003 complaints. Fresh setup applies migrations; startup validates schema, not automatic destructive recreation. Upgrade recognised unversioned V2 SQLite only after schema comparison, create timestamped backup, stamp matching revision then upgrade; refuse unrecognised schema. Preserve all users/passwords, workspaces, readings and records. Document rollback: stop server, restore original V2 directory/database backup; no destructive downgrade by default. Existing PostgreSQL must use authorised DBA migration/backup. Handle WAL safely by stopping writers/checkpointing or SQLite backup API.

Windows launcher detects Python, creates `.venv`, verifies pip and attempts `ensurepip --upgrade` if missing, installs compatible dependencies, checks exit codes, runs setup and starts Uvicorn. Avoid silently reusing broken environments or proceeding after setup failure. Manual commands:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m ensurepip --upgrade
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m scripts.setup
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Linux/macOS equivalent: `python3.12 -m venv .venv`, `.venv/bin/python -m pip install -r requirements-dev.txt`, `.venv/bin/python -m scripts.setup`, `.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`. Local website http://127.0.0.1:8000, Swagger /docs, health /api/health. Include Dockerfile, persistent volume/DB config, HTTPS advice and no default public credentials. Do not deploy automatically.

Deliver full repository/exportable ZIP, README, PRD, AGENTS, requirements, sample env, migrations, dataset files/generator, model evaluation, architecture/ER/API docs, operations and upgrade guide, security/limitations, demo script, test report, implementation traceability and changelog. If unable to create ZIP in platform, ensure all files are available in project export. No missing code behind ellipses or TODO for CORE.

## 16. HARDENING / roadmap from original PRD (not completed V3 features)

Implement after CORE, prioritise security and data integrity; do not imply these were already implemented. Preserve stack and compatibility.

- P0-01: guided onboarding wizard; account disable and session revocation; secure HttpOnly/SameSite cookies with CSRF, throttling, trusted origins, strong config; tests for XSS, CSRF and role/tenant isolation.
- P0-02: update/archive assets, external serial/capacity/install metadata, configurable 15/30/60-minute cadence, parent-child reconciliation, IANA timezone/DST and local-day completeness; no double counting.
- P0-03: import column mapping/timezone/units, downloadable errors, bounded batch device ingestion, concurrent idempotency, rate limits, offline gateway spool with retries, deterministic controlled demo clock, missing/recovery scenarios.
- P0-04: consistent filters across all KPIs and exports, floor drilldown, heatmaps, coverage-aware comparisons, socket heartbeat/replay/resync tests under burst.
- P0-05: unified human/sensor incident model, acknowledge/assign/repair/verify/reopen states, technician role, accountable work-order user assignment, due-date escalation, evidence, cooldown/hysteresis and grouped events; matched repair periods accounting for confounders.
- P0-06: Decimal/minor-unit monetary calculation, fixed/time-of-use/demand charges only with appropriate readings, effective-dated tariffs and emission factors, true challenge lifecycle/participants, occupancy-aware rankings, print/PDF reports.
- P0-07: cached/versioned ML jobs, rolling-origin validation, multiple seeds/sites, event-level precision/recall/F1 and false alarms/meter-day/detection latency, low/zero/stuck sensors, gradual drift, optional weather/schedule features, calibrated uncertainty when evidence supports it; no untrusted pickle loads.
- P1: action centre ranked by urgency/impact and measured savings ledger; durable jobs/outbox/in-app notifications; optional SMTP/Telegram; budgets/forecast risk/payback; optional weather provider and schedules; deterministic database-grounded copilot with optional LLM via scoped typed read-only tools (no arbitrary SQL or fabricated numbers); asset hierarchy explorer; aligned water/energy balance; scheduled operational exports.
- P2: MQTT TLS adapters, vendor Modbus/LoRaWAN only with hardware spec/calibration, signed webhook allowlists, SSO/MFA, multi-site portfolios, scalable workers, backups/restore, multilingual UI, preventative maintenance. No remote actuation of valves/switches without separate safety engineering.

For external integrations require explicit configuration and keep demo functional without them. Real deployment needs site consent, hardware specifications, metering calibration/cadence, actual tariffs/factors, occupancy, retention policy, notification recipients, PostgreSQL concurrency/load testing, HTTPS, tested recovery, operator acceptance and field ML evaluation. Never claim compliance, uptime or real utility accuracy without proof.

## 17. Acceptance test matrix and completion gate

Execute tests, fix failures, report command/exit status and environment. Existing V3 historical report had 27 passing automated tests; this is not evidence of the recreated project's test outcomes. Minimum coverage:

| Area | Acceptance |
|---|---|
| Identity | valid/invalid login, role permissions, expired/revoked token, reset preserves data |
| Tenancy | cross-workspace nested IDs, reports, staff, devices, complaint detail/update and sockets rejected |
| Data | negative/NaN/infinite/future/misaligned/duplicate rejected; CSV preview no writes; invalid batch atomic |
| Device | correct key accepts data, exact retry no duplicate, conflict 409, revoked key denied, threshold alert generated |
| Simulation | demo event stored/source labelled, real workspace rejects, no overwrite |
| ML | causal anomaly test, insufficient history, custom daily/hourly, incomplete/missing dates, bad unit/timestamp/duplicate rejection, different scale adapts, chronological model choice, nonnegative dated 30-day result |
| Live | scoped initial snapshot, 50+ subsequent events, reconnect and dedup; no missed events in tested sequence |
| Billing/goals | slab boundaries, what-if recalculation, carbon units, missing-data goals/ranking |
| Orders | create/link/start/close, resolution required, active order prevents alert resolve, pending/complete verification |
| Complaints | resident submit/comment/list own, staff assign/update/resolve/reopen, event history, reject cross-tenant/other resident access and invalid assignee |
| Migration | fresh SQLite, recognised V2 upgrade retains records, backup, unrecognised schema refused |
| UI | actual login, navigation, CSV preview, custom forecast, simulator, complaints across roles, billing slider, report download, mobile layout and keyboard operation |

Test with isolated temporary DB, never production. Run `python -m pytest -q`, `python -m app.ml.training`, `python -m alembic check` and syntax checks, browser test when possible. Record blocked tests honestly. Target p95 ordinary reads <500 ms, ingestion <1 s at 10 req/s on documented 100-meter/90-day fixture as HARDENING performance target, not a guarantee. Separate PostgreSQL/Docker/Windows/physical hardware verification status. Browser page rendering alone is not an interaction test.

Final output must include complete generated project, exact launch command, login setup procedure, actual tests and failures, remaining gaps, export instructions and concise demo steps. CORE is complete only when frontend, API, persistence, authorisation and validation work together. If the platform cannot execute Python, say so and still deliver the actual Python files. Do not substitute another stack to satisfy preview. Start implementation now.

---

### Specification provenance (for reviewers)

Consolidated from SparkWatch-v3.0-community-intelligence.zip (81-file V3 reference archive: README, models, routers, ML, templates, operations/upgrade/test/implementation-status docs), the earlier SPARK_WATCH_PRD(1).md, and the conversation's Mumbai and independent forecast-test datasets. Roadmap items above are explicitly differentiated from V3 functionality. Google AI Studio platform documentation: https://ai.google.dev/gemini-api/docs/aistudio-build-mode (native Node.js server preview; ZIP export supported). This is a reconstruction specification, not a claim that a newly generated project has been tested or that all prior PRD release gates have been met.
