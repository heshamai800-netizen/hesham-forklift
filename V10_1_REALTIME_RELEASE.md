# HESHTAB V10.1 – Realtime fleet and shutdown recovery (TEST CANDIDATE)

**Status:** This is an incremental source release based on the prior V10 test candidate. It is **not certified for live forklift safety deployment**. Requires vendor-signed Android build, Flutter build and physical VT-7A/PLC tests. PostgreSQL backup first.

## Implemented changes

1. Backend `GET /api/v1/fleet/tablets` now returns a fleet-scoped `latest_violation` object containing ID, type, description, time and shift ID, plus shift activity state. Admin events, checklists and login events do not appear as violations. Uses one grouped query for the latest violation from every linked forklift.
2. Backend `WS /api/v1/fleet/live` authenticates the existing `HSF.` fleet token from the **first websocket message** (not URL), revalidates the session each cycle, and emits changed fleet cards with approximately one-second database sampling. Only linked forklifts are accessible.
3. Selected forklift status `WS /api/v1/remote/live` also polls every second and includes the latest event description.
4. Web `/remote` fleet overview subscribes to the new authenticated websocket. Reconnects after disconnect, closes it when opening a forklift or logging out, and displays latest violation on forklift card.
5. Flutter fleet overview connects to the same WebSocket, displays violation type/description/time, auto-reconnects, and prevents the fleet feed from continuing when the detail page is open.
6. Android registered `ShiftPowerReceiver` for actual system `ACTION_SHUTDOWN` and `BOOT_COMPLETED`. On graceful shutdown, it closes open *checklist-submitted* local sessions. On boot recovery, it closes any stranded open sessions at the last locally observed activity timestamp. Outbound `SHIFT_END` is persisted in the cloud SQLite outbox with an idempotent key.
7. Android cloud synchronization now sends newly queued events on a dedicated event network worker instead of waiting behind other remote config/directory/evidence requests. Offline events remain persisted and retry after reconnection.
8. Backend processes explicit `SHIFT_END` by clearing the current presence's driver/shift only if its shift ID matches, so a delayed old event cannot close a newer shift.
9. If heartbeats stop, the server reports `inactive_or_unconfirmed` after ~40 seconds; it does **not** falsely claim that loss of connectivity proves tablet shutdown. Existing event and user data are preserved.

## Key limits

- A sudden power cut does not issue a broadcast. The tablet can only conclusively recover a stranded shift when Android boots again, using the last activity timestamp. The server can mark its active status as unconfirmed after a heartbeat timeout; it cannot tell power loss apart from mobile-network loss.
- The backend WebSocket samples DB changes at ~1-second intervals, *after* the tablet successfully uploads events. End-to-end delivery depends on mobile network, Render scheduling and PostgreSQL performance; zero latency is not guaranteed.
- Four-camera WebRTC live video is **not implemented**. Browser still has on-demand snapshots only.
- Exact 60s BEFORE + 60s AFTER violation MP4 and removal of vendor continuous recording are **not implemented**. Existing vendor recording remains; do not mislabel it as event-only.
- Clock rollback hardened licensing, multi-worker transient snapshot relay, hardware AI watchdog validation and independent PLC functional-safety assessment are still pending.
- Original V10 photo privacy change is retained; new snapshots are not stored as PostgreSQL image blobs.

## Automated tests completed (offline)

- Python syntax (`server.py`)
- Remote web JavaScript syntax (`remote.js`)
- `test_v10_realtime_fleet.py`: fleet WebSocket authentication, login filter, violation alert, stale shift, duplicate/late shift end not closing new shift
- `test_v10_media_privacy.py`
- `test_v5_features.py`, `test_v7_regression.py`, `test_v8_stability.py`
- All ZIP CRC integrity checks

## Manual tester protocol

1. Back up PostgreSQL and tablet SD. Deploy backend to a staging service using the existing environment variables. Do not overwrite production without backup.
2. Update tablet source, build a vendor-signed test APK and install on **one non-operational** VT-7A. No existing data migration is intended.
3. Update Flutter source and compile a test APK; log into the same fleet on browser and Flutter.
4. With tablet active, verify driver/shift and GPS/speed. Trigger a permitted DMS test violation (not while driving); verify card displays the correct event kind, detail and timestamp, and the alert stays scoped to that forklift.
5. Disconnect tablet Internet while it remains powered ON. Browser should show offline and `inactive_or_unconfirmed`, not claim definite power-off. Reconnect; event outbox must resync without duplicating events.
6. End driver session. Confirm `SHIFT_END` arrives and remote active driver/shift clear.
7. Turn tablet off via Android shutdown and reboot. Verify one local `SHIFT_END` per open shift, last activity time, logout and cloud reconciliation.
8. Hard power loss test only under safe lab conditions: after reboot, verify last-active-time shift closure. Exact power-off time cannot be reconstructed.
9. Verify multi-forklift isolation, old event arriving after a new driver's heartbeat, websocket reconnect, logout and permission revocation.
10. Verify existing DMS detection, camera reconnect, SD evidence, PLC watchdog, licensing, local models and settings unchanged. Independently validate any stop logic with qualified safety engineer.

**Never rely on cloud WebSockets or license state to actuate the forklift's functional safety stop.**
