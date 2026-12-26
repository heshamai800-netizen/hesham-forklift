# Render Cloud Backend PATCH - use with existing VT-7A cloud deployment

Update the EXISTING private repository and existing Render service.
Copy cloud_server/server.py, requirements.txt, admin.html and smoke_test.py
to their matching paths; add smoke_remote.py.
Keep render.yaml and existing Render database/env vars in place.
DO NOT recreate PostgreSQL; do not change SUPERADMIN_TOKEN or LICENSE_KEY_PEPPER.
Cloud database migration adds only the new device_presence table on startup;
existing tablets, licenses, users and config tables are preserved.

Git commands (existing repository):
  git add cloud_server/
  git commit -m "Add device-scoped remote admin API and tablet heartbeat"
  git push origin main
DO NOT use git push --force.

Check:
  GET /healthz
  POST /api/v1/remote/login
  GET /api/v1/remote/me
  GET /api/v1/remote/capabilities
  GET /api/v1/remote/status

Tests on your configured Python environment:
  python cloud_server/smoke_test.py
  python cloud_server/smoke_remote.py

Remote API uses a distinct HSR.* token, role admin, 4-digit Tablet ID, expiry binding,
optimistic config versioning, audit events and rate-limited login.
PLC/GPIO safety control is NOT writable by these remote APIs.
Device heartbeat and settings apply after tablet-side update is installed.

## Browser remote admin
Copy the new remote.html, remote.js, remote.css and updated server.py into the existing cloud_server directory. Keep all existing Render environment variables and database. Deploy the existing service, then visit /remote. Sign in using the tablet-specific admin account. Browser session is held in memory; refreshing requires login again. No live camera or physical PLC override is provided. Existing /admin remains unchanged.
