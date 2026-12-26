"""WebRTC signalling for on-demand four-camera live view.

Only session descriptions pass through this service; video flows peer-to-peer
(or through the configured TURN server) and is never received or stored here.
Sessions live in the database so any worker can serve either side.

Non-trickle ICE: each side gathers candidates first and sends one SDP.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import List, Literal, Optional

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, select

KEEPALIVE_TTL = 30          # viewer silent this long -> tablet stops sending
MAX_SESSION = 15 * 60       # hard cap protects the tablet's data plan and CPU
MAX_VIEWERS_PER_TABLET = 2
MAX_SDP = 40000


def _cameras(value):
    if not value or len(value) > 4 or any(c not in (1, 2, 3, 4) for c in value):
        raise ValueError("cameras must be a non-empty subset of 1..4")
    return sorted(set(value))


def _sdp(value):
    if not value.startswith("v=0") or "\x00" in value or "m=video" not in value:
        raise ValueError("Invalid video session description")
    return value


class LiveOffer(BaseModel):
    sdp: str = Field(min_length=10, max_length=MAX_SDP)
    cameras: List[int] = Field(default_factory=lambda: [1, 2, 3, 4])
    quality: Literal["low", "medium", "high"] = "low"
    _v_sdp = field_validator("sdp")(_sdp)
    _v_cam = field_validator("cameras")(_cameras)


class LiveControl(BaseModel):
    cameras: Optional[List[int]] = None
    quality: Optional[Literal["low", "medium", "high"]] = None

    @field_validator("cameras")
    @classmethod
    def check(cls, value):
        return None if value is None else _cameras(value)


class LiveAnswer(BaseModel):
    sdp: str = Field(default="", max_length=MAX_SDP)
    error: str = Field(default="", max_length=160)


def ice_servers(username_hint: str):
    """STUN always; TURN when configured. Carrier NAT usually requires TURN."""
    def split(name, default=""):
        return [u.strip() for u in os.getenv(name, default).split(",") if u.strip()]

    servers = []
    stun = split("STUN_URLS", "stun:stun.l.google.com:19302")
    if stun:
        servers.append({"urls": stun})
    turn = split("TURN_URLS")
    if turn:
        secret = os.getenv("TURN_SECRET", "")
        if secret:   # coturn "use-auth-secret": short-lived credentials
            user = f"{int(time.time()) + MAX_SESSION + 60}:{username_hint}"
            password = base64.b64encode(
                hmac.new(secret.encode(), user.encode(), hashlib.sha1).digest()).decode()
        else:
            user = os.getenv("TURN_USERNAME", "")
            password = os.getenv("TURN_PASSWORD", "")
        if user and password:
            servers.append({"urls": turn, "username": user, "credential": password})
    return servers


def register(app, *, Base, session, device_guard, remote_guard, now, audit):
    class LiveSession(Base):
        __tablename__ = "live_sessions"
        id = Column(String(32), primary_key=True)
        tablet_id = Column(String(4), ForeignKey("tablets.id"), nullable=False, index=True)
        account_id = Column(Integer, nullable=False)
        offer = Column(Text, nullable=False)
        answer = Column(Text, nullable=False, default="")
        error = Column(String(160), nullable=False, default="")
        cameras = Column(String(16), nullable=False)
        quality = Column(String(8), nullable=False, default="low")
        created_at = Column(DateTime(timezone=True), nullable=False)
        seen_at = Column(DateTime(timezone=True), nullable=False)

    def aware(d):
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)

    def alive(row):
        t = now()
        return ((t - aware(row.seen_at)).total_seconds() < KEEPALIVE_TTL
                and (t - aware(row.created_at)).total_seconds() < MAX_SESSION)

    def purge(db, tid):
        rows = db.scalars(select(LiveSession).where(LiveSession.tablet_id == tid)).all()
        live = []
        for row in rows:
            if alive(row):
                live.append(row)
            else:
                db.delete(row)
        db.flush()
        return sorted(live, key=lambda r: aware(r.created_at))

    def owned(db, tid, session_id, account_id=None):
        row = db.get(LiveSession, session_id)
        if (not row or row.tablet_id != tid or not alive(row)
                or (account_id is not None and row.account_id != account_id)):
            raise HTTPException(404, "Live session ended")
        return row

    @app.get("/api/v1/remote/webrtc/config")
    def remote_ice(ctx=Depends(remote_guard)):
        servers = ice_servers("viewer-" + ctx[0])
        return {"ice_servers": servers,
                "turn_configured": any("credential" in s for s in servers),
                "keepalive_seconds": 8, "max_session_seconds": MAX_SESSION}

    @app.post("/api/v1/remote/webrtc/sessions")
    def remote_start(body: LiveOffer, ctx=Depends(remote_guard), db=Depends(session)):
        tid = ctx[0]
        if len(purge(db, tid)) >= MAX_VIEWERS_PER_TABLET:
            raise HTTPException(429, "Live view is already open on the maximum number of screens")
        t = now()
        row = LiveSession(id=secrets.token_hex(16), tablet_id=tid, account_id=ctx[1].id,
                          offer=body.sdp, answer="", error="",
                          cameras=",".join(map(str, body.cameras)), quality=body.quality,
                          created_at=t, seen_at=t)
        db.add(row)
        audit(db, tid, "REMOTE_LIVE_VIEW_START", f"{ctx[1].username} cameras {row.cameras}")
        db.flush()
        return {"session_id": row.id}

    @app.get("/api/v1/remote/webrtc/sessions/{session_id}")
    def remote_poll(session_id: str, ctx=Depends(remote_guard), db=Depends(session)):
        """Also the viewer keepalive."""
        row = owned(db, ctx[0], session_id, ctx[1].id)
        row.seen_at = now()
        state = "failed" if row.error else "answered" if row.answer else "waiting"
        return {"state": state, "sdp": row.answer, "error": row.error,
                "cameras": [int(x) for x in row.cameras.split(",")], "quality": row.quality}

    @app.patch("/api/v1/remote/webrtc/sessions/{session_id}")
    def remote_control(session_id: str, body: LiveControl, ctx=Depends(remote_guard),
                       db=Depends(session)):
        row = owned(db, ctx[0], session_id, ctx[1].id)
        if body.cameras is not None:
            row.cameras = ",".join(map(str, body.cameras))
        if body.quality is not None:
            row.quality = body.quality
        row.seen_at = now()
        return {"ok": True}

    @app.delete("/api/v1/remote/webrtc/sessions/{session_id}")
    def remote_stop(session_id: str, ctx=Depends(remote_guard), db=Depends(session)):
        row = db.get(LiveSession, session_id)
        if row and row.tablet_id == ctx[0] and row.account_id == ctx[1].id:
            db.delete(row)
        return {"ok": True}

    @app.get("/api/v1/device/webrtc/sessions")
    def device_sessions(tid=Depends(device_guard), db=Depends(session)):
        rows = purge(db, tid)
        return {"ice_servers": ice_servers("tablet-" + tid) if rows else [],
                "sessions": [{"id": r.id,
                              # offer is only needed until it has been answered
                              "offer": "" if (r.answer or r.error) else r.offer,
                              "cameras": [int(x) for x in r.cameras.split(",")],
                              "quality": r.quality} for r in rows]}

    @app.post("/api/v1/device/webrtc/sessions/{session_id}/answer")
    def device_answer(session_id: str, body: LiveAnswer, tid=Depends(device_guard),
                      db=Depends(session)):
        row = owned(db, tid, session_id)
        if body.error:
            row.error = body.error
        else:
            try:
                row.answer = _sdp(body.sdp)
            except ValueError as ex:
                raise HTTPException(422, str(ex))
        return {"ok": True}

    return LiveSession
