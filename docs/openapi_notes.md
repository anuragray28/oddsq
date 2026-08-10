# PMN OpenAPI Notes

PMN uses a lightweight API contract. If you need an OpenAPI spec, generate it from the FastAPI app:

```bash
python -c "from pmn.api.main import app; import json; print(json.dumps(app.openapi()))" > openapi.json
```

## Key Design Decisions

- No Pydantic in core modules (stdlib only)
- FastAPI is an optional dependency
- All dict schemas are explicit factories in `pmn/api/schemas.py`
- Auth middleware is lazy-loaded
- Rate limits are SQLite-backed for local-first deployment

## Future Cloud Migration

To move from SQLite to Postgres:

1. Replace `pmn/storage/db.py` connection logic
2. Add connection pooling
3. Migrate schema with identical `CREATE TABLE` statements
4. Rate limit cache can move to Redis
5. Webhook delivery queue can move to a job queue
