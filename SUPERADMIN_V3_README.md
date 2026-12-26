# HESHAM Super Admin Command Center V3

## Scope
This release upgrades `/admin` into a responsive overview with forklift cards, searchable device list, detailed per-tablet information and tables rather than displaying raw API JSON.

Features:
- Fleet summary: total tablets, online, active license, admins and drivers.
- Search by ID/name/current driver/location and filter by license status.
- Tablet details: license, masked device binding, driver, last heartbeat, speed, location, PLC status and linked fleet admin account names.
- Dedicated tabs for drivers/admin accounts, checklist inspection, recent events, config inspection.
- Admin/driver account creation, enable/disable and password reset.
- Generate / renew activation key, revoke license, unbind device, create tablet.
- Permanent tablet deletion requiring exact typed `DELETE ####` confirmation; dependent records removed transactionally (accounts, checklists, snapshots, events, fleet links, tokens, commands and presence).
- Uses existing Super Admin bearer token; no token persisted to disk or browser storage.

## Important security limitation
Existing activation keys CANNOT be shown: only a one-way HMAC digest exists in the database. The new key is revealed ONCE upon issuance/renewal. Neither original keys nor account passwords are recoverable. Do not modify LICENSE_KEY_PEPPER or SUPERADMIN_TOKEN across deployments.

## Deployment
1. Back up the current PostgreSQL database before deployment, especially because this update introduces a deletion endpoint.
2. Unzip and update the existing backend source files on the same branch/service (keep `.env` and secrets out of Git).
3. Retain `DATABASE_URL`, `SUPERADMIN_TOKEN`, `LICENSE_KEY_PEPPER` unchanged.
4. Deploy backend and check `/healthz`, `/docs` and `/admin`.
5. On `/admin`, paste the Super Admin token from your secure location; it is held only in page memory and cleared from the input after Connect.
6. Choose any tablet to inspect the tabs and verify registration. Use deletion only after backing up.

## Limitations
- Existing issued license key and user password are impossible to display by design. New license issuance will invalidate the previous key and device session; the tablet must re-activate.
- Live video streaming and snapshot transport depend on separate tablet APIs and are not added or modified by this Super Admin UI release.
- Config, checklist and events are shown read-only in Super Admin; existing authorized Remote Fleet dashboard provides operational editing.
- No production PostgreSQL or physical device testing was possible in the local testing environment. Validate on staging before production.

## Tests
Run in an isolated local environment with `SUPERADMIN_TOKEN` and `LICENSE_KEY_PEPPER` (distinct 32+ chars):

```
cd cloud_server
python smoke_test.py
python smoke_remote.py
python test_fleet_upgrade.py
python test_tablet_fk.py
python test_postgres_config.py
python test_superadmin_v3.py
```

Use an isolated SQLite test DB via DATABASE_URL for local tests. Do not run destructive tests against production PostgreSQL.

For live PostgreSQL manual checks: confirm data persists after backend restart; verify tablet 0001 details, license statuses and event counts; test wrong token rejection. Do not test deletion on production data.
