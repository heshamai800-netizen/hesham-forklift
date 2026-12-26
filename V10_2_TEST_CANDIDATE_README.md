# HESHTAB V10.2 test candidate - scoped fixes

This is not certified for an operating industrial forklift.

## Implemented in this update
- New on-demand and violation snapshots may use optional **Redis transient TTL cache** (`HESHTAB_TRANSIENT_REDIS_URL`) across API workers. No new permanent media bytes are written to PostgreSQL.
- Transient JPEG cache expires after 120 seconds. Redis itself must be configured with persistence disabled, TLS and access control; otherwise snapshots could persist in a Redis snapshot/AOF despite the TTL.
- Without Redis, existing bounded process-local cache continues working for single-worker/local testing.
- Fleet WebSocket and shift state logic from V10.1 preserved.
- Flutter HTTP body read now has a 15-second timeout in addition to its connect/headers timeout, limiting indefinite spinner risk.

## Known remaining feature gaps (do not claim completed)
1. Event-based 60 seconds pre + 60 seconds post MP4 recording is **not implemented**. Vendor recorder still continuous.
2. Four-camera WebRTC video is **not implemented**; STUN/TURN and Android H.264 transport remain required.
3. PLC safety mechanism has NOT received independent safety review or on-machine validation.
4. Reliable multi-worker 48 MiB evidence relay and streaming tickets still use process memory; changing snapshots alone does not fix media transfer across workers.
5. Licence anti-clock-rollback is NOT independently verified.
6. Android and Flutter release binaries NOT compiled here; VT-7A tests and 72 h endurance remain outstanding.

## Setup
Use existing environment unchanged except optional `HESHTAB_TRANSIENT_REDIS_URL=rediss://...` for transient cross-worker JPEG snapshots. Redis configured without AOF/RDB is required for the no-server-persistence goal. Restart all backend workers after updating requirements. Keep one backend worker until the evidence relay has a distributed implementation.

## Deployment sequence
Backup PostgreSQL, deploy backend in staging, verify licenses/authorization/violation cards, build/test tablet on vendor hardware, then build/test Flutter. Never use this test candidate for safety interlocking.
