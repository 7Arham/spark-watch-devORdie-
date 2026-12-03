# Spark Watch Engineering Guidelines

- **Stack**: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic, Jinja2, SQLite/PostgreSQL, NumPy, scikit-learn, HTML5, custom CSS, vanilla JavaScript. Do not introduce React, TypeScript, Node backends, or Firebase.
- **Tenant & Role Scoping**: Never trust client-supplied `community_id`, `role`, or unscoped asset IDs. Always derive scope from the authenticated `ActorContext`.
- **No Fabricated Data**: Never backfill missing intervals with zeros. Reject invalid, non-finite, negative, future, or non-hour-aligned UTC timestamps.
- **No Overwrites**: Manual, CSV, simulated, and conflicting device ingestion must never overwrite existing `(meter_id, timestamp)` readings.
- **Strict Causality**: Anomaly detection must compare each reading only against strictly earlier timestamps (`t < current_ts`). Forecasting must split chronologically with untouched final test holdout.
- **Security**: Hash passwords with `scrypt` (min 12 chars), store only SHA-256 hashes of bearer session tokens and device keys, enforce strict CSP (`script-src 'self'`), escape/construct DOM safely with `textContent`, and sanitize exported CSV cells against formula injection.
