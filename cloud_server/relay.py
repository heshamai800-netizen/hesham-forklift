"""Short-lived relay state shared by the API workers.

Snapshots, on-demand evidence transfers, playback tickets and login throttles
must be visible to whichever worker receives the next request.

* REDIS_URL set   -> Redis / Render Key Value. Safe with any number of workers
                     and instances. Every key has a TTL.
* REDIS_URL unset -> this process's memory. Correct for ONE worker only.

No media is ever written to PostgreSQL by this module. Configure the Redis
instance without disk persistence if media must never reach a disk.
"""
from __future__ import annotations

import json
import os
import threading
import time

MAX_ACTIVE_TRANSFERS = 2          # per deployment: bounds relay RAM (2 x 48 MB)
TRANSFER_TTL = 20 * 60


class RelayError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class MemoryRelay:
    shared = False

    def __init__(self):
        self._lock = threading.RLock()
        self._blobs = {}      # key -> (expires, meta, bytes)
        self._xfer = {}       # (tid, mid) -> dict
        self._hits = {}       # key -> [monotonic]

    def _gc(self):
        now = time.monotonic()
        for k, v in list(self._blobs.items()):
            if v[0] <= now:
                self._blobs.pop(k, None)
        for k, v in list(self._xfer.items()):
            if now - v["touched"] > TRANSFER_TTL:
                self._xfer.pop(k, None)

    # blobs (snapshots, tickets)
    def put_blob(self, key, data: bytes, meta: dict, ttl: int):
        with self._lock:
            self._gc()
            self._blobs[key] = (time.monotonic() + ttl, dict(meta), bytes(data))
            # Bound memory even if many distinct keys arrive inside one TTL.
            while len(self._blobs) > 512:
                self._blobs.pop(next(iter(self._blobs)))

    def get_blob(self, key):
        with self._lock:
            self._gc()
            row = self._blobs.get(key)
            return (dict(row[1]), row[2]) if row else None

    # evidence transfers
    def begin(self, tid, mid, info: dict):
        with self._lock:
            self._gc()
            if (tid, mid) not in self._xfer and len(self._xfer) >= MAX_ACTIVE_TRANSFERS:
                raise RelayError(429, "Too many active transfers")
            self._xfer[(tid, mid)] = dict(info, data=bytearray(), next=0, ready=False,
                                          touched=time.monotonic())

    def append(self, tid, mid, index: int, raw: bytes) -> int:
        with self._lock:
            self._gc()
            row = self._xfer.get((tid, mid))
            if not row or row["ready"]:
                raise RelayError(404, "Transfer not active")
            if index != row["next"]:
                raise RelayError(409, "Unexpected chunk order")
            if len(row["data"]) + len(raw) > row["size"]:
                raise RelayError(413, "Payload exceeds requested size")
            row["data"].extend(raw)
            row["next"] += 1
            row["touched"] = time.monotonic()
            return row["next"]

    def status(self, tid, mid):
        with self._lock:
            self._gc()
            row = self._xfer.get((tid, mid))
            if not row:
                return None
            return {"kind": row["kind"], "size": row["size"], "sha256": row["sha256"],
                    "received": len(row["data"]), "ready": row["ready"]}

    def data(self, tid, mid):
        with self._lock:
            row = self._xfer.get((tid, mid))
            return bytes(row["data"]) if row else None

    def mark_ready(self, tid, mid):
        with self._lock:
            row = self._xfer.get((tid, mid))
            if row:
                row["ready"] = True
                row["touched"] = time.monotonic()

    def drop(self, tid, mid):
        with self._lock:
            self._xfer.pop((tid, mid), None)

    def transfers(self, tid):
        with self._lock:
            self._gc()
            return [(m, self.status(t, m)) for t, m in list(self._xfer) if t == tid]

    # sliding-window failure counters
    def failures(self, key, window=300) -> int:
        with self._lock:
            now = time.monotonic()
            rows = [t for t in self._hits.get(key, []) if now - t < window]
            if rows:
                self._hits[key] = rows
            else:
                self._hits.pop(key, None)
            return len(rows)

    def fail(self, key, window=300):
        with self._lock:
            self._hits.setdefault(key, []).append(time.monotonic())

    def clear(self, key):
        with self._lock:
            self._hits.pop(key, None)


