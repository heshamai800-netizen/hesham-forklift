# HESHTAB V11 — release notes (test candidate)

Yeh build **production-ready certified nahi hai**. APK aur Flutter APK build nahi hue, aur VT-7A, camera, PLC par kuch test nahi hua. Neeche wali checklist poori karne ke baad hi 24x7 use karein.

## Kya badla

| Item | V11 mein |
|---|---|
| Violation clip | Har camera ka pichhle 60s ka H.264 buffer RAM mein. Violation par 60s pehle + 60s baad ki MP4 SD card par. Same camera ke lagataar events ek clip mein judte hain (max 180s). |
| Continuous recording | Band. SD card par pehle se padi purani files delete nahi ki gayi. |
| Fail-safe | Camera frame 3s tak na aaye ya AI result ruk jaaye: PLC heartbeat rukta hai aur us channel ka coil ON hota hai. |
| Live video | 4 camera WebRTC: browser ("Live Video" tab) aur Flutter app. Camera select, quality, solo view, snapshot, stop. |
| License clock | Server time + monotonic uptime. Tablet ki date peeche karne se expiry aage nahi badhti. |
| Multi-worker | `REDIS_URL` set karne par snapshot, evidence transfer, view ticket aur login limit sab workers mein share hote hain. |

Chhote fixes: violation video list mein aata hi nahi tha (file naam mismatch); web registration form ka ID pattern browser mein kaam nahi kar raha tha; Flutter `widget_test.dart` galat package import karta tha; Flutter mein access code 12 characters maangta tha jabki screen aur server 6 kehte hain.

## Deploy order

1. **Backend** pehle. `live_sessions` table apne aap banti hai. `redis` naya dependency hai.
2. **Tablet APK** (version 11, code 44). Naya dependency `io.getstream:stream-webrtc-android:1.3.8`. Gradle agar AAR metadata / compileSdk error de to woh error bhejein.
3. **Flutter app**: `build_apk.bat`. Naya dependency `flutter_webrtc ^1.8.0` (Android compileSdk 36 chahiye ho sakta hai).

## Environment variables (Render)

- `REDIS_URL` — sirf ek worker/instance ho to zaroori nahi. Ek se zyada ho to zaroori (`WEB_CONCURRENCY>1` bina Redis ke server start nahi hoga; multiple instances ko server khud detect nahi kar sakta). Render Key Value use karein, persistence off. Video 48 MB tak hota hai, isliye free 25 MB plan kaafi nahi.
- `TURN_URLS` + `TURN_SECRET` (ya `TURN_USERNAME`, `TURN_PASSWORD`) — mobile data par live video ke liye aam taur par TURN server chahiye. Render khud TURN nahi deta; coturn server ya TURN service lagani hogi. Bina TURN ke same Wi-Fi par chalega, alag networks par fail ho sakta hai.
- `STUN_URLS` — optional.

## Dhyan dene wali limitations

- Boot ke turant baad ya camera tootne par clip 60s se chhota hoga (`pre_ms`, `post_ms`, `truncated` tablet ke evidence index mein likhe jaate hain).
- Achanak power cut mein jo clip ban rahi thi woh chali jaati hai. End Shift / shutdown par jitna bana hai utna save hota hai.
- Clip mein audio nahi hai. 1280x720, 15 fps, lagbhag 1.5 Mbps.
- 48 MB se badi clip remote par nahi dikhti / transfer nahi hoti (180s wali clip lagbhag 34 MB honi chahiye; device par confirm karein). SD card par rehti hai.
- RAM buffer lagbhag 50 MB leta hai (`largeHeap` on kiya gaya hai).
- Fail-safe tab bhi lagta hai jab camera screen band ho (login, checklist, settings screen upar). Yaani PLC output enabled hai to login se pehle coils ON rahenge. Yeh jaan-boojh kar hai; PLC Settings mein dono behaviour alag-alag band kiye ja sakte hain.
- Heartbeat default OFF hi hai (pehle jaisa). Fail-safe heartbeat rokna tabhi kaam karta hai jab heartbeat enable ho aur PLC ladder mein watchdog ho.
- License clock: tablet band rehte hue bitaya time offline maapa nahi ja sakta. Server se judte hi theek ho jaata hai.
- Live view ke liye tablet par camera screen chalni chahiye. Max 2 viewers, session 15 minute.

## Physical validation checklist (aapko karni hai)

PLC output ko pehle test lamp / isolated setup par jodein, forklift par nahi.

1. [ ] Clip ka rang aur picture sahi (hari lines ya tedhi picture = vendor frame layout alag hai, bata dein).
2. [ ] Har camera par violation karein: clip sahi camera ki, ~60s pehle aur ~60s baad.
3. [ ] 10 minute bina violation: SD card par koi nayi video nahi.
4. [ ] Camera cable nikaalein: ~3s mein coil ON, heartbeat band; wapas lagane par ~3s baad clear.
5. [ ] Global AI off / app force-stop: PLC fault state mein jaaye.
6. [ ] USB-RS485 nikaalein aur tablet power off karein: PLC ka apna watchdog trip kare.
7. [ ] Tablet date 1 mahina peeche karein (online aur offline, reboot ke saath): license aage na badhe.
8. [ ] Live view: browser aur phone, Wi-Fi aur mobile data dono par; AI + 4 clip + live ek saath 8 ghante chalakar garmi, RAM, FPS dekhein. Hardware video encoder ki limit device par hi pata chalegi.
9. [ ] 24 ghante soak test.

## Yahan kya test hua

- Backend: saare test scripts, do alag server process + asli Redis, WebRTC signalling.
- Browser live view: asli Chrome mein, nakli tablet se 4 test video.
- Tablet: clip/fail-safe/clock/frame-convert logic ke 10 unit tests; naye Android code ka stubs ke saath compile (poora APK nahi).
- Flutter: `dart analyze lib` saaf (APK build aur widget test nahi chale).

Tablet ke 3 purane static test failures pehle jaise hain: AI model files zip mein nahi hain, aur `DmsEngine.java`, `FourCamAiController.java` ke baseline hashes pehle se match nahi karte the. `tests/test_remote_fleet_regression.py` ki ek line badli hai (continuous recorder hataane ki wajah se), aur `test_v5_features.py` se ek hataye gaye variable ka reference nikala hai.
