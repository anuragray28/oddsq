# PMN Cloud Deployment Notes

Local v1 uses SQLite and static files. Cloud v1 can keep the same contracts:

- API service: FastAPI
- Worker: orchestrator process
- Database: Postgres when SQLite is no longer enough
- Static site: CDN/object storage
- Raw archive/images: object storage
- Monitoring: source health, cycle status, API usage, webhook failures

Do not deploy secrets in code. Use environment variables or a managed secret store.