class RedisRelay:
    shared = True

    def __init__(self, client, prefix="heshtab:"):
        self.r = client
        self.p = prefix

    def _k(self, *parts):
        return self.p + ":".join(str(x) for x in parts)

    def put_blob(self, key, data: bytes, meta: dict, ttl: int):
        name = self._k("blob", key)
        pipe = self.r.pipeline(transaction=True)
        pipe.delete(name)
        pipe.hset(name, mapping={"meta": json.dumps(meta), "data": bytes(data)})
        pipe.expire(name, int(ttl))
        pipe.execute()

    def get_blob(self, key):
        meta, data = self.r.hmget(self._k("blob", key), "meta", "data")
        if meta is None or data is None:
            return None
        return json.loads(meta), data

    def _active_key(self):
        return self._k("xfer-active")

    def _keys(self, tid, mid):
        return self._k("xfer", tid, mid), self._k("xfer-data", tid, mid)

    def begin(self, tid, mid, info: dict):
        from redis.exceptions import WatchError
        meta, data = self._keys(tid, mid)
        member = f"{tid}:{mid}"
        active = self._active_key()
        for _ in range(20):
            with self.r.pipeline() as pipe:
                try:
                    pipe.watch(active)
                    now = time.time()
                    live = [m for m in pipe.zrangebyscore(active, now, "+inf")]
                    if member.encode() not in live and len(live) >= MAX_ACTIVE_TRANSFERS:
                        raise RelayError(429, "Too many active transfers")
                    pipe.multi()
                    pipe.zremrangebyscore(active, "-inf", now)
                    pipe.delete(meta, data)
                    pipe.hset(meta, mapping={"kind": info["kind"], "size": info["size"],
                                             "sha256": info["sha256"], "next": 0, "ready": 0})
                    pipe.expire(meta, TRANSFER_TTL)
                    pipe.zadd(active, {member: now + TRANSFER_TTL})
                    pipe.expire(active, TRANSFER_TTL)
                    pipe.execute()
                    return
                except WatchError:
                    continue
        raise RelayError(503, "Relay busy, retry")

    def append(self, tid, mid, index: int, raw: bytes) -> int:
        from redis.exceptions import WatchError
        meta, data = self._keys(tid, mid)
        for _ in range(20):
            with self.r.pipeline() as pipe:
                try:
                    pipe.watch(meta)
                    size, nxt, ready = pipe.hmget(meta, "size", "next", "ready")
                    if size is None or int(ready):
                        raise RelayError(404, "Transfer not active")
                    if index != int(nxt):
                        raise RelayError(409, "Unexpected chunk order")
                    if pipe.strlen(data) + len(raw) > int(size):
                        raise RelayError(413, "Payload exceeds requested size")
                    pipe.multi()
                    pipe.append(data, raw)
                    pipe.hset(meta, "next", index + 1)
                    pipe.expire(data, TRANSFER_TTL)
                    pipe.expire(meta, TRANSFER_TTL)
                    pipe.zadd(self._active_key(), {f"{tid}:{mid}": time.time() + TRANSFER_TTL})
                    pipe.execute()
                    return index + 1
                except WatchError:
                    continue
        raise RelayError(503, "Relay busy, retry")

    def status(self, tid, mid):
        meta, data = self._keys(tid, mid)
        kind, size, sha, ready = self.r.hmget(meta, "kind", "size", "sha256", "ready")
        if kind is None:
            return None
        return {"kind": kind.decode(), "size": int(size), "sha256": sha.decode(),
                "received": self.r.strlen(data), "ready": bool(int(ready))}

    def data(self, tid, mid):
        return self.r.get(self._keys(tid, mid)[1])

    def mark_ready(self, tid, mid):
        meta, data = self._keys(tid, mid)
        if self.r.exists(meta):
            pipe = self.r.pipeline(transaction=True)
            pipe.hset(meta, "ready", 1)
            pipe.expire(meta, TRANSFER_TTL)
            pipe.expire(data, TRANSFER_TTL)
            pipe.execute()

    def drop(self, tid, mid):
        pipe = self.r.pipeline(transaction=True)
        pipe.delete(*self._keys(tid, mid))
        pipe.zrem(self._active_key(), f"{tid}:{mid}")
        pipe.execute()

    def transfers(self, tid):
        out = []
        for member in self.r.zrangebyscore(self._active_key(), time.time(), "+inf"):
            owner, mid = member.decode().split(":", 1)
            if owner != tid:
                continue
            state = self.status(tid, mid)
            if state:
                out.append((mid, state))
        return out

    def failures(self, key, window=300) -> int:
        name = self._k("fail", *key) if isinstance(key, tuple) else self._k("fail", key)
        self.r.zremrangebyscore(name, "-inf", time.time() - window)
        return self.r.zcard(name)

    def fail(self, key, window=300):
        name = self._k("fail", *key) if isinstance(key, tuple) else self._k("fail", key)
        now = time.time()
        pipe = self.r.pipeline(transaction=True)
        pipe.zadd(name, {f"{now}:{os.urandom(6).hex()}": now})
        pipe.expire(name, window)
        pipe.execute()

    def clear(self, key):
        name = self._k("fail", *key) if isinstance(key, tuple) else self._k("fail", key)
        self.r.delete(name)


def create_relay():
    url = os.getenv("REDIS_URL", "").strip()
    if url:
        import redis
        client = redis.Redis.from_url(url, socket_timeout=10, socket_connect_timeout=5,
                                      health_check_interval=30)
        client.ping()   # fail at startup, not on the first operator request
        return RedisRelay(client)
    workers = os.getenv("WEB_CONCURRENCY", "1").strip() or "1"
    if workers.isdigit() and int(workers) > 1:
        raise RuntimeError("WEB_CONCURRENCY>1 requires REDIS_URL: snapshot and evidence "
                           "relay state cannot be shared through process memory")
    return MemoryRelay()
