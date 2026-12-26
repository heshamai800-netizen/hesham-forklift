# HESHAM Forklift Safety Suite V6 — Source Release

Components: VT-7A tablet source, Render/FastAPI/PostgreSQL backend, Flutter cross-platform remote app.

## Changes

1. **Tablet live-camera Admin settings**: the live AI/DMS settings popup now calls `/api/v1/device/admin-authorize`, validating the same admin username/password hash and device as normal tablet login without logging out the driver or replacing the driver token. Authorization lasts two minutes.
2. **DMS**: preserves existing models and model labels. DMS sampling scheduler runs at 100-ms check intervals when worker is idle; default AHD4 person/face recheck preferences are adjusted, while saved user settings and at-least-one-second dwell are retained. Faster detection/accuracy **not guaranteed** without physical benchmarking. The panel exposes inference latency.
3. **Yesterday's driver performance**: tablet welcome screen now scrolls and shows date, logged-in driver, successful checklist count, completed shift duration from local sessions, GPS speed min/max from periodic valid samples, DMS/pedestrian alerts, overspeed and estimated GPS stop counts, and an explicitly **provisional** 0–10 rating (4 DMS + 2 human + 2 overspeed + 2 passed checklist). Missing observations never constitute validated safety performance.
4. **Shift history**: tablet emits SHIFT_START only after successful checklist and SHIFT_END on logout. Backend calculates duration only when both events exist. This does not claim to be an ignition-hour meter.
5. **Per-driver, per-forklift app statistics**: day picker, daily performance cards, existing 30-day violation trend and categories, speed observations and provisional scoring. Forklift selection scopes data to linked IDs.
6. **Super Admin contacts**: `/admin` > tablet > **Approved Calls**. Each forklift can have up to 30 named contacts; only Super Admin sees/saves phone numbers. Numbers are encrypted in PostgreSQL with a key derived from `LICENSE_KEY_PEPPER` (never rotate this secret without a planned migration).
7. **Remote App Calling**: names only, no number, request specific approved slot. The tablet must be online and its operator must approve. Default-phone role and voice SIM required.
8. **Tablet outbound/inbound restrictions**: when licensed, outbound dialing is limited to the Super Admin allowlist once synchronized; no manual number entry. Optional inbound filtering is supplied using Android `CallScreeningService` and needs the OS Call Screening role; functionality may be unsupported by the VT-7A firmware. Before role grant, **incoming calls are not filtered**. Protected system/emergency calls are not filtered.
9. Existing AI models, AHD camera stack, PLC safety code, recording, remote evidence, PostgreSQL accounts and licensing retained. No changes to safety interlock outputs.

## Migration / deployment

- Backup PostgreSQL and copy/verify current tablet SD evidence before installation.
- On Render retain `DATABASE_URL`, `SUPERADMIN_TOKEN`, **`LICENSE_KEY_PEPPER`** unchanged.
- Deploy the backend ZIP first. Dependencies include `cryptography>=44,<47`. `Base.metadata.create_all()` creates the new `authorized_contacts` table; review schema before production deploy.
- Open `/admin`, select a forklift, then the `Approved Calls` tab and add contacts. Avoid personal numbers unless approved by the organization.
- Install updated VT-7A signed APK on a BENCH tablet. Existing signing key must be provided locally; never commit it.
- Update the Flutter app and run `build_apk.bat` with Flutter on Windows. Scaffolding may be created by the build script; actual APK build is not verified here.
- Verify the tablet is online, remote config/contacts synchronize and permissions for default dialer / screening roles on the actual firmware.
- Do NOT use the driver score for employee penalties, disciplinary decisions, or to replace calibrated safety indicators.

## Verified (isolated source tests)

- Python syntax and existing backend smoke tests.
- Multi-forklift access isolation.
- Super Admin-only contact management, phone encryption, device-only phone delivery, no phone number exposure to fleet remote app, unapproved call rejection, tablet data deletion.
- Admin authorization API accepts a valid tablet admin and rejects invalid/driver credentials.
- Device heartbeat / event attribution, daily performance query.
- Java/Android manifest static source check and admin dashboard JavaScript syntax.

## Not verified / limitations

- Android app and Flutter release APK compilation: Flutter/Android SDK not available in execution environment.
- Vendor VT-7A DMS accuracy, model timing/latency, 24x7 reliability, SIM call screening, incoming call whitelist behavior, recording, GPS stop estimate, live PLC I/O, on-device UI layout and media playback.
- PostgreSQL production migration and actual Render deployment.
- Recorded footage, GPS speed and stops are not guaranteed accurate without calibrated sensors / real-device tests.
- If the tablet is offline, settings authorization (which uses same backend credentials) cannot be performed.

## Bench acceptance checklist

1. Admin username/password that works on tablet sign-in also opens Human/DMS settings on live driver camera; wrong credentials rejected; driver not logged out.
2. AHD4 DMS model status ready and events Yawning/Smoking/Phone Use/Drowsiness observed using controlled test videos, with timing and false positive counts recorded.
3. With operator signed in, welcome screen stays scrollable; next/Checklist button visible and previous day's history correctly scoped to that driver.
4. On same forklift with two drivers, previous-day and remote reports separate results by shift. Verify timezones around midnight.
5. After checklist pass and shift end, SHIFT_START/SHIFT_END events persist through backend restart and PostgreSQL reconnect.
6. Super Admin creates contacts. Remote app displays names only, unapproved slots blocked; tablet contact menu contains only approved names. On role-supporting devices test inbound filtering with a real SIM; separately test system emergency access.
7. Test camera/SD/video evidence and PLC connectivity before/after updates, including failure and restart modes.
8. Run overnight/soak test on a spare device before fleet rollout.
