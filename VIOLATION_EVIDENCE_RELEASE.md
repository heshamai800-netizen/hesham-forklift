# HESHAM Forklift Safety - Removable SD Evidence Relay (Prototype Release)

## User-facing workflow
- Web UI uses business labels: Forklift ID, Fleet Admin ID, Operator ID, Access Code, Device Activation, Violation Evidence. Server, Cloud and password terminology is not used in the principal login screens.
- Open `/remote`, choose a forklift, select **Violation Evidence**, then **Refresh recordings**. Wait for the tablet polling cycle (15 s), then **View available recordings**.
- Choose **View image** or **Play video**. Only at this point is the selected file transferred from the online tablet; the web service holds bytes in process RAM for up to 8 minutes and does not persist media in PostgreSQL or on its disk.
- Access uses existing tablet-scoped administrator authentication and device JWT-equivalent session tokens. Other forklifts are isolated. Requests are audited using the existing command queue.

## Requirements and limitations
- Tablet and viewer must be online. No remote media playback while the forklift tablet is offline.
- One Uvicorn worker (`WEB_CONCURRENCY=1`) is required for the in-memory evidence relay. Restart/deploy interrupts transfers. Only 2 transfers globally should be admitted by the relay; current implementation limits transfers to two concurrent files globally; monitor service memory.
- Per-file upper limit: **48 MiB**; videos above limit cannot transfer through this implementation.
- Media is only held temporarily in the service process memory. This does **not** mean no cellular data usage: viewing a clip consumes a full transfer.
- The vendor recorder output/container must be playable MP4. Camera channel map and finalized file segment behavior require VT-7A hardware verification.
- Violation video selection is a best-effort finalized vendor segment, NOT guaranteed exactly 15 s pre-event plus 15 s post-event. This should be validated and corrected before production safety evidence reliance.
- Evidence index is on SD card in `HESHAM_EVIDENCE/<forklift_id>/evidence_index.jsonl`; the date-specific media is in `HESHAM_EVIDENCE/<forklift_id>/<YYYY-MM-DD>/video` and `/snapshot`.
- Media is never automatically uploaded as event evidence. Only a requested file passes through temporary memory for the active viewer. Existing `/api/v1/device/snapshot` feature still saves a small **latest snapshot** in PostgreSQL and is independent of violation evidence; disable it separately if zero cloud image retention is mandatory.
- Authentication and video access must be tested over real network conditions. Physical device and Android build were **not** validated in this environment.

## Deployment
1. Backup PostgreSQL. Keep `DATABASE_URL`, `SUPERADMIN_TOKEN`, and `LICENSE_KEY_PEPPER` unchanged.
2. Update the existing Render service with the whole backend source; run existing regression tests.
3. Do not deploy the new web UI unless the tablet application is updated too.
4. For protected evidence, run a real tablet trial and check wrong-tenant access, disabled admin, restart recovery, unplugged SD, corrupt MP4 and network interruption.

## Verification performed
- Backend Python compile successful.
- `test_evidence_relay.py`: authenticated catalog, requested-media integrity, isolation and missing-auth tests passed.
- Existing smoke, fleet isolation and PostgreSQL configuration tests passed in fresh local SQLite test databases.
- JavaScript syntax parse successful via Node.

## Known pending
- Real VT-7A APK compilation, recorder callback and SD card mounting proof.
- Guaranteed exact 30-second MP4 trimming/cross-segment stitching.
- Load test of many concurrent video viewers and fleet-wide memory cap.
- Camera physical-to-logical channel mapping verification.
- Full automatic retention and evidence-file lifecycle rules.
