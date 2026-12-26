# PostgreSQL foreign-key fix

Fixed `POST /api/v1/superadmin/tablets` so `Tablet` parent row is flushed before 10 `CheckItem` children. This prevents the observed `checklist_items_tablet_id_fkey` failure for ID 0001.

## Deployment
- Back up PostgreSQL before deploying. Keep the same DATABASE_URL, SUPERADMIN_TOKEN, LICENSE_KEY_PEPPER.
- Replace backend source without resetting database.
- Deploy. Create one tablet through existing Super Admin UI and verify its default checklist.
- Existing tablet records are not modified by this fix. If IDs were lost in earlier ephemeral SQLite redeploys, recover from backups; do not insert fabricated users or license keys.

## Tests
Run `python cloud_server/test_tablet_fk.py` from cloud_server directory (or `python test_tablet_fk.py` while in cloud_server), plus original smoke tests. No live PostgreSQL test performed.

## License endpoint 404
GET /api/v1/device/license may return HTTP 404 when the supplied tablet context is unknown, or because request/authentication is wrong. Investigate separately after checking /docs and tablet registration; this FK patch does not modify device licensing behavior.
