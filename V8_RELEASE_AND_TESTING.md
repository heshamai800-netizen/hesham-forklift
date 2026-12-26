# HESHTAB V8 - SAFETY & STABILITY PATCH (December 25, 2026)

## Read before installation
This is a **source-code test build**, not a certified industrial safety product.
The archive is based on V7. Existing Android model binaries, vendor AHD SDK, local driver and PLC code are retained. Production database credentials and vendor signing keys are NOT included.

## Implemented corrections
- Backend WebSocket: bounded count query and worker-thread ORM calls, short-lived sessions. Verified with 20 parallel local SQLite TestClient viewers and /healthz.
- Fleet linking/register: six wrong admin password attempts in 5 min are throttled per scope in process memory; successful credentials do not count. A Redis/distributed rate limiter is still required for multi-instance production.
- Super Admin admin-password reset/disable invalidates linked-forklift fleet access; existing drivers and forklift records are retained.
- PLC diagnostic strings are bounded to 160 characters before submission; oversized input does not reject the whole heartbeat.
- Flutter: switching forklifts clears old evidence, statistics and configuration; WebSocket disconnect is displayed as offline/stale. Existing scoped API isolation remains enforced on the server.
- Recording SD policy: user-editable threshold 50-95%, default 85%; retention 1-365 days, default 30. Oldest finalized recordings are deleted first in a bounded background job; recent files (<2 h), incident clips under retention, and snapshots without confirmed cloud upload are protected. If safe deletion cannot reclaim storage, no forced data loss; record/store must report low storage.
- Tablet Evidence UI: Storage Overwrite Policy button, current SD usage and free space displayed.
- Remote Web: Storage Policy tab; Flutter Remote Settings: media_used_threshold and media_retention_days editable using existing config API. Remote values apply on tablet's next successful settings sync, not instantly when offline.
- Evidence catalogue: one-pass manifest parsing instead of O(n^2) file lookup, and malformed index rows are skipped rather than blocking later evidence.
- Shift attribution: outgoing shift ids include a persistent installation scope; raw local SQLite IDs remain unchanged. Historical records are not rewritten.
- MainActivity: screen-off broadcast no longer manually calls onDestroy() or switches off camera power/recorder. Actual vendor preview lifecycle on screen-off still needs hardware testing.
- Missing/old camera frames trigger reconnect and explicit local diagnostic event. This does NOT implement a safety-rated PLC interlock.
- A separate vendor-signed release build BAT is supplied; the original debug builder remains unchanged.
- Flutter deprecated DropdownButtonFormField.value corrected and package version updated to 8.0.0+8.

## What remains UNVERIFIED or outside this release
- No Android SDK/Flutter SDK in this runtime: no actual APK compile, AHD SDK tests, physical SD-root permission tests, or iPhone build.
- No physical forklift/PLC available: NO validation of safety-rated AI-health->PLC fault signaling or emergency stop. DO NOT rely on software-only heartbeat for personnel protection.
- Model binaries are kept unchanged; inference FPS, DMS latency, accuracy and recall have not been benchmarked, so no guaranteed speed improvement is asserted.
- 72-hour heated device soak, power loss recovery, video segment finalization, license expiry during driving and RTSP/AHD reconnect need onsite testing.
- Backend data retention, object storage and durable distributed authentication rate limiting require further operations planning.
- Local cleanup intentionally protects unuploaded snapshots, potentially stopping new recording instead of deleting evidence when the card is saturated.

## Suggested test procedure
1. Backup PostgreSQL and record current database/schema version. Apply backend on staging, not an unverified production forklift.
2. Confirm /healthz, /docs, /admin and /remote. Test single/multiple fleet login, admin reset -> access revoked, 20 WebSocket viewers and wrong-credentials throttle.
3. Install test tablet from BUILD_RELEASE_APK.bat using original authorized platform signing environment; confirm all models load and AI, DMS, recording, PLC and checklist remain functional.
4. Insert removable writable SD; set overwrite at 85%, verify UI. With **test SD card only**, populate old test MP4 files, simulate 85% usage and verify oldest finalized recordings disappear, not recent MP4, violation clips within retention or unuploaded snapshots.
5. Verify 4 camera streams, hot unplug/reconnect, screen-off behavior, temperature and memory over 72 hours, SD reinsert and recording recovery.
6. Confirm remote/web/Flutter settings edits are applied on tablet; disconnect and switch forklifts and ensure no stale/wrong evidence.
7. Independently validate PLC output/AI-health safety requirements with the responsible machine safety engineer before any live deployment.

## Configuration
App-local UI: Administrator -> Violation Evidence -> STORAGE OVERWRITE POLICY.
Remote Flutter UI: Forklift -> Settings -> Media used threshold and Media retention days.
Remote web UI: Forklift -> Storage Policy.
SD folder: <REMOVABLE SD ROOT>/HESHAM_EVIDENCE/<four-digit forklift ID>/<YYYY-MM-DD>/{video,snapshot}/.

WARNING: A storage threshold is a cleanup trigger, not a guarantee that deletion is possible. Critical or unuploaded incident evidence must not be silently deleted.
