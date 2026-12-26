# HESHAM Fleet Web Dashboard — source release

## Deploy
1. Back up Render Postgres database, environment variables, and current Git revision. DO NOT redeploy with SQLite in production.
2. Deploy this source to the EXISTING Render web service with its existing `DATABASE_URL`, `SUPERADMIN_TOKEN`, and `LICENSE_KEY_PEPPER`. Do not rotate the pepper without migrating hashes.
3. New tables (`fleet_owners`, `fleet_links`, `fleet_sessions`, `device_commands`) are created using SQLAlchemy `create_all` at server startup. Existing tables remain intact. For production change control, review/apply an explicit migration in a staging environment first.
4. Open `/remote`, choose **Create fleet**, enter a NEW fleet username/password, and verify the first 4-digit tablet ID and tablet cloud admin credentials.
5. Add further forklifts by their tablet ID and cloud admin credentials. Those passwords are **not retained**. Fleet membership is persisted in DB; fleet sessions last eight hours.
6. Update tablet APK separately before attempting remote recorder / saved-contact requests. Previous APK has no device command handler.
7. Do not share API keys, activation/license secrets or superadmin credentials in messages; rotate exposed secrets if needed.

## Implemented
- Per-customer fleet account, persistent linking, selected-forklift access checks, revoke/unlink.
- Responsive multi-card overview and per-tablet pages, online/offline, driver, speed and location as reported by tablet.
- Driver add / disable; historical data retained. Cloud admin cannot delete other admin accounts.
- Checklist add/edit/disable, today's synced checklist event history.
- Remote DMS, human AI, GPS cloud telemetry enable/disable, speed limit, contact names and notifications using pre-existing validated config keys.
- Read-only DMS events and command status/auditing.
- Remote request queue with per-device authentication and acknowledgements for recorder commands and saved-contact call prompts.
- Web hides saved phone numbers; remote request names use contact slots, never raw phone-number input.
- Device commands are at-most-once dispatched to avoid accidental repeated calling. A network outage after dispatch may leave commands in `dispatched` state, requiring the admin to verify the device manually.

## NOT implemented / limitations
- Continuous live AHD video **not implemented**. On-demand snapshots now use the existing `TextureView` preview bitmap and a bounded JPEG (max 120 KB). The latest image per camera is stored in the database and shown only to authenticated admins. This preview-based capture must be validated on the physical VT-7A vendor firmware; it is not equivalent to `QCarPicWriter` full-resolution captures. No automated retention purge is implemented; overwrite-only latest snapshots need a site retention/privacy policy.
- SIM call initiation from the **remote admin's phone** is not possible through backend APIs alone. Requests produce an approval dialogue on the *tablet's* vendor camera activity; actual voice calling depends on SIM, cellular voice support, dialer role and Android permissions. The command ACK means dialogue shown, NOT call connected.
- Android/iOS Flutter remote app is a **separate source tree not included**. This package updates the web dashboard and tablet vendor Android source only.
- Full checklist answer detail isn't guaranteed; legacy backend only stores events and shift strings, not a dedicated signed checklist submission table.
- Location/speed require GPS fix; position and speed cannot be inferred without valid sensor readings.
- No claim of guaranteed bug-free or industry safety certification. Site FAT/SAT, safety PLC and 24/7 soak tests mandatory.

## Verification
From `cloud_server` with Python requirements installed:
```
python test_fleet_upgrade.py
python smoke_remote.py
SUPERADMIN_TOKEN=<use_test_secret> LICENSE_KEY_PEPPER=<different_test_secret> DATABASE_URL=sqlite:///./fresh_test.sqlite3 python smoke_test.py
```
Run each smoke test with a fresh disposable database. The above tests use simulated HTTP clients, not real hardware.

See `RELEASE_TEST_MATRIX.md` for production commissioning and regression acceptance.
