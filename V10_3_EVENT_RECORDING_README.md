# HESHTAB V10.3 - Violation Evidence Test Candidate

**NOT approved for industrial production / personnel protection.**

## What was changed
- Quectel's original main camera recorder is constrained to temporary, time-based 60-second MP4 segments, stored on removable SD. Long-running sub-stream file recording disabled in event mode.
- Temporary main segments are deleted after ~10 minutes (finalized and unchanged). Normal video is not retained permanently; the SD card does contain a rolling temporary video cache. This is **not** a pure RAM-only encoder callback buffer.
- New `suite/EventClipMuxer.java`: when violation occurs, remux the finalized source MP4 segments covering -60 to +60 seconds into `UUID_violation.mp4`, video only. No file is advertised when coverage or codec verification fails. Keyframe / frame timing can shift the exact duration.
- Snapshot JPEG is stored immediately and cataloged on the removable SD card; after a complete clip is made, its metadata is also synchronized.
- Corrected the serious manifest resolution mismatch for `UUIDv` video IDs versus the actual `UUID_violation.mp4` pathname (previous remote videos would not resolve).
- Vendor free-space callback no longer selects arbitrary recorder history for deletion, to avoid incident evidence loss.
- Remote web evidence list auto-refreshes when WebSocket evidence count changes; Flutter already supported this in V10.2.
- Extended remote web/Flutter evidence retrieval polling window to allow larger authenticated video transfers without keeping a database copy.
- Existing backend on-demand media relay remains transient process memory; original video/snapshot files remain on tablet SD. Server PostgreSQL stores metadata only for new evidence.

## Known limitations / MUST test
1. Physical VT-7A SDK and camera tests have NOT been performed. Confirm `setFileSegmentThreshold(1, 60000)` actually finalizes each MP4 every ~60s and that notifyRecoderVideoResult is invoked after finalization.
2. SDK could use non-monotonic timestamps or non-AVC encoding; the muxer safely rejects incomplete / unsupported sources. Confirm MP4 plays on tablet and web, 60 sec pre + 60 sec post using a stopwatch. Video clips are VIDEO-ONLY (no audio). Keyframe alignment can shorten the clip by ~2 seconds.
3. An event clip is available for remote viewing **only after the 60s post-window and vendor segment finalization** plus catalog sync, and may be delayed by large file transfer / network conditions. It is NOT a real-time live feed.
4. Vendor main MP4s are temporarily saved to removable SD for a ~10 minute rolling window, then removed. This design is not RAM-only recording. Monitor SD card write cycles/available space in 24x7 operation.
5. If tablet crashes/powers off during the event, it may leave no finalized post-event clip. Snapshot may remain. Remote media requires tablet online.
6. A single backend worker is recommended for on-demand video relay. Multi-worker shared media transfer remains future work.
7. Video transfer limit is 48 MiB; the recorder caps bitrate at <= 2 Mbit/s to target below this ceiling for a 120-second clip. Actual VBR overshoot could exceed it. Video relay is chunked; large clips will take time.
8. Final release APK, signing, real SD storage permission, UI and 72-hour endurance tests are NOT verified here. The vendor/PLC safety response must be independently validated onsite before live forklift operation.
9. Previous license, WebRTC and PLC safety features beyond these media changes have NOT been newly certified. There is no browser live feed in this release.

## Recommended test procedure
- Restore the original AI assets (if using no-model source); build and sign APK.
- Use removable SD card with at least 2 GiB free. Confirm `/HESHAM_EVIDENCE/<tablet_id>/<YYYY-MM-DD>/{video,snapshot}` exists.
- Enable recording in tablet UI. Trigger a named test violation after at least 90 seconds of recording.
- Check immediate `UUID.jpg` snapshot and server evidence list. After 2-4 minutes check `UUID_violation.mp4` and playback (verify actual duration and event offset).
- Confirm archived clip remains while oldest `main_*.mp4` temporary segments disappear after about 10 minutes.
- Open remote Flutter/web Evidence page; select snapshot and video. Verify on-demand transfer and no PostgreSQL image/video binary stored.
- Repeat with all 4 channels, storage-pressure condition, offline/reconnect, sudden power loss and repeated violations.

## Validation here
- Existing backend V10.2 cache, V10 media privacy, V10.1 realtime, V8 and V7 regressions: PASS (isolated local tests).
- Backend Python compile, remote web JavaScript syntax: PASS.
- New EventClipMuxer Java was syntax-compiled against lightweight Android stubs; THIS IS NOT an Android APK build.
- Source/package validation only. Hardware-dependent features remain unverified.
