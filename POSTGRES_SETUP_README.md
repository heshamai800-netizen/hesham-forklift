# HESHAM Forklift - Persistent PostgreSQL release

## What changed
- Keeps all original backend API routes and the web fleet UI.
- Existing `server.py` already supported `DATABASE_URL` and `psycopg`; no database rewrite was needed.
- **Now fails safely on Render** if `DATABASE_URL` is absent or points to SQLite, instead of silently creating an ephemeral database.
- PostgreSQL pool uses connection health checks and idle connection recycling.
- Includes one-time **SQLite to EMPTY PostgreSQL** migration utility and schema/credential checks.
- `render.yaml` no longer instructs Render to create a second unrelated database or regenerate existing secrets. It is illustrative; don't create a new blueprint over an existing service.

## Step-by-step deployment
1. In the newly created Render Postgres database, copy **Internal Database URL**. Do NOT post it in chat or commit it to Git.
2. On the **existing `hesham-forklift` web service**, Environment, add `DATABASE_URL` with the exact Internal Database URL. Confirm the service and database share a workspace/region; otherwise use an appropriately secured external connection.
3. Preserve the **exact existing** `SUPERADMIN_TOKEN` and `LICENSE_KEY_PEPPER`. Rotating PEPPER invalidates existing license key/session digests. Keep the root token too, or admins must use its replacement.
4. Before deploying, back up any accessible `hesham_cloud.sqlite3` from the *currently running* service. If it has already been lost after redeploy, it cannot be recovered from the new empty PostgreSQL database; restore from an earlier real backup.
5. When migrating SQLite records, first build a staging environment using this code and a copy of the target DB. Avoid writes while migrating and preserve DB backups. **Never run migration into nonempty PG**.
6. Build: `pip install -r cloud_server/requirements.txt`; start for initial schema creation: `uvicorn server:app --host 0.0.0.0 --port $PORT` using rootDir `cloud_server` on Render.
7. For a blank new PostgreSQL database, application startup creates tables but cannot recreate accounts or licenses from a missing backup. Use `/admin` to register new accounts only after verifying migration is unavailable.
8. Check `GET /healthz`, API `/docs`, `/admin`, `/remote`, fleet linking and re-login. Confirm records remain unchanged after restarting/redeploying the web service. Do not rotate secrets during the test.

## Migration script (ONLY if a real SQLite backup is available)
Set `DATABASE_URL` in a secure terminal environment (not shell history). From `cloud_server`:
`python migrate_sqlite_to_postgres.py --sqlite ./backup/hesham_cloud.sqlite3 --dry-run`
Then, after checking that target PostgreSQL is empty, execute `--apply` and verify counts. The script refuses a nonempty target and runs changes in a transaction. Existing passwords are stored as salted hashes; no plaintext password recovery. If a migration contains license digests, **reuse existing `LICENSE_KEY_PEPPER`**.

## What is NOT automatically solved
- Existing credentials already lost due to ephemeral Render SQLite cannot be recovered without a backup.
- `Base.metadata.create_all` only creates missing tables; it does not alter existing table schemas. Future schema changes require reviewed migrations (Alembic recommended).
- Database credentials/records in PostgreSQL persist across app redeploys but still require PostgreSQL backups and appropriate plan/retention. Photo/video file storage needs separate object storage.
- Live hardware safety and Android operation are unchanged.
