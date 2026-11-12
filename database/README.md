# Database

| File | Purpose |
|---|---|
| `schema.sql` | Complete PostgreSQL schema (19 tables), dumped from a database created by the Alembic migration |
| `er_diagram.mmd` | Mermaid ER diagram, generated from the models (`python database/generate_docs.py`); rendered copies in `docs/diagrams/` |
| `seed_crops.sql` | Crop catalogue with FAO-56 parameters (the backend seeds the same rows at start-up) |
| `rls_policies.sql` | Optional row-level-security policies for a Supabase-hosted database (syntax-checked only) |

The migration in `backend/alembic/` is the source of truth:

```bash
cd backend && python -m alembic upgrade head
```

or, without Alembic: `psql "$DATABASE_URL" -f database/schema.sql -f database/seed_crops.sql`.

Design notes: `docs/DATABASE.md`.
