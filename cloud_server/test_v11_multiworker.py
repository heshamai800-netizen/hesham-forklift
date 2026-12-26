"""Two real API processes sharing one database and one Redis.

Every relay step is deliberately sent to the *other* process.
Needs a redis-server binary on PATH; skipped (exit 0, says SKIP) without it.
"""
import base64, hashlib, os, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path
import httpx

HERE = Path(__file__).parent


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(url):
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError("server did not start: " + url)


def check():
    if not shutil.which("redis-server"):
        print("SKIP: redis-server not installed; multi-worker relay NOT verified")
        return
    tmp = Path(tempfile.mkdtemp())
    rport, p1, p2 = port(), port(), port()
    env = dict(os.environ, DATABASE_URL="sqlite:///" + str(tmp / "m.db"),
               SUPERADMIN_TOKEN="root_" + "r" * 48, LICENSE_KEY_PEPPER="pepper_" + "p" * 48,
               REDIS_URL=f"redis://127.0.0.1:{rport}/0", PYTHONDONTWRITEBYTECODE="1")
    env.pop("RENDER", None)
    env.pop("RENDER_SERVICE_ID", None)
    procs = [subprocess.Popen(["redis-server", "--port", str(rport), "--save", "",
                               "--appendonly", "no", "--dir", str(tmp)],
                              stdout=subprocess.DEVNULL)]
    try:
        time.sleep(0.7)
        for p in (p1, p2):
            procs.append(subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "server:app", "--port", str(p), "--log-level", "warning"],
                cwd=HERE, env=env))
            wait(f"http://127.0.0.1:{p}")
        A, B = (httpx.Client(base_url=f"http://127.0.0.1:{p}", timeout=20) for p in (p1, p2))

        def rq(c, method, url, expect=200, **kw):
            r = c.request(method, url, **kw)
            assert r.status_code == expect, (url, r.status_code, r.text[:300])
            return r.json() if r.headers.get("content-type", "").startswith("application/json") else r

        root = {"Authorization": "Bearer " + env["SUPERADMIN_TOKEN"]}
        tid = rq(A, "POST", "/api/v1/superadmin/tablets", headers=root, json={"name": "multi"})["tablet_id"]
        rq(B, "POST", f"/api/v1/superadmin/tablets/{tid}/users", headers=root,
           json={"username": "admin", "password": "SafetyPass123", "role": "admin"})
        key = rq(A, "POST", f"/api/v1/superadmin/tablets/{tid}/license", headers=root, json={"days": 30})["license_key"]
        act = rq(B, "POST", "/api/v1/device/activate",
                 json={"tablet_id": tid, "license_key": key, "device_fingerprint": "device-0001"})
        assert abs(act["server_time_ms"] / 1000 - time.time()) < 30
        dev = {"Authorization": "Bearer " + act["device_token"]}
        adm = {"Authorization": "Bearer " + rq(A, "POST", "/api/v1/remote/login",
               json={"tablet_id": tid, "username": "admin", "password": "SafetyPass123"})["session_token"]}

        # snapshot uploaded to A, viewed on B
        jpg = b"\xff\xd8\xff" + os.urandom(200) + b"\xff\xd9"
        rq(A, "POST", "/api/v1/device/snapshot", headers=dev,
           json={"camera": 2, "jpeg_base64": base64.b64encode(jpg).decode()})
        got = rq(B, "GET", "/api/v1/remote/snapshot/2", headers=adm)
        assert base64.b64decode(got["jpeg_base64"]) == jpg

        # evidence chunks alternate between processes
        video = os.urandom(150_000)
        mid = "a" * 32 + "v"
        rq(A, "POST", "/api/v1/device/evidence/catalog", headers=dev, json={"items": [
            {"id": mid, "kind": "video", "camera": 1, "timestamp_ms": 1766575000000,
             "size": len(video), "event": "AHD1_HUMAN"}]})
        rq(B, "POST", f"/api/v1/device/evidence/{mid}/begin", headers=dev,
           json={"kind": "video", "size": len(video), "sha256": hashlib.sha256(video).hexdigest()})
        for i in range(0, len(video) // 32768 + 1):
            rq((A, B)[i % 2], "POST", f"/api/v1/device/evidence/{mid}/chunk", headers=dev,
               json={"index": i, "data": base64.b64encode(video[i * 32768:(i + 1) * 32768]).decode()})
        rq(A, "POST", f"/api/v1/device/evidence/{mid}/chunk", headers=dev, expect=409,
           json={"index": 0, "data": "AAAA"})
        rq(A, "POST", f"/api/v1/device/evidence/{mid}/complete", headers=dev)
        assert rq(B, "GET", f"/api/v1/remote/evidence/{mid}/status", headers=adm)["state"] == "ready"
        ticket = rq(A, "POST", f"/api/v1/remote/evidence/{mid}/view-ticket", headers=adm, json={"kind": "video"})["url"]
        assert B.get(ticket).content == video
        part = B.get(ticket, headers={"Range": "bytes=10-19"})
        assert part.status_code == 206 and part.content == video[10:20]

        # login throttle counts across processes
        bad = {"tablet_id": tid, "username": "admin", "password": "wrong"}
        for i in range(6):
            rq((A, B)[i % 2], "POST", "/api/v1/remote/login", json=bad, expect=401)
        rq(A, "POST", "/api/v1/remote/login", json=bad, expect=429)
        rq(B, "POST", "/api/v1/remote/login", json=bad, expect=429)
        print("PASS V11 multi-worker: snapshot, chunked evidence, ticket playback, ranges, throttle across 2 processes")
    finally:
        for p in reversed(procs):
            p.terminate()
        for p in procs:
            p.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    check()
