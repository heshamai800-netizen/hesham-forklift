# HESHAM Render V5: Persistent Evidence and Fleet Statistics

Changes relative to the prior WebSocket Media V4 backend:

1. `evidence_metadata` PostgreSQL table holds media ID, device ID, event, capture time and sizes only. NO MP4/JPEG bytes are stored permanently. Device catalogue upload upserts the database, allowing lists to survive Render restarts. When the tablet publishes a new complete catalogue, stale metadata is removed.
2. `driver_shift_map` associates driver IDs with opaque shift IDs reported in device heartbeats. A mismatch does not silently reassign historical records.
3. `driver_speed_samples` saves reported heartbeat speed at most once per 60 seconds per shift; used for sampled min/max/avg over the selected period. This is not a precision speed sensor or proof of movement.
4. `/api/v1/remote/driver-statistics?days=30` summarizes driver events, violations, checklist events, speed and counts per day. Events with unverifiable driver attribution are Unassigned.
5. `/api/v1/remote/status` now also returns `coordinates` when existing reported `location` is a valid latitude/longitude pair; strings like 'Factory floor' do not become invented GPS coordinates.
6. Media transfer authorization, fleet link isolation, device activation, existing admin pages and existing APIs retained. Temporary selected-media bytes and playback tickets still reside only in process RAM.
7. New tables are created by existing `Base.metadata.create_all(engine)` during startup. No destructive migration or database reset is required.

## Safe deployment
- Back up the production PostgreSQL database first.
- Preserve `DATABASE_URL`, `SUPERADMIN_TOKEN`, `LICENSE_KEY_PEPPER` and existing Render environment values.
- Deploy backend V5 first, then the V5 Flutter app.
- Ensure the VT-7A tablet is online, recording to its SD card, and publishing evidence catalogues.
- Verify `GET /healthz`, `GET /api/v1/remote/evidence`, `GET /api/v1/remote/driver-statistics?days=30` with an authorized linked fleet identity.
- Test two different forklifts for cross-tenant isolation.
- Do not interpret an HTTP acknowledgement of a setting save as an acknowledgement of applied settings on the tablet.

## Verification
- Python bytecode compilation and existing local smoke/regression suites were run.
- `test_v5_features.py` validates SD evidence list after in-memory catalogue clear, settings, driver/checklist CRUD, GPS, shift mapping, sampled speed statistics and dependent-record deletion.
- Live PostgreSQL migration and deployed Android APK are not tested by this package.
