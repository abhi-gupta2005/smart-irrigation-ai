# Backend (FastAPI)

REST API, MQTT ingestion, decision engine, background workers and the built-in device
simulator. Python 3.11+ (developed and tested on 3.13).

```
app/
  api/v1/        route handlers           schemas/      request / response models
  services/      business logic           repositories/ owner-scoped database access
  models/        SQLAlchemy tables        security/     passwords, tokens, device auth, rate limit
  mqtt/          topics, payloads, bus    simulator/    mock-mode controller
  workers/       background scheduler     config/       settings, logging
alembic/         database migrations      scripts/      OpenAPI export, training-data export
tests/           100 tests (pytest)
```

## Run

```bash
python -m pip install -r requirements.txt     # includes ../ai_engine/requirements.txt
cp .env.example .env                           # then edit: DATABASE_URL, JWT_SECRET
python -m uvicorn app.main:app --port 8000 --reload
```

Interactive API documentation: http://localhost:8000/docs

## Configuration

Every setting is an environment variable documented in `.env.example`. The important ones:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL URL, or `sqlite:///./smart_irrigation_dev.db` for the quick start |
| `JWT_SECRET` | Signing key for access tokens (required in production) |
| `AUTH_PROVIDER` / `STORAGE_PROVIDER` | `local` (default) or `supabase` |
| `SIMULATOR_ENABLED` | Mock mode: allow simulated controllers (always labelled) |
| `MQTT_ENABLED`, `MQTT_*` | Connection to the broker for real controllers |
| `SMTP_*` | Optional outgoing e-mail |

## Tests

```bash
python -m pytest -q                                                   # SQLite (temporary file)
TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/smartirrigation_test python -m pytest -q
```

The PostgreSQL run drops and recreates all tables in the given database — use a dedicated
test database.

## Maintenance scripts

```bash
python scripts/export_openapi.py          # regenerate docs/openapi.json and docs/API.md
python scripts/export_training_data.py    # export logged field data for model retraining
python -m alembic upgrade head            # apply migrations
```

More: `docs/ARCHITECTURE.md`, `docs/API.md`, `docs/DECISION_ENGINE.md`, `docs/DATABASE.md`.
