# HESHAM Fleet Upgrade — QA checklist / acceptance matrix

## Verified in this environment (automated)
- Python server compiles; JavaScript `node --check` passes.
- Baseline backend smoke: 27 API requests, login/license/revoke, role guard, device event queue, config, checklist.
- Existing remote API smoke: login, tablet isolation, settings validation, user management, audit and event history.
- Fleet test: create fleet, link two valid tablets, reject invalid password, deny unlinked third tablet, scoped settings and drivers, command queue, device-specific acknowledgement, prevent command replay, unlink, logout.
- Tablet source regression: telemetry preferences, remote command handler, vendor recorder methods, dialer bridge, NCNN/PLC source retained.

## Not executable here
- Gradle assembleDebug / Java/NDK compile (Android SDK, vendor SDK and signing keystore unavailable in current runner).
- Physical VT-7A 3R AHD1–AHD4 video, telephony and QCarRecorder native function tests.
- Render deployment with actual Postgres and hardware end-to-end command polling.
- Camera live video streaming is not implemented; screenshot transfer is added but cannot be physically tested here.

## Required staged hardware acceptance
1. **Unchanged capabilities:** Camera1–4, DMS alerts (all 9 classes), ROI, YOLO11s/n switching, PLC heartbeat and reverse AHD, alarms, face enroll/login, shift checklist; compare with current APK.
2. **Recording:** vendor SD storage present/missing, ON/OFF while camera active, repeated commands, simultaneous DMS load, power loss recovery; check actual file and playback.
3. **Calls:** 5 saved contact slots, user confirmation, SIM present/absent, default dialer role, permission denied; remote page must never show numbers; outgoing call must be initiated only locally.
4. **Fleet security:** 2 customers with 3 tablets each, stolen token, invalid ID, revoked license, disabled admin, unlink, expired fleet session, wrong password, concurrent users.
5. **Config:** DMS/human/ROI/GPS/speed thresholds, server version conflicts, cached configuration and offline-to-online recovery, verify local application after cloud sync.
6. **Checklist:** edit/add/disable, driver historical submissions unchanged, repeated sync, duplicate ID labels, offline submit and reconnect.
7. **Safety:** PLC disconnected, license expires in operation, alarm remains local, fork motion logic validated with risk assessment; no changes to PLC via remote commands.
8. **Reliability:** 72h continuous pilot, log CPU/RAM/temperature/storage, reconnect, repeated sign-in, app crash and restart, flash storage full.
9. **Upgrade:** deployment backup, staging DB migration, rollback to known working revision and database restoration rehearsal.

Release gate: DO NOT claim industrial production readiness until all physical/safety tests pass and failures have owners and fixes.
