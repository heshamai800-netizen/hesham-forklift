# HESHTAB V10 developer/test candidate — NOT cleared for live forklift safety use

Branding: HESHTAB; Hesham Industrial Solutions. Logo sourced from the user's logo.webp.

## Implemented in this package
- Tablet app launcher icon replaced across 5 mipmap densities; tablet suite page headers branded.
- Flutter brand logo, app display identity, faster persistent HTTP client and a 12-second API timeout.
- Remote web branded login/header and responsive, accessible action button styling.
- Remote snapshot JPEG request moved to a bounded, 120-second *process-memory-only* cache; no new latest snapshot blobs inserted into PostgreSQL.
- Violation image uploads accepted for backwards compatibility but only metadata stored; image bytes discarded.
- Tablet snapshot background synchronization switched from copying JPEGs to publishing SD media catalog metadata.
- Existing authorized, transient on-demand SD media delivery endpoints remain available.
- Existing license grace, backend query improvements, safety AI logic and other V9 features retained.

## NOT implemented or verified
- Exact 60 seconds BEFORE and 60 seconds AFTER violation as one finalized MP4. Existing vendor recording remains in place and MAY RECORD CONTINUOUSLY. Do not claim otherwise.
- WebRTC live streaming and browser multi-camera video; current browser shows on-demand snapshots, not WebRTC.
- Independent certified PLC safety and emergency stop logic.
- Clock rollback-resistant licensing across all offline scenarios.
- Vendor-signed Android APK, Flutter executable build, physical VT-7A video/camera performance, actual PLC functional safety validation, 72-hour endurance tests.

## Compatibility & migration
- No existing PostgreSQL media blobs are removed automatically. Old media remain until explicitly purged by a DBA after backup.
- The old violation-snapshot retrieval endpoint supports temporary 120-second in-memory compatibility frames and previously stored historical images; new image bytes are not written to PostgreSQL. For older expired frames, open Violation Evidence.
- Remote snapshots are ephemeral, unavailable across process restart or on another Render worker. Single-worker deployment is assumed for transient snapshot and evidence relay.
- No source or database records are silently deleted, but client app tests are needed before upgrade.
- Old baseline regression scripts may test outdated JPEG-storage behaviour and must be updated separately.

## Critical deployment checks
1. Back up PostgreSQL and SD card. Use a test Render deployment first.
2. Verify the tablet can read/write SD/HESHAM_EVIDENCE and publish its catalog.
3. Verify connected admin can request a camera snapshot, see it quickly, and it is not stored in PostgreSQL.
4. Verify existing fleet login, driver CRUD, licensing, storage policies, and evidence access.
5. Check full video storage and recording start/stop: **continuous recording is still present**.
6. Measure detection accuracy/latency and camera recovery on VT-7A; validate independent PLC fail-safe with qualified engineer.
7. Do not deploy this source as a certified safety system without physical validation and the missing recording/streaming implementation.
