# HESHAM Fleet V7 - Evidence and Driver Accountability Release

## Changes

- Existing tested ONNX/NCNN models are byte-for-byte unchanged. DMS engine has only two previously introduced timing default changes (face 950->650ms, person 1700->1100ms). This preserves model binaries, **not** proof of faster or more accurate runtime inference.
- New/reset driver, tablet-admin, fleet-admin access codes accept 6-128 characters. Existing hashes are retained. Six characters is weaker security; use a long unique code for production.
- Violation snapshot: written first to external SD, associated with immutable event ID, driver and shift at capture time, then asynchronously JPEG-compressed and uploaded via HTTPS into PostgreSQL (max 450 KB per photo); retries while online. Video remains on external SD and uses prior on-demand relay. No silent internal-memory fallback.
- Cloud snapshot gallery: per-device authorized access, no browser downloads, immediately available when upload succeeds; retries when connectivity returns.
- Tablet local SQLite retains final checklist answers and event summary, available in Logs with checklist/date/driver filters.
- Cloud PostgreSQL retains individual checklist answer events, status and shift events, and offers date + driver filtered checklist history and driver activity endpoints.
- Flutter Fleet app adds date/driver filtered checklist history, live driver activity timeline, cloud JPEG gallery, and today's driver performance default. Remote WebSocket includes latest event and cloud snapshot identifiers (2-second refresh loop); Flutter refreshes visible reports when those identifiers change.
- All existing API endpoints retained; new tables created with SQLAlchemy create_all; no destructive schema migration.

## Important operational caveats

1. Snapshot upload needs an accessible removable SD card, valid cloud device authorization, and an Internet connection. Upload is asynchronous, not guaranteed instant. Video files are NOT copied permanently into PostgreSQL.
2. Real-time performance is event-driven and displays **observed** activity only. The tablet's upload worker uses eight-second polling and is not a continuous outbound WebSocket. True sub-second end-to-end real-time is NOT implemented.
3. SD root writes, vendor SDK video recorder, all-camera snapshots, local device build, DMS FPS/recall, and 24x7 endurance were NOT tested on physical VT-7A hardware.
4. PostgreSQL storing large numbers of JPEGs can be costly; configure backups and storage monitoring. No automated evidence retention or deletion policy is included, to avoid destroying audit evidence.
5. For safety, do not deploy to active machinery before bench tests, PLC fault-state checks, and confirmation that DMS latency/accuracy meet on-site acceptance criteria.
6. Do not delete all existing drivers/admins to apply the new password rule. Password resets preserve prior activity; deletion may destroy links or records. Back up PostgreSQL and on-device SQLite first.
7. Snapshot uploader only scans the most recent 400 indexed local items per pass. Very large unsynced backlogs need a pagination implementation before industrial acceptance.
8. Existing source includes vendor signing permissions and cannot be fully validated without licensed hardware/SDK. Vendor keystore is not included.

## New endpoints

POST /api/v1/device/violation-snapshots
GET /api/v1/remote/violation-snapshots?day=YYYY-MM-DD&driver=NAME
GET /api/v1/remote/violation-snapshots/{media_id}
GET /api/v1/remote/checklist-history?day=YYYY-MM-DD&driver=NAME
GET /api/v1/remote/driver-activity?day=YYYY-MM-DD&driver=NAME

All device/remote routes require the existing per-device tokens and tablet scope.

## Tests completed

- V5 backend regression: PASS.
- V6 backend regression: PASS.
- V7 integration: 6-character credentials, JWT-style opaque session tokens, per-device scope, image upload/list/lookup, duplicate handling, malformed date, checklist answers, shift activity, scoped deletion: PASS.
- Model SHA-256 comparison with user-uploaded fast model source: PASS for selected binaries; DmsEngine.java differs only in the two documented sampling defaults.
- Python source compilation: PASS.
- Flutter analyzer / APK build: NOT RUN (Flutter SDK unavailable in this environment).
- Android Java / Gradle APK build: NOT RUN (Android SDK/vendor toolchain unavailable).
- Live Render PostgreSQL migration: NOT RUN; test DB is local SQLite.
- 24/7 physical device operation: NOT RUN.

## Recommended deployment

1. Backup PostgreSQL and external SD/SQLite, capture current build hashes.
2. Deploy backend V7 to staging with same DATABASE_URL, SUPERADMIN_TOKEN, LICENSE_KEY_PEPPER.
3. Create one test user with a six-character code; verify credentials and existing user access.
4. Install test tablet APK built with original authorized keystore. Trigger a safe, supervised DMS event; confirm local JPG, cloud JPG, and event driver/shift attribution. Confirm camera/PLC unaffected.
5. Build Flutter APK using build_apk.bat, verify in-app image and History/Activity filters for multiple drivers.
6. Run 72-hour monitored soak tests and fault injection (offline, SD removed/full, renew/expiry, camera disconnect, PLC loss).
