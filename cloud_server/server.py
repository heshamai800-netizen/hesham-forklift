"""HESHAM tablet cloud control - device-scoped, deny-by-default API.
The local Android AHD / DMS / PLC safety loop does NOT depend on server uptime.
"""
from __future__ import annotations
import os, hmac, hashlib, secrets, datetime as dt, json, re, time, base64, binascii, threading, asyncio
from typing import Optional, Literal
from cryptography.fernet import Fernet
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Boolean, ForeignKey, UniqueConstraint, Text, LargeBinary, Float, select, func, Index
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session, defer

# Local development may use SQLite. Render production MUST have a persistent
# PostgreSQL database, otherwise redeploys silently erase credentials/licenses.
_RAW_DB = os.getenv("DATABASE_URL", "").strip()
_IS_RENDER = bool(os.getenv("RENDER") or os.getenv("RENDER_SERVICE_ID"))
if _IS_RENDER and not _RAW_DB:
    raise RuntimeError("DATABASE_URL is required on Render; refusing ephemeral SQLite storage")
if _IS_RENDER and not (_RAW_DB.startswith("postgres://") or _RAW_DB.startswith("postgresql://") or _RAW_DB.startswith("postgresql+psycopg://")):
    raise RuntimeError("Render DATABASE_URL must point to persistent PostgreSQL")
DB = _RAW_DB or "sqlite:///./hesham_cloud.sqlite3"
if DB.startswith("postgres://"):
    DB = "postgresql+psycopg://" + DB[len("postgres://"):]
elif DB.startswith("postgresql://"):
    DB = "postgresql+psycopg://" + DB[len("postgresql://"):]
kwargs = ({"connect_args": {"check_same_thread": False}}
          if DB.startswith("sqlite:") else
          {"pool_pre_ping": True, "pool_recycle": 1800, "pool_timeout": 30})
engine = create_engine(DB, **kwargs)
SessionLocal=sessionmaker(engine,expire_on_commit=False)
SUPER=os.getenv("SUPERADMIN_TOKEN","")
PEPPER=os.getenv("LICENSE_KEY_PEPPER","")
if len(SUPER)<32 or len(PEPPER)<32 or SUPER==PEPPER:
    raise RuntimeError("Set strong distinct SUPERADMIN_TOKEN and LICENSE_KEY_PEPPER environment values (32+ characters each)")

class Base(DeclarativeBase):pass
class Tablet(Base):
 __tablename__="tablets"
 id=Column(String(4),primary_key=True)
 name=Column(String(120),default="",nullable=False)
 device_fingerprint=Column(String(128),nullable=True,unique=True)
 license_digest=Column(String(64),nullable=True)
 expires_at=Column(DateTime(timezone=True),nullable=True)
 revoked=Column(Boolean,default=False,nullable=False)
 device_session_digest=Column(String(64),nullable=True)
 device_session_until=Column(DateTime(timezone=True),nullable=True)
 config_version=Column(Integer,default=1,nullable=False)
 config_json=Column(Text,default="{}",nullable=False)
class Account(Base):
 __tablename__="accounts"
 id=Column(Integer,primary_key=True)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False,index=True)
 username=Column(String(64),nullable=False)
 pass_salt=Column(String(64),nullable=False)
 pass_hash=Column(String(64),nullable=False)
 role=Column(String(12),nullable=False)
 forklift=Column(String(80),nullable=False,default="")
 enabled=Column(Boolean,nullable=False,default=True)
 __table_args__=(UniqueConstraint("tablet_id","username",name="uq_account_tablet_username"),)
class LoginToken(Base):
 __tablename__="logins"
 id=Column(Integer,primary_key=True)
 token_digest=Column(String(64),unique=True,nullable=False)
 tablet_id=Column(String(4),nullable=False)
 account_id=Column(Integer,ForeignKey("accounts.id"),nullable=False)
 expires_at=Column(DateTime(timezone=True),nullable=False)
class CheckItem(Base):
 __tablename__="checklist_items"
 id=Column(Integer,primary_key=True)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False,index=True)
 label=Column(String(120),nullable=False)
 enabled=Column(Boolean,default=True,nullable=False)
 __table_args__=(UniqueConstraint("tablet_id","label",name="uq_tablet_check_label"),)

class DevicePresence(Base):
 __tablename__="device_presence"
 tablet_id=Column(String(4),ForeignKey("tablets.id"),primary_key=True)
 seen_at=Column(DateTime(timezone=True),nullable=False)
 driver_id=Column(String(64),nullable=False,default="")
 shift_id=Column(String(64),nullable=False,default="")
 speed_kmh=Column(String(24),nullable=False,default="")
 location=Column(String(120),nullable=False,default="")
 plc_status=Column(String(160),nullable=False,default="")


class FleetOwner(Base):
 __tablename__="fleet_owners"
 id=Column(Integer,primary_key=True)
 username=Column(String(64),unique=True,nullable=False)
 pass_salt=Column(String(64),nullable=False)
 pass_hash=Column(String(64),nullable=False)
class FleetLink(Base):
 __tablename__="fleet_links"
 id=Column(Integer,primary_key=True)
 owner_id=Column(Integer,ForeignKey("fleet_owners.id"),nullable=False)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False)
 admin_account_id=Column(Integer,ForeignKey("accounts.id"),nullable=False)
 __table_args__=(UniqueConstraint("owner_id","tablet_id",name="uq_fleet_owner_tablet"),)
class FleetSession(Base):
 __tablename__="fleet_sessions"
 id=Column(Integer,primary_key=True)
 owner_id=Column(Integer,ForeignKey("fleet_owners.id"),nullable=False)
 token_digest=Column(String(64),unique=True,nullable=False)
 expires_at=Column(DateTime(timezone=True),nullable=False)
class DriverSpeedSample(Base):
 __tablename__="driver_speed_samples"
 id=Column(Integer,primary_key=True)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False,index=True)
 driver_id=Column(String(64),nullable=False)
 shift_id=Column(String(64),nullable=False)
 speed_kmh=Column(Float,nullable=False)
 seen_at=Column(DateTime(timezone=True),nullable=False)

class DriverShiftMap(Base):
 __tablename__="driver_shift_map"
 id=Column(Integer,primary_key=True)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False,index=True)
 shift_id=Column(String(64),nullable=False)
 driver_id=Column(String(64),nullable=False)
 last_seen=Column(DateTime(timezone=True),nullable=False)
 __table_args__=(UniqueConstraint("tablet_id","shift_id",name="uq_driver_shift"),)

class AuthorizedContact(Base):
 __tablename__="authorized_contacts"
 id=Column(Integer,primary_key=True)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False,index=True)
 slot=Column(Integer,nullable=False)
 display_name=Column(String(80),nullable=False)
 phone_ciphertext=Column(Text,nullable=False)
 __table_args__=(UniqueConstraint("tablet_id","slot",name="uq_contact_tablet_slot"),)

CONTACT_CIPHER=Fernet(base64.urlsafe_b64encode(hmac.new(PEPPER.encode(),b"HESHAM-CONTACTS-V1",hashlib.sha256).digest()))

class EvidenceMetadata(Base):
 __tablename__="evidence_metadata"
 media_id=Column(String(33),primary_key=True)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False,index=True)
 kind=Column(String(12),nullable=False)
 camera=Column(Integer,nullable=False)
 timestamp_ms=Column(String(20),nullable=False)
 size_bytes=Column(Integer,nullable=False)
 event=Column(String(80),nullable=False)
 last_synced=Column(DateTime(timezone=True),nullable=False)

class LatestSnapshot(Base):
 __tablename__="latest_snapshots"
 id=Column(Integer,primary_key=True)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False,index=True)
 camera=Column(Integer,nullable=False)
 frame=Column(LargeBinary,nullable=False)
 captured_at=Column(DateTime(timezone=True),nullable=False)
 __table_args__=(UniqueConstraint("tablet_id","camera",name="uq_snapshot_camera"),)

class ViolationSnapshot(Base):
 __tablename__="violation_snapshots"
 media_id=Column(String(32),primary_key=True)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False,index=True)
 camera=Column(Integer,nullable=False)
 event=Column(String(80),nullable=False)
 driver_id=Column(String(64),nullable=False,default="")
 shift_id=Column(String(64),nullable=False,default="")
 frame=Column(LargeBinary,nullable=False)
 captured_at=Column(DateTime(timezone=True),nullable=False,index=True)

class DeviceCommand(Base):
 __tablename__="device_commands"
 id=Column(Integer,primary_key=True)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False,index=True)
 action=Column(String(40),nullable=False)
 args_json=Column(Text,nullable=False,default="{}")
 created_at=Column(DateTime(timezone=True),nullable=False)
 status=Column(String(20),nullable=False,default="pending")
 result=Column(String(240),nullable=False,default="")
 completed_at=Column(DateTime(timezone=True),nullable=True)

class Event(Base):
 __tablename__="events"
 id=Column(Integer,primary_key=True)
 tablet_id=Column(String(4),ForeignKey("tablets.id"),nullable=False,index=True)
 event_uid=Column(String(64),nullable=False)
 kind=Column(String(80),nullable=False)
 detail=Column(String(512),nullable=False)
 shift_id=Column(String(64),nullable=False,default="")
 created_at=Column(DateTime(timezone=True),nullable=False)
 __table_args__=(UniqueConstraint("tablet_id","event_uid",name="uq_tablet_event_uid"),)

# Additive indexes: existing installations need explicit checkfirst creation.
PERF_INDEXES = [
 Index("ix_perf_event_tablet_id", Event.tablet_id, Event.id),
 Index("ix_perf_event_tablet_time", Event.tablet_id, Event.created_at),
 Index("ix_perf_event_tablet_kind_time", Event.tablet_id, Event.kind, Event.created_at),
 Index("ix_perf_speed_tablet_time", DriverSpeedSample.tablet_id, DriverSpeedSample.seen_at),
 Index("ix_perf_photo_tablet_time", ViolationSnapshot.tablet_id, ViolationSnapshot.captured_at),
 Index("ix_perf_command_tablet_id", DeviceCommand.tablet_id, DeviceCommand.id),
 Index("ix_perf_command_tablet_status", DeviceCommand.tablet_id, DeviceCommand.status),
 Index("ix_perf_evidence_tablet_time", EvidenceMetadata.tablet_id, EvidenceMetadata.timestamp_ms),
 Index("ix_perf_fleet_tablet", FleetLink.tablet_id),
]
@asynccontextmanager
async def lifespan(app):
 Base.metadata.create_all(engine)
 for index in PERF_INDEXES:
  index.create(engine, checkfirst=True)
 yield
app=FastAPI(title="HESHAM VT-7A Cloud Control",version="1.0",lifespan=lifespan)
def now():return dt.datetime.now(dt.timezone.utc)
def safe_ts(ts):
 if ts is None:return now()
 t=dt.datetime.fromtimestamp(ts/1000,dt.timezone.utc)
 if abs((now()-t).total_seconds())>365*86400:return now()
 return t
def iso(d):
 if not d:return None
 if d.tzinfo is None:d=d.replace(tzinfo=dt.timezone.utc)
 return d.isoformat()
def digest(s):return hmac.new(PEPPER.encode(),s.encode(),hashlib.sha256).hexdigest()
def constant(a,b):return hmac.compare_digest(str(a),str(b))
def pw_hash(password,salt):return hashlib.pbkdf2_hmac("sha256",password.encode("utf8"),bytes.fromhex(salt),250000).hex()
def verify_pw(pw,a):return constant(pw_hash(pw,a.pass_salt),a.pass_hash)
def valid_tablet(id):return bool(re.fullmatch("[0-9]{4}",id or "")) and id!="0000"
LICENSE_GRACE=dt.timedelta(days=3)
def check_tablet(t, allow_grace=True):
 if not t:raise HTTPException(404,"Tablet not found")
 if t.revoked or not t.expires_at or t.expires_at.replace(tzinfo=dt.timezone.utc)+(LICENSE_GRACE if allow_grace else dt.timedelta())<=now():
  raise HTTPException(403,"License expired, unissued, or revoked")
def session():
 with SessionLocal() as s:
  try:
   yield s
   s.commit()
  except:
   s.rollback()
   raise
def get_bearer(authorization: str=Header(default="")):
 if not authorization.startswith("Bearer "):raise HTTPException(401,"Authorization bearer required")
 return authorization[7:]
def root_guard(auth:str=Depends(get_bearer)):
 if not constant(auth,SUPER):raise HTTPException(401,"Superadmin authentication failed")
 return True
def device_guard(auth:str=Depends(get_bearer),db:Session=Depends(session)):
 # Credential format HSD.<tabletId>.<opaque>. Exact token never stored in database.
 parts=auth.split(".")
 if len(parts)!=3 or parts[0]!="HSD" or not valid_tablet(parts[1]):raise HTTPException(401,"Invalid device token")
 t=db.get(Tablet,parts[1]);check_tablet(t)
 if not t.device_session_digest or not constant(digest(auth),t.device_session_digest):
  raise HTTPException(401,"Device token revoked or invalid")
 if not t.device_session_until or t.device_session_until.replace(tzinfo=dt.timezone.utc)+LICENSE_GRACE<=now():
  raise HTTPException(401,"Device token expired; activate again")
 return t.id
def account_guard(auth:str=Depends(get_bearer),db:Session=Depends(session)):
 parts=auth.split(".")
 if len(parts)!=3 or parts[0]!="HSU" or not valid_tablet(parts[1]):raise HTTPException(401,"Invalid user token")
 tok=db.scalar(select(LoginToken).where(LoginToken.token_digest==digest(auth)))
 if not tok or tok.tablet_id!=parts[1] or tok.expires_at.replace(tzinfo=dt.timezone.utc)<now():
  raise HTTPException(401,"Session expired or invalid")
 t=db.get(Tablet,tok.tablet_id);check_tablet(t)
 a=db.get(Account,tok.account_id)
 if not a or a.tablet_id!=t.id or not a.enabled:raise HTTPException(401,"User disabled or removed")
 return (t.id,a)
def admin_guard(auth_ctx=Depends(account_guard)):
 t,a=auth_ctx
 if a.role!="admin":raise HTTPException(403,"Admin role required")
 return auth_ctx

class TabletCreate(BaseModel):
 name:str=Field(default="",max_length=120)
class LicenseGenerate(BaseModel):
 days:int=Field(ge=1,le=3650)
class UserCreate(BaseModel):
 username:str=Field(min_length=2,max_length=64,pattern=r"^[A-Za-z0-9_.-]+$")
 password:str=Field(min_length=6,max_length=128)
 role:Literal["admin","driver"]="driver"
 forklift:str=Field(default="",max_length=80)
class Activation(BaseModel):
 tablet_id:str=Field(min_length=4,max_length=4)
 license_key:str=Field(min_length=24,max_length=160)
 device_fingerprint:str=Field(min_length=8,max_length=128,pattern=r"^[A-Za-z0-9_.:-]+$")
class Login(BaseModel):
 username:str
 password:str
class Enable(BaseModel):
 enabled:bool
class Config(BaseModel):
 settings:dict
 version:int=Field(ge=1)
class InEvent(BaseModel):
 event_uid:str=Field(min_length=10,max_length=64,pattern=r"^[A-Za-z0-9_-]+$")
 kind:str=Field(min_length=1,max_length=80)
 detail:str=Field(default="",max_length=512)
 shift_id:str=Field(default="",max_length=64)
 timestamp_ms:Optional[int]=None

def user_json(a):return {"username":a.username,"role":a.role,"forklift":a.forklift,"enabled":a.enabled}
def create_user(db,tid,u):
 name=u.username.strip()
 if db.scalar(select(Account).where(Account.tablet_id==tid,Account.username==name)):
  raise HTTPException(409,"Username already exists on this tablet")
 salt=secrets.token_hex(16)
 a=Account(tablet_id=tid,username=name,pass_salt=salt,pass_hash=pw_hash(u.password,salt),
           role=u.role,forklift=u.forklift.strip(),enabled=True)
 db.add(a);db.flush()
 return a
@app.get("/healthz")
def health():return {"ok":True,"service":"hesham-tablet-cloud"}
@app.post("/api/v1/superadmin/tablets")
def create_tablet(payload:TabletCreate,db:Session=Depends(session),_=Depends(root_guard)):
 with db.begin_nested():
  # Single sequence table ID allocation serialized by PostgreSQL advisory lock.
  if engine.dialect.name=="postgresql":db.execute(__import__("sqlalchemy").text("SELECT pg_advisory_xact_lock(8712345)"))
  used=set(db.scalars(select(Tablet.id)).all())
  tid=next((f"{n:04d}" for n in range(1,10000) if f"{n:04d}" not in used),None)
  if not tid:raise HTTPException(409,"All four-digit Tablet IDs allocated")
  db.add(Tablet(id=tid,name=payload.name))
  # Persist the parent row before checklist children: required for FK integrity
  # on PostgreSQL even if SQLAlchemy has not mapped ORM relationships.
  db.flush()
  for label in ["Tyres and wheels","Forks and mast","Hydraulic leakage","Brakes","Steering",
                "Horn","Warning lights","Seat belt","Reverse alarm","Battery / fuel"]:
   db.add(CheckItem(tablet_id=tid,label=label,enabled=True))
 return {"tablet_id":tid,"name":payload.name}
@app.get("/api/v1/superadmin/tablets")
def tablets(db:Session=Depends(session),_=Depends(root_guard)):
 return {"tablets":[{"tablet_id":t.id,"name":t.name,"device_bound":bool(t.device_fingerprint),
                     "expires_at":iso(t.expires_at),"revoked":t.revoked}
                    for t in db.scalars(select(Tablet).order_by(Tablet.id)).all()]}
@app.post("/api/v1/superadmin/tablets/{tablet_id}/license")
def generate_license(tablet_id:str,payload:LicenseGenerate,db:Session=Depends(session),_=Depends(root_guard)):
 with db.begin_nested():
  t=db.get(Tablet,tablet_id)
  if not t:raise HTTPException(404,"Tablet ID unknown")
  key="HS3R-"+secrets.token_urlsafe(32)
  t.license_digest=digest(key)
  t.expires_at=now()+dt.timedelta(days=payload.days)
  t.revoked=False
  t.device_session_digest=None
  t.device_session_until=None
  db.query(LoginToken).filter(LoginToken.tablet_id==tablet_id).delete(synchronize_session=False)
 return {"tablet_id":tablet_id,"license_key":key,"expires_at":iso(t.expires_at),
         "warning":"Store this activation key securely. It is returned once."}
@app.post("/api/v1/superadmin/tablets/{tablet_id}/revoke")
def revoke(tablet_id:str,db:Session=Depends(session),_=Depends(root_guard)):
 with db.begin_nested():
  t=db.get(Tablet,tablet_id)
  if not t:raise HTTPException(404,"Unknown tablet")
  t.revoked=True;t.device_session_digest=None;t.device_session_until=None
 return {"ok":True}
@app.post("/api/v1/superadmin/tablets/{tablet_id}/unbind")
def unbind(tablet_id:str,db:Session=Depends(session),_=Depends(root_guard)):
 with db.begin_nested():
  t=db.get(Tablet,tablet_id)
  if not t:raise HTTPException(404,"Unknown tablet")
  t.device_fingerprint=None;t.device_session_digest=None;t.device_session_until=None
 return {"ok":True,"note":"Use only after authorized hardware replacement; activation key remains required."}
@app.post("/api/v1/superadmin/tablets/{tablet_id}/users")
def root_create_user(tablet_id:str,payload:UserCreate,db:Session=Depends(session),_=Depends(root_guard)):
 with db.begin_nested():
  t=db.get(Tablet,tablet_id)
  if not t:raise HTTPException(404,"Unknown tablet")
  a=create_user(db,tablet_id,payload)
 return user_json(a)
@app.get("/api/v1/superadmin/tablets/{tablet_id}/events")
def root_events(tablet_id:str,db:Session=Depends(session),_=Depends(root_guard)):
 data=db.scalars(select(Event).where(Event.tablet_id==tablet_id).order_by(Event.id.desc()).limit(200)).all()
 return {"tablet_id":tablet_id,"events":[{"event_uid":e.event_uid,"kind":e.kind,"detail":e.detail,"shift_id":e.shift_id,"at":iso(e.created_at)} for e in data]}

# Super Admin Control Center: read-only inventory and protected operator actions.
# Existing tablet/remote/fleet endpoint contracts remain unchanged.
class RootAccountEnabled(BaseModel):
 enabled:bool
class RootPasswordReset(BaseModel):
 password:str=Field(min_length=6,max_length=128)
class RootDeleteConfirmation(BaseModel):
 confirmation:str

@app.get("/api/v1/superadmin/overview")
def root_overview(db:Session=Depends(session),_=Depends(root_guard)):
 tabs=db.scalars(select(Tablet).order_by(Tablet.id)).all()
 presences={p.tablet_id:p for p in db.scalars(select(DevicePresence)).all()}
 users=db.scalars(select(Account)).all()
 counts={t.id:{"admin":0,"driver":0} for t in tabs}
 for a in users:
  if a.tablet_id in counts and a.role in ("admin","driver"):
   counts[a.tablet_id][a.role]+=1
 result=[]
 for t in tabs:
  p=presences.get(t.id)
  active=bool(t.license_digest and t.expires_at and not t.revoked and
              t.expires_at.replace(tzinfo=dt.timezone.utc)>now())
  online=bool(p and (now()-p.seen_at.replace(tzinfo=dt.timezone.utc)).total_seconds()<75)
  state="revoked" if t.revoked else ("unissued" if not t.license_digest else ("active" if active else "expired"))
  result.append({"tablet_id":t.id,"name":t.name,"license_status":state,
    "expires_at":iso(t.expires_at),"license_issued":bool(t.license_digest),
    "activation_key_recoverable":False,"device_bound":bool(t.device_fingerprint),
    "online":online,"last_seen":iso(p.seen_at) if p else None,
    "driver_name":p.driver_id if p else "","speed_kmh":p.speed_kmh if p else "",
    "location":p.location if p else "","plc_status":p.plc_status if p else "",
    "admins":counts[t.id]["admin"],"drivers":counts[t.id]["driver"]})
 return {"tablets":result,"totals":{"tablets":len(tabs),"online":sum(x["online"] for x in result),
    "active_licenses":sum(x["license_status"]=="active" for x in result),
    "admins":sum(x["admins"] for x in result),"drivers":sum(x["drivers"] for x in result)}}

@app.get("/api/v1/superadmin/tablets/{tablet_id}/detail")
def root_tablet_detail(tablet_id:str,db:Session=Depends(session),_=Depends(root_guard)):
 t=db.get(Tablet,tablet_id)
 if not t:raise HTTPException(404,"Tablet not found")
 p=db.get(DevicePresence,tablet_id)
 ac=db.scalars(select(Account).where(Account.tablet_id==tablet_id).order_by(Account.role,Account.username)).all()
 checklist=db.scalars(select(CheckItem).where(CheckItem.tablet_id==tablet_id).order_by(CheckItem.id)).all()
 events=db.scalars(select(Event).where(Event.tablet_id==tablet_id).order_by(Event.id.desc()).limit(50)).all()
 links=db.scalars(select(FleetLink).where(FleetLink.tablet_id==tablet_id)).all()
 fleet_ids=sorted({x.owner_id for x in links})
 fleets=db.scalars(select(FleetOwner).where(FleetOwner.id.in_(fleet_ids))).all() if fleet_ids else []
 return {"tablet_id":t.id,"name":t.name,"license_status":("revoked" if t.revoked else
      "unissued" if not t.license_digest else "active" if t.expires_at and
      t.expires_at.replace(tzinfo=dt.timezone.utc)>now() else "expired"),
  "expires_at":iso(t.expires_at),"device_bound":bool(t.device_fingerprint),
  "fingerprint_hint":("..."+t.device_fingerprint[-6:]) if t.device_fingerprint else None,
  "license_key":None,"license_key_note":"Activation keys are stored as one-way digests; generate a replacement key to view it once.",
  "config_version":t.config_version,"config":json.loads(t.config_json or "{}"),
  "presence":({"last_seen":iso(p.seen_at),"driver_name":p.driver_id,
     "speed_kmh":p.speed_kmh,"location":p.location,"coordinates":parse_location_coordinates(p.location),"plc_status":p.plc_status} if p else None),
  "users":[user_json(a) for a in ac],
  "checklist":[{"id":x.id,"label":x.label,"enabled":x.enabled} for x in checklist],
  "events":[{"kind":e.kind,"detail":e.detail,"shift_id":e.shift_id,"at":iso(e.created_at)} for e in events],
  "fleet_admins":[{"username":f.username} for f in fleets]}

@app.put("/api/v1/superadmin/tablets/{tablet_id}/users/{username}/enabled")
def root_account_enabled(tablet_id:str,username:str,body:RootAccountEnabled,db:Session=Depends(session),_=Depends(root_guard)):
 a=db.scalar(select(Account).where(Account.tablet_id==tablet_id,Account.username==username))
 if not a:raise HTTPException(404,"Account not found")
 a.enabled=body.enabled
 if not body.enabled:
  db.query(LoginToken).filter(LoginToken.account_id==a.id).delete(synchronize_session=False)
  if a.role=="admin":
   db.query(FleetLink).filter(FleetLink.admin_account_id==a.id).delete(synchronize_session=False)
 return {"ok":True,"user":user_json(a)}

@app.post("/api/v1/superadmin/tablets/{tablet_id}/users/{username}/password")
def root_reset_account_password(tablet_id:str,username:str,body:RootPasswordReset,db:Session=Depends(session),_=Depends(root_guard)):
 a=db.scalar(select(Account).where(Account.tablet_id==tablet_id,Account.username==username))
 if not a:raise HTTPException(404,"Account not found")
 salt=secrets.token_hex(16)
 a.pass_salt=salt;a.pass_hash=pw_hash(body.password,salt)
 db.query(LoginToken).filter(LoginToken.account_id==a.id).delete(synchronize_session=False)
 if a.role=="admin":
  db.query(FleetLink).filter(FleetLink.admin_account_id==a.id).delete(synchronize_session=False)
 return {"ok":True,"message":"Password updated; re-link forklifts with new credentials"}

@app.delete("/api/v1/superadmin/tablets/{tablet_id}")
def root_delete_tablet(tablet_id:str,body:RootDeleteConfirmation,db:Session=Depends(session),_=Depends(root_guard)):
 if not valid_tablet(tablet_id):raise HTTPException(422,"Invalid Tablet ID")
 if body.confirmation!=f"DELETE {tablet_id}":raise HTTPException(422,"Type exact confirmation: DELETE "+tablet_id)
 t=db.get(Tablet,tablet_id)
 if not t:raise HTTPException(404,"Tablet not found")
 # Explicitly delete all dependent data before the parent, respecting PostgreSQL foreign keys.
 # Never silently reset or recreate the database.
 db.query(AuthorizedContact).filter(AuthorizedContact.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(FleetLink).filter(FleetLink.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(LoginToken).filter(LoginToken.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(DeviceCommand).filter(DeviceCommand.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(LatestSnapshot).filter(LatestSnapshot.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(ViolationSnapshot).filter(ViolationSnapshot.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(EvidenceMetadata).filter(EvidenceMetadata.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(DriverShiftMap).filter(DriverShiftMap.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(DriverSpeedSample).filter(DriverSpeedSample.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(Event).filter(Event.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(CheckItem).filter(CheckItem.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(DevicePresence).filter(DevicePresence.tablet_id==tablet_id).delete(synchronize_session=False)
 db.query(Account).filter(Account.tablet_id==tablet_id).delete(synchronize_session=False)
 db.delete(t)
 return {"ok":True,"deleted_tablet_id":tablet_id,"warning":"Tablet and dependent data permanently deleted"}

@app.post("/api/v1/device/activate")
def activate(body:Activation,db:Session=Depends(session)):
 with db.begin_nested():
  t=db.get(Tablet,body.tablet_id)
  check_tablet(t, allow_grace=False)
  if not t.license_digest or not constant(digest(body.license_key),t.license_digest):
   raise HTTPException(401,"Incorrect activation key")
  if t.device_fingerprint and t.device_fingerprint!=body.device_fingerprint:
   raise HTTPException(409,"License already bound to another device")
  if not t.device_fingerprint:t.device_fingerprint=body.device_fingerprint
  token="HSD."+t.id+"."+secrets.token_urlsafe(48)
  t.device_session_digest=digest(token)
  t.device_session_until=t.expires_at
 return {"tablet_id":t.id,"device_token":token,"expires_at":iso(t.expires_at)}
@app.get("/api/v1/device/license")
def license_info(tid=Depends(device_guard),db:Session=Depends(session)):
 t=db.get(Tablet,tid)
 return {"active":True,"tablet_id":tid,"expires_at":iso(t.expires_at),"grace_until":iso(t.expires_at+LICENSE_GRACE),"in_grace":t.expires_at.replace(tzinfo=dt.timezone.utc)<=now(),"config_version":t.config_version}
@app.post("/api/v1/device/login")
def login(payload:Login,tid=Depends(device_guard),db:Session=Depends(session)):
 # Never silently fall back to a local password.
 with db.begin_nested():
  a=db.scalar(select(Account).where(Account.tablet_id==tid,Account.username==payload.username.strip(),Account.enabled==True))
  if not a or not verify_pw(payload.password,a):
   raise HTTPException(401,"Invalid credentials")
  token="HSU."+tid+"."+secrets.token_urlsafe(40)
  db.add(LoginToken(tablet_id=tid,account_id=a.id,token_digest=digest(token),
                    expires_at=now()+dt.timedelta(hours=12)))
 return {"session_token":token,**user_json(a)}
@app.get("/api/v1/device/users")
def users(ctx=Depends(admin_guard),db:Session=Depends(session)):
 return {"users":[user_json(a) for a in db.scalars(select(Account).where(Account.tablet_id==ctx[0]).order_by(Account.username)).all()]}
@app.post("/api/v1/device/users")
def create_driver(payload:UserCreate,ctx=Depends(admin_guard),db:Session=Depends(session)):
 # Tablet admins may create drivers; only superadmin may grant admin role.
 if payload.role!="driver":raise HTTPException(403,"Only superadmin can create admins")
 with db.begin_nested():a=create_user(db,ctx[0],payload)
 return user_json(a)
@app.put("/api/v1/device/users/{username}/enabled")
def set_enabled(username:str,payload:Enable,ctx=Depends(admin_guard),db:Session=Depends(session)):
 with db.begin_nested():
  a=db.scalar(select(Account).where(Account.tablet_id==ctx[0],Account.username==username))
  if not a:raise HTTPException(404,"Unknown driver")
  if a.role=="admin":raise HTTPException(403,"Only superadmin manages admins")
  a.enabled=payload.enabled
 return user_json(a)
@app.post("/api/v1/device/face-authorize/{username}")
def face_authorize(username:str,tid=Depends(device_guard),db:Session=Depends(session)):
 a=db.scalar(select(Account).where(Account.tablet_id==tid,Account.username==username,Account.enabled==True))
 if not a:raise HTTPException(403,"Driver disabled or not found")
 return user_json(a)

# Remote settings are a controlled subset; never a remote override for PLC / emergency stop.
ALLOWED_SETTINGS={"speed_limit":(1,60),"alert_repeat_ms":(1000,60000),
                  "media_retention_days":(1,365),"media_used_threshold":(50,95),
                  "ai.interval":(0,3000),"ai.stale":(2,30),
                  "dms.dms_interval":(100,1500),"dms.dms_face_lost_ms":(900,5000),
                  "dms.fatigue_window_ms":(15000,60000)}
ALLOWED_FLOATS={"ai.confidence":(.05,.95),"ai.nms":(.1,.9),
                "dms.fatigue_closed_fraction":(.15,.85),"dms.dms_person_confidence":(.05,.95)}
for i in range(9):
 ALLOWED_SETTINGS[f"dms.dwell_seconds_{i}"]=(1,60)
 ALLOWED_FLOATS[f"dms.confidence_{i}"]=(.05,.95)
ALLOWED_BOOLEANS={"dms.voice_enabled","ai.boxes","gps.cloud_location_enabled","gps.cloud_speed_enabled"}|{f"dms.dms_{i}" for i in range(9)}

# Additional settings used by the original tablet Admin screens.
ALLOWED_TEXT={
 "ai.model":32,
 "welcome.message":300,
 "ai.voice_FRONT_HUMAN":180,
 "ai.voice_REVERSE_HUMAN":180,
}
ALLOWED_ENUMS={"ai.model":{"yolo11s","yolo11n","yolo26m"}}
for i in range(4):
 ALLOWED_TEXT[f"ai.zone_{i}"]=640
for i in range(9):
 ALLOWED_TEXT[f"dms.voice_{i}"]=180
for i in range(5):
 ALLOWED_TEXT[f"notifications.phone_{i}"]=22
 ALLOWED_TEXT[f"notifications.email_{i}"]=160
ALLOWED_TEXT.update({"notifications.smtp_host":160,"notifications.smtp_user":160})
ALLOWED_BOOLEANS.update({"ai.enabled","ai.zones","ai.nnapi"})
for i in range(3): ALLOWED_BOOLEANS.add(f"ai.ai_enabled_{i}")
ALLOWED_BOOLEANS.update({"notifications.master","notifications.sms","notifications.email"})
for label in ["checklist","human","dms","speed"]:
 ALLOWED_BOOLEANS.add("notifications.type_"+label)
for label in ["CHECKLIST_PASS","CHECKLIST_FAILED","AHD1_HUMAN","FRONT_HUMAN",
              "REVERSE_HUMAN","DMS_DROWSINESS","DMS_FATIGUE","DMS_YAWNING",
              "DMS_DISTRACTION","DMS_PHONE USE","DMS_SMOKING",
              "DMS_NO SEATBELT","OVERSPEED"]:
 ALLOWED_BOOLEANS.add("notifications.event_"+label)
ALLOWED_SETTINGS.update({
 "dms.dms_face_interval_ms":(350,2000),
 "dms.dms_person_interval_ms":(1000,4000),
})

def validate_config(settings):
 if not isinstance(settings,dict):raise HTTPException(422,"settings must be an object")
 if len(settings)>100:raise HTTPException(422,"Too many settings")
 for k,v in settings.items():
  if k in ALLOWED_SETTINGS:
   a,b=ALLOWED_SETTINGS[k]
   valid=type(v) is int and a<=v<=b
  elif k in ALLOWED_FLOATS:
   a,b=ALLOWED_FLOATS[k]
   valid=type(v) in (int,float) and a<=v<=b
  elif k in ALLOWED_BOOLEANS:
   valid=type(v) is bool
  elif k in ALLOWED_TEXT:
   valid=type(v) is str and len(v)<=ALLOWED_TEXT[k]
   if valid and k.startswith("ai.zone_") and v:
    try:
     pts=[list(map(float,p.split(","))) for p in v.split(";")]
     valid=3<=len(pts)<=32 and all(len(p)==2 and all(0<=q<=1 for q in p) for p in pts)
    except (ValueError,TypeError):valid=False
   if valid and k in ALLOWED_ENUMS:valid=v in ALLOWED_ENUMS[k]
   if valid and k.startswith("notifications.email_") and v:
    valid=bool(re.fullmatch(r"[^@\s]{1,80}@[^@\s]{1,78}",v))
  else:valid=False
  if not valid:raise HTTPException(422,"Unsupported or out-of-range setting")
def get_config(db,tid):
 t=db.get(Tablet,tid)
 return {"tablet_id":tid,"version":t.config_version,"settings":{k:v for k,v in json.loads(t.config_json).items() if not k.startswith("contacts.")}}
@app.get("/api/v1/device/config")
def device_config(tid=Depends(device_guard),db:Session=Depends(session)):return get_config(db,tid)
@app.put("/api/v1/superadmin/tablets/{tablet_id}/config")
def root_config(tablet_id:str,payload:Config,db:Session=Depends(session),_=Depends(root_guard)):
 validate_config(payload.settings)
 with db.begin_nested():
  t=db.get(Tablet,tablet_id)
  if not t:raise HTTPException(404,"Unknown tablet")
  if payload.version!=t.config_version:raise HTTPException(409,"Configuration version changed")
  d=json.loads(t.config_json);d.update(payload.settings)
  t.config_json=json.dumps(d);t.config_version+=1
 return get_config(db,tablet_id)
@app.post("/api/v1/device/events")
def push_event(payload:InEvent,tid=Depends(device_guard),db:Session=Depends(session)):
 with db.begin_nested():
  exists=db.scalar(select(Event.id).where(Event.tablet_id==tid,Event.event_uid==payload.event_uid))
  if exists:return {"ok":True,"duplicate":True}
  db.add(Event(tablet_id=tid,event_uid=payload.event_uid,kind=payload.kind,
               detail=payload.detail,shift_id=payload.shift_id,created_at=safe_ts(payload.timestamp_ms)))
  # An explicit device SHIFT_END is authoritative. Never let a delayed end event
  # from an older shift terminate a newer one.
  if payload.kind=='SHIFT_END' and payload.shift_id:
   presence=db.get(DevicePresence,tid)
   if presence and presence.shift_id==payload.shift_id:
    presence.shift_id=''
    presence.driver_id=''
 return {"ok":True,"duplicate":False}

@app.get("/admin",response_class=HTMLResponse)
def admin_page():
 from pathlib import Path
 return (Path(__file__).parent/"admin.html").read_text(encoding="utf8")

@app.get("/api/v1/device/directory")
def device_directory(tid=Depends(device_guard),db:Session=Depends(session)):
 return {"tablet_id":tid,"users":[user_json(a) for a in db.scalars(select(Account).where(Account.tablet_id==tid)).all()]}

class ChecklistNew(BaseModel):
 label:str=Field(min_length=2,max_length=120)
@app.get("/api/v1/device/checklist")
def get_checklist(tid=Depends(device_guard),db:Session=Depends(session)):
 return {"tablet_id":tid,"items":[{"id":row.id,"label":row.label} for row in
         db.scalars(select(CheckItem).where(CheckItem.tablet_id==tid,CheckItem.enabled==True).order_by(CheckItem.id)).all()]}
@app.post("/api/v1/device/checklist")
def add_checklist_item(payload:ChecklistNew,ctx=Depends(admin_guard),db:Session=Depends(session)):
 with db.begin_nested():
  count=db.scalar(select(func.count(CheckItem.id)).where(CheckItem.tablet_id==ctx[0],CheckItem.enabled==True))
  if count>=20:raise HTTPException(422,"Maximum 20 checklist items")
  row=db.scalar(select(CheckItem).where(CheckItem.tablet_id==ctx[0],CheckItem.label==payload.label.strip()))
  if row:
   if row.enabled:raise HTTPException(409,"Checklist item already exists")
   row.enabled=True
  else:
   row=CheckItem(tablet_id=ctx[0],label=payload.label.strip(),enabled=True);db.add(row)
  db.flush()
 return {"id":row.id,"label":row.label}
@app.delete("/api/v1/device/checklist/{item_id}")
def remove_checklist_item(item_id:int,ctx=Depends(admin_guard),db:Session=Depends(session)):
 with db.begin_nested():
  row=db.scalar(select(CheckItem).where(CheckItem.id==item_id,CheckItem.tablet_id==ctx[0]))
  if not row:raise HTTPException(404,"Unknown checklist item")
  row.enabled=False
 return {"ok":True}


# ------------------------------------------------------------------
# Remote admin/mobile API. Remote tokens are separate from device credentials.
# ------------------------------------------------------------------
REMOTE_LOGIN_FAILURES={}
class RemoteLogin(BaseModel):
 tablet_id:str=Field(pattern=r"^[0-9]{4}$")
 username:str=Field(min_length=2,max_length=64)
 password:str=Field(min_length=1,max_length=128)

def remote_guard(auth:str=Depends(get_bearer),tablet_scope:str=Header(default="",alias="X-Hesham-Tablet-ID"),db:Session=Depends(session)):
 parts=auth.split(".")
 if len(parts)==2 and parts[0]=="HSF":
  fleet=db.scalar(select(FleetSession).where(FleetSession.token_digest==digest(auth)))
  if not fleet or fleet.expires_at.replace(tzinfo=dt.timezone.utc)<now():raise HTTPException(401,"Fleet session expired")
  if not valid_tablet(tablet_scope):raise HTTPException(400,"Select a linked Tablet ID")
  link=db.scalar(select(FleetLink).where(FleetLink.owner_id==fleet.owner_id,FleetLink.tablet_id==tablet_scope))
  if link:
   linked_admin=db.get(Account,link.admin_account_id)
   if not linked_admin or not linked_admin.enabled or linked_admin.role!="admin":
    raise HTTPException(403,"Forklift administrator access has been revoked")
  if not link:raise HTTPException(403,"Tablet not linked to this fleet")
  t=db.get(Tablet,tablet_scope);check_tablet(t)
  a=db.get(Account,link.admin_account_id)
  if not a or a.tablet_id!=tablet_scope or a.role!="admin" or not a.enabled:raise HTTPException(403,"Linked administrator disabled")
  return (tablet_scope,a)
 if len(parts)!=3 or parts[0]!="HSR" or not valid_tablet(parts[1]):
  raise HTTPException(401,"Remote admin token required")
 tok=db.scalar(select(LoginToken).where(LoginToken.token_digest==digest(auth)))
 if not tok or tok.tablet_id!=parts[1] or tok.expires_at.replace(tzinfo=dt.timezone.utc)<now():
  raise HTTPException(401,"Remote session expired")
 t=db.get(Tablet,tok.tablet_id);check_tablet(t)
 account=db.get(Account,tok.account_id)
 if not account or not account.enabled or account.role!="admin" or account.tablet_id!=t.id:
  raise HTTPException(403,"Remote admin privileges required")
 return (t.id,account)

@app.post("/api/v1/remote/login")
def remote_login(body:RemoteLogin,request:Request,db:Session=Depends(session)):
 if not valid_tablet(body.tablet_id):raise HTTPException(422,"Invalid Tablet ID")
 remote_key=(body.tablet_id,body.username.strip(),request.client.host if request.client else "unknown")
 attempts,previous=REMOTE_LOGIN_FAILURES.get(remote_key,(0,0))
 if attempts>=6 and time.time()-previous<300:
  raise HTTPException(429,"Too many attempts; retry later")
 t=db.get(Tablet,body.tablet_id);check_tablet(t)
 account=db.scalar(select(Account).where(Account.tablet_id==t.id,Account.username==body.username.strip(),
                 Account.role=="admin",Account.enabled==True))
 if not account or not verify_pw(body.password,account):
  REMOTE_LOGIN_FAILURES[remote_key]=(attempts+1,time.time())
  raise HTTPException(401,"Invalid tablet or credentials")
 REMOTE_LOGIN_FAILURES.pop(remote_key,None)
 token="HSR."+t.id+"."+secrets.token_urlsafe(40)
 db.add(LoginToken(tablet_id=t.id,account_id=account.id,token_digest=digest(token),
                   expires_at=now()+dt.timedelta(hours=8)))
 return {"session_token":token,"tablet_id":t.id,"role":"admin","username":account.username,
         "expires_in_seconds":28800}

@app.get("/api/v1/remote/me")
def remote_me(ctx=Depends(remote_guard),db:Session=Depends(session)):
 t=db.get(Tablet,ctx[0])
 return {"tablet_id":t.id,"name":t.name,"expires_at":iso(t.expires_at),
         "username":ctx[1].username,"role":"admin","config_version":t.config_version}

@app.post("/api/v1/remote/logout")
def remote_logout(auth:str=Depends(get_bearer),ctx=Depends(remote_guard),db:Session=Depends(session)):
 tok=db.scalar(select(LoginToken).where(LoginToken.token_digest==digest(auth)))
 if tok:db.delete(tok)
 return {"ok":True}

def remote_audit(db,tid,kind,detail):
 db.add(Event(tablet_id=tid,event_uid="remote_"+secrets.token_hex(20),
              kind=kind,detail=detail[:512],shift_id="",created_at=now()))

@app.get("/api/v1/remote/users")
def remote_users(ctx=Depends(remote_guard),db:Session=Depends(session)):
 return {"users":[user_json(a) for a in db.scalars(select(Account)
             .where(Account.tablet_id==ctx[0]).order_by(Account.username)).all()]}

@app.post("/api/v1/remote/users")
def remote_create_driver(payload:UserCreate,ctx=Depends(remote_guard),db:Session=Depends(session)):
 if payload.role!="driver":raise HTTPException(403,"Only superadmin can create admin accounts")
 a=create_user(db,ctx[0],payload)
 remote_audit(db,ctx[0],"REMOTE_DRIVER_CREATE",a.username)
 return user_json(a)

@app.put("/api/v1/remote/users/{username}/enabled")
def remote_enable_user(username:str,payload:Enable,ctx=Depends(remote_guard),db:Session=Depends(session)):
 a=db.scalar(select(Account).where(Account.tablet_id==ctx[0],Account.username==username))
 if not a:raise HTTPException(404,"Unknown user")
 if a.role!="driver":raise HTTPException(403,"Remote admin cannot change another admin")
 a.enabled=payload.enabled
 if not payload.enabled:
  db.query(LoginToken).filter(LoginToken.account_id==a.id).delete(synchronize_session=False)
 remote_audit(db,ctx[0],"REMOTE_DRIVER_STATUS",a.username+":"+str(a.enabled))
 return user_json(a)

@app.get("/api/v1/remote/checklist")
def remote_checklist(ctx=Depends(remote_guard),db:Session=Depends(session)):
 return get_checklist(ctx[0],db)

@app.post("/api/v1/remote/checklist")
def remote_add_checklist(payload:ChecklistNew,ctx=Depends(remote_guard),db:Session=Depends(session)):
 count=db.scalar(select(func.count(CheckItem.id)).where(CheckItem.tablet_id==ctx[0],
                                                      CheckItem.enabled==True))
 if count>=20:raise HTTPException(422,"Maximum 20 checklist items")
 label=payload.label.strip()
 row=db.scalar(select(CheckItem).where(CheckItem.tablet_id==ctx[0],CheckItem.label==label))
 if row and row.enabled:raise HTTPException(409,"Checklist item exists")
 if row:row.enabled=True
 else:row=CheckItem(tablet_id=ctx[0],label=label,enabled=True);db.add(row);db.flush()
 remote_audit(db,ctx[0],"REMOTE_CHECKLIST_ADD",label)
 return {"id":row.id,"label":row.label}

@app.delete("/api/v1/remote/checklist/{item_id}")
def remote_delete_checklist(item_id:int,ctx=Depends(remote_guard),db:Session=Depends(session)):
 row=db.scalar(select(CheckItem).where(CheckItem.tablet_id==ctx[0],CheckItem.id==item_id))
 if not row:raise HTTPException(404,"Checklist item not found")
 row.enabled=False
 remote_audit(db,ctx[0],"REMOTE_CHECKLIST_DISABLE",row.label)
 return {"ok":True}

@app.get("/api/v1/remote/config")
def remote_get_config(ctx=Depends(remote_guard),db:Session=Depends(session)):
 c=get_config(db,ctx[0]);c["settings"]={k:("Saved (hidden)" if k.startswith("contacts.phone") and v else v) for k,v in c["settings"].items()}
 return c

@app.patch("/api/v1/remote/config")
def remote_patch_config(payload:Config,ctx=Depends(remote_guard),db:Session=Depends(session)):
 validate_config(payload.settings)
 t=db.get(Tablet,ctx[0])
 if payload.version!=t.config_version:raise HTTPException(409,"Settings updated elsewhere. Refresh.")
 data=json.loads(t.config_json)
 data.update(payload.settings)
 t.config_json=json.dumps(data,separators=(",",":"))
 t.config_version+=1
 remote_audit(db,t.id,"REMOTE_SETTINGS_CHANGE",
              ",".join(sorted(payload.settings.keys())))
 db.flush()
 c=get_config(db,t.id)
 c["settings"]={k:("Saved (hidden)" if k.startswith("contacts.phone") and v else v) for k,v in c["settings"].items()}
 return c

@app.get("/api/v1/remote/events")
def remote_events(limit:int=100,kind:str="",ctx=Depends(remote_guard),db:Session=Depends(session)):
 if limit<1 or limit>500:raise HTTPException(422,"limit must be 1..500")
 q=select(Event).where(Event.tablet_id==ctx[0])
 if kind:q=q.where(Event.kind==kind)
 rows=db.scalars(q.order_by(Event.id.desc()).limit(limit)).all()
 return {"tablet_id":ctx[0],"events":[{"event_uid":e.event_uid,"kind":e.kind,"detail":e.detail,
            "shift_id":e.shift_id,"at":iso(e.created_at)} for e in rows]}

@app.get('/api/v1/remote/driver-statistics')
def remote_driver_statistics(days:int=30,ctx=Depends(remote_guard),db:Session=Depends(session)):
 # Event-derived counts only; do not invent driving hours or speed averages.
 if days<1 or days>90:raise HTTPException(422,'days must be 1..90')
 since=now()-dt.timedelta(days=days)
 rows=db.scalars(select(Event).where(Event.tablet_id==ctx[0],Event.created_at>=since)
      .order_by(Event.created_at.desc()).limit(10000)).all()
 shift_map={x.shift_id:x.driver_id for x in db.scalars(select(DriverShiftMap).where(DriverShiftMap.tablet_id==ctx[0])).all()}
 drivers={a.username:{'driver':a.username,'events':0,'violations':0,'checklists':0,
                      'by_type':{},'daily':{}} for a in db.scalars(select(Account).where(
                          Account.tablet_id==ctx[0],Account.role=='driver')).all()}
 # A shift ID is only a driver identifier when it equals a known driver username.
 # Other events are grouped as Unassigned so statistics do not misattribute them.
 for ev in rows:
  name=shift_map.get(ev.shift_id,ev.shift_id if ev.shift_id in drivers else 'Unassigned')
  if name not in drivers:
   drivers[name]={'driver':name,'events':0,'violations':0,'checklists':0,'by_type':{},'daily':{}}
  row=drivers[name]
  row['events']+=1
  kind=ev.kind.upper()
  if kind.startswith('CHECKLIST'):
   row['checklists']+=1
  elif any(k in kind for k in ('DMS','HUMAN','OVERSPEED','DISTRACTION','DROWSINESS','PHONE','SMOKING','SEATBELT','FATIGUE','YAWNING')):
   row['violations']+=1
   row['by_type'][ev.kind]=row['by_type'].get(ev.kind,0)+1
   day=ev.created_at.date().isoformat()
   row['daily'][day]=row['daily'].get(day,0)+1
 speed_samples=db.scalars(select(DriverSpeedSample).where(DriverSpeedSample.tablet_id==ctx[0],
              DriverSpeedSample.seen_at>=since)).all()
 speed_by_driver={}
 for sample in speed_samples:
  speed_by_driver.setdefault(sample.driver_id,[]).append(sample.speed_kmh)
 for name,row in drivers.items():
  numbers=speed_by_driver.get(name,[])
  row['speed_samples']=len(numbers)
  row['speed_min_kmh']=round(min(numbers),2) if numbers else None
  row['speed_max_kmh']=round(max(numbers),2) if numbers else None
  row['speed_avg_kmh']=round(sum(numbers)/len(numbers),2) if numbers else None
 return {'days':days,'attribution':'shift_id matched to known driver username; others Unassigned',
         'drivers':sorted(drivers.values(),key=lambda x:x['driver'])}

@app.get("/api/v1/remote/capabilities")
def remote_capabilities(ctx=Depends(remote_guard)):
 return {
  "tablet_id":ctx[0],
  "settings":{
    **{k:{"type":"integer","min":a,"max":b} for k,(a,b) in ALLOWED_SETTINGS.items()},
    **{k:{"type":"number","min":a,"max":b} for k,(a,b) in ALLOWED_FLOATS.items()},
    **{k:{"type":"boolean"} for k in ALLOWED_BOOLEANS},
    **{k:{"type":"text","maxLength":lim} for k,lim in ALLOWED_TEXT.items()},
  },
  "features":["overview","users","checklist","human_ai","dms","speed","calls",
              "notifications","welcome","audit_logs","reports","license_readonly"],
  "read_only":["plc_usb_mapping","plc_safety_interlock","camera_preview","local_face_enrollment",
               "sms_permission","android_call_role","logo_file_picker"],
  "note":"Remote configuration is pulled by the tablet; physical safety interlocks remain local."
 }


class HeartbeatPayload(BaseModel):
 driver_id:str=Field(default="",max_length=64)
 shift_id:str=Field(default="",max_length=64)
 speed_kmh:Optional[float]=Field(default=None,ge=0,le=200)
 location:str=Field(default="",max_length=120)
 plc_status:str=Field(default="",max_length=160)
 @field_validator("plc_status", mode="before")
 @classmethod
 def truncate_plc_diagnostic(cls,value):
  return str(value or "")[:160]

@app.post("/api/v1/device/heartbeat")
def device_heartbeat(body:HeartbeatPayload,tid=Depends(device_guard),db:Session=Depends(session)):
 record=db.get(DevicePresence,tid)
 if record is None:
  record=DevicePresence(tablet_id=tid)
  db.add(record)
 record.seen_at=now()
 record.driver_id=body.driver_id
 record.shift_id=body.shift_id
 record.speed_kmh="" if body.speed_kmh is None else f"{body.speed_kmh:.1f}"
 record.location=body.location
 record.plc_status=body.plc_status
 if body.shift_id and body.driver_id:
  mapping=db.scalar(select(DriverShiftMap).where(DriverShiftMap.tablet_id==tid,
                                            DriverShiftMap.shift_id==body.shift_id))
  if not mapping:
   mapping=DriverShiftMap(tablet_id=tid,shift_id=body.shift_id,
                          driver_id=body.driver_id,last_seen=now())
   db.add(mapping)
  elif mapping.driver_id!=body.driver_id:
   # Never reassign a shift's existing events to another driver silently.
   pass
  else:mapping.last_seen=now()
 if body.driver_id and body.shift_id and body.speed_kmh is not None:
  recent=db.scalar(select(DriverSpeedSample).where(DriverSpeedSample.tablet_id==tid,
     DriverSpeedSample.shift_id==body.shift_id).order_by(DriverSpeedSample.id.desc()).limit(1))
  if recent is None or (now()-recent.seen_at.replace(tzinfo=dt.timezone.utc)).total_seconds()>=60:
   db.add(DriverSpeedSample(tablet_id=tid,driver_id=body.driver_id,
        shift_id=body.shift_id,speed_kmh=body.speed_kmh,seen_at=now()))
 return {"ok":True,"seen_at":iso(record.seen_at)}

def parse_location_coordinates(raw:str):
 if not raw:return None
 # Accept only explicit latitude/longitude pairs, never infer from a street name.
 match=re.fullmatch(r'\s*(-?\d+(?:\.\d+)?)\s*[,;]\s*(-?\d+(?:\.\d+)?)\s*',raw)
 if not match:
  match=re.fullmatch(r'\s*lat(?:itude)?\s*[:=]\s*(-?\d+(?:\.\d+)?)\s*[,; ]+\s*lon(?:gitude|g)?\s*[:=]\s*(-?\d+(?:\.\d+)?)\s*',raw,re.I)
 if not match:return None
 lat,lon=float(match.group(1)),float(match.group(2))
 return {'latitude':lat,'longitude':lon} if -90<=lat<=90 and -180<=lon<=180 else None

@app.get("/api/v1/remote/status")
def remote_status(ctx=Depends(remote_guard),db:Session=Depends(session)):
 p=db.get(DevicePresence,ctx[0])
 if not p:return {"tablet_id":ctx[0],"online":False,"last_seen":None}
 seen=p.seen_at.replace(tzinfo=dt.timezone.utc)
 active=(now()-seen).total_seconds()<40
 return {"tablet_id":ctx[0],"online":active,
         "last_seen":iso(p.seen_at),"driver_id":p.driver_id if active else "",
         "shift_id":p.shift_id if active else "",
         "shift_status":"active" if active and p.shift_id else "inactive_or_unconfirmed",
         "speed_kmh":p.speed_kmh if active else "","location":p.location if active else "",
         "coordinates":parse_location_coordinates(p.location) if active else None,
         "plc_status":p.plc_status if active else "Unavailable: device offline"}

@app.get('/remote', response_class=HTMLResponse)
def remote_page():
 from pathlib import Path
 return HTMLResponse((Path(__file__).parent/'remote.html').read_text(encoding='utf8'), headers={'Cache-Control':'no-store','X-Frame-Options':'DENY','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; img-src data: blob: 'self'; media-src 'self' blob:; connect-src 'self' wss: ws:; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"})

@app.get('/remote/assets/{name}', include_in_schema=False)
def remote_asset(name:str):
 from pathlib import Path
 from fastapi.responses import FileResponse
 if name not in ('remote.js','remote.css','hesham-logo.png'):raise HTTPException(404)
 return FileResponse(Path(__file__).parent/name, media_type='application/javascript' if name.endswith('.js') else ('image/png' if name.endswith('.png') else 'text/css'), headers={'X-Content-Type-Options':'nosniff'})


@app.put('/api/v1/remote/checklist/{item_id}')
def remote_edit_checklist(item_id:int,payload:ChecklistNew,ctx=Depends(remote_guard),db:Session=Depends(session)):
 row=db.scalar(select(CheckItem).where(CheckItem.tablet_id==ctx[0],CheckItem.id==item_id,CheckItem.enabled==True))
 if not row:raise HTTPException(404,'Checklist item not found')
 label=payload.label.strip()
 if not label:raise HTTPException(422,'Empty label')
 other=db.scalar(select(CheckItem).where(CheckItem.tablet_id==ctx[0],CheckItem.label==label,CheckItem.id!=item_id))
 if other:raise HTTPException(409,'Checklist label already exists')
 row.label=label
 remote_audit(db,ctx[0],'REMOTE_CHECKLIST_EDIT',label)
 return {'id':row.id,'label':label}

@app.get('/api/v1/remote/checklist-history')
def checklist_history(day:str='',driver:str='',limit:int=300,ctx=Depends(remote_guard),db:Session=Depends(session)):
 if not 1<=limit<=500:raise HTTPException(422,"Invalid limit")
 stmt=select(Event).where(Event.tablet_id==ctx[0],Event.kind.in_(['CHECKLIST_PASS','CHECKLIST_FAILED','CHECKLIST_ANSWER']))
 if day:
  try: local_date=dt.date.fromisoformat(day)
  except ValueError:raise HTTPException(422,"Invalid YYYY-MM-DD")
  local_start=dt.datetime.combine(local_date,dt.time.min,tzinfo=dt.timezone.utc)-dt.timedelta(hours=5,minutes=30)
  stmt=stmt.where(Event.created_at>=local_start,Event.created_at<local_start+dt.timedelta(days=1))
 mappings={x.shift_id:x.driver_id for x in db.scalars(select(DriverShiftMap).where(DriverShiftMap.tablet_id==ctx[0])).all()}
 result=[]
 for e in db.scalars(stmt.order_by(Event.created_at.desc()).limit(500)).all():
  parsed=re.match(r'^Driver: (.*?) / (.*): (OK|NOT OK)$',e.detail) if e.kind=='CHECKLIST_ANSWER' else None
  name=mappings.get(e.shift_id,parsed.group(1) if parsed else '')
  if not name and e.detail.startswith('Driver: '):name=e.detail.split(' / ',1)[0][8:]
  if driver and name!=driver:continue
  result.append({'kind':e.kind,'detail':e.detail,'shift_id':e.shift_id,'driver':name,
   'item':parsed.group(2) if parsed else None,'answer':parsed.group(3) if parsed else None,
   'at':iso(e.created_at),'event_id':e.event_uid})
  if len(result)>=limit:break
 return {'events':result,'tablet_id':ctx[0],'timezone':'Asia/Kolkata',
   'note':'Final submitted answers retained as immutable events. Historical checklist labels are captured at submission.'}


# Fleet account is a separate identity. No tablet password is persisted.
class FleetCredentials(BaseModel):
 username:str=Field(min_length=2,max_length=64,pattern=r"^[A-Za-z0-9_.-]+$")
 password:str=Field(min_length=6,max_length=128)
class FleetEnroll(BaseModel):
 fleet:FleetCredentials
 tablet:RemoteLogin
class FleetLinkInput(BaseModel):
 tablet:RemoteLogin

def tablet_admin_verify(db,body):
 if not valid_tablet(body.tablet_id):raise HTTPException(422,"Invalid tablet ID")
 t=db.get(Tablet,body.tablet_id);check_tablet(t)
 a=db.scalar(select(Account).where(Account.tablet_id==t.id,Account.username==body.username.strip(),Account.role=="admin",Account.enabled==True))
 if not a or not verify_pw(body.password,a):raise HTTPException(401,"Tablet administrator credentials invalid")
 return a

def fleet_guard(auth:str=Depends(get_bearer),db:Session=Depends(session)):
 f=db.scalar(select(FleetSession).where(FleetSession.token_digest==digest(auth)))
 if not auth.startswith("HSF.") or not f or f.expires_at.replace(tzinfo=dt.timezone.utc)<now():raise HTTPException(401,"Fleet login required")
 owner=db.get(FleetOwner,f.owner_id)
 if not owner:raise HTTPException(401,"Fleet account unavailable")
 return owner

def issue_fleet_token(db,owner):
 token="HSF."+secrets.token_urlsafe(40)
 db.add(FleetSession(owner_id=owner.id,token_digest=digest(token),expires_at=now()+dt.timedelta(hours=8)))
 return {"session_token":token,"username":owner.username,"expires_in_seconds":28800}

# Global process-local first-line throttle for credential verification. In a multi-instance
# deployment replace with Redis/shared atomic limits at the ingress layer.
FLEET_AUTH_ATTEMPTS={}
def check_fleet_auth_rate(key:str):
 stamp=time.monotonic()
 with FLEET_AUTH_LOCK:
  failures=[at for at in FLEET_AUTH_ATTEMPTS.get(key,[]) if stamp-at<300]
  FLEET_AUTH_ATTEMPTS[key]=failures
  if len(failures)>=6:
   raise HTTPException(429,"Too many failed attempts. Try again later")
def record_fleet_auth_failure(key:str):
 with FLEET_AUTH_LOCK:
  FLEET_AUTH_ATTEMPTS.setdefault(key,[]).append(time.monotonic())
def clear_fleet_auth_failures(key:str):
 with FLEET_AUTH_LOCK:
  FLEET_AUTH_ATTEMPTS.pop(key,None)
FLEET_AUTH_LOCK=threading.Lock()

@app.post('/api/v1/fleet/register')
def fleet_register(body:FleetEnroll,request:Request,db:Session=Depends(session)):
 key="register:"+(request.client.host if request.client else "unknown")+":"+body.tablet.tablet_id
 check_fleet_auth_rate(key)
 try:admin=tablet_admin_verify(db,body.tablet)
 except HTTPException as ex:
  if ex.status_code==401:record_fleet_auth_failure(key)
  raise
 clear_fleet_auth_failures(key)
 if db.scalar(select(FleetOwner).where(FleetOwner.username==body.fleet.username)):
  raise HTTPException(409,"Fleet username already registered")
 salt=secrets.token_hex(16)
 owner=FleetOwner(username=body.fleet.username,pass_salt=salt,pass_hash=pw_hash(body.fleet.password,salt))
 db.add(owner);db.flush()
 db.add(FleetLink(owner_id=owner.id,tablet_id=admin.tablet_id,admin_account_id=admin.id))
 return issue_fleet_token(db,owner)

@app.post('/api/v1/fleet/login')
def fleet_login(body:FleetCredentials,request:Request,db:Session=Depends(session)):
 key=('fleet',body.username,request.client.host if request.client else 'unknown')
 count,previous=REMOTE_LOGIN_FAILURES.get(key,(0,0))
 if count>=6 and time.time()-previous<300:raise HTTPException(429,"Too many login attempts")
 owner=db.scalar(select(FleetOwner).where(FleetOwner.username==body.username))
 if not owner or not verify_pw(body.password,owner):
  REMOTE_LOGIN_FAILURES[key]=(count+1,time.time())
  raise HTTPException(401,"Invalid fleet credentials")
 REMOTE_LOGIN_FAILURES.pop(key,None)
 return issue_fleet_token(db,owner)

@app.post('/api/v1/fleet/link')
def fleet_link(body:FleetLinkInput,request:Request,owner=Depends(fleet_guard),db:Session=Depends(session)):
 key="link:"+str(owner.id)+":"+body.tablet.tablet_id
 check_fleet_auth_rate(key)
 try:admin=tablet_admin_verify(db,body.tablet)
 except HTTPException as ex:
  if ex.status_code==401:record_fleet_auth_failure(key)
  raise
 clear_fleet_auth_failures(key)
 link=db.scalar(select(FleetLink).where(FleetLink.owner_id==owner.id,FleetLink.tablet_id==admin.tablet_id))
 if link:link.admin_account_id=admin.id
 else:db.add(FleetLink(owner_id=owner.id,tablet_id=admin.tablet_id,admin_account_id=admin.id))
 return {"ok":True,"tablet_id":admin.tablet_id}

@app.get('/api/v1/fleet/tablets')
def fleet_tablets(owner=Depends(fleet_guard),db:Session=Depends(session)):
 rows=db.execute(select(Tablet, Account.enabled, Account.role, DevicePresence)
  .select_from(FleetLink).join(Tablet, Tablet.id==FleetLink.tablet_id)
  .outerjoin(Account, Account.id==FleetLink.admin_account_id)
  .outerjoin(DevicePresence, DevicePresence.tablet_id==Tablet.id)
  .where(FleetLink.owner_id==owner.id).order_by(FleetLink.tablet_id)).all()
 tablet_ids=[t.id for t,_,_,_ in rows]
 latest_violations={}
 if tablet_ids:
  # One grouped indexed lookup per linked forklift, never a fixed global event
  # window that could hide a quieter forklift's most recent actual violation.
  violation_kinds=(Event.kind.like('DMS_%') | Event.kind.like('HUMAN%') |
    Event.kind.like('OVERSPEED%') | Event.kind.like('FRONT_HUMAN%') |
    Event.kind.like('REVERSE_HUMAN%') | Event.kind.in_([
     'NO_DRIVER','DROWSINESS','FATIGUE','YAWNING','DISTRACTION',
     'PHONE_USE','SMOKING','NO_SEATBELT','CAMERA_BLOCKED',
     'SEATBELT_MISSING','FORKLIFT_STOP','FORKLIFT_STOP_EST']))
  last_ids=(select(Event.tablet_id,func.max(Event.id).label('latest_id'))
    .where(Event.tablet_id.in_(tablet_ids),violation_kinds)
    .group_by(Event.tablet_id).subquery())
  recent=db.scalars(select(Event).join(last_ids,Event.id==last_ids.c.latest_id)).all()
  for ev in recent:
   if ev.tablet_id not in latest_violations:
    latest_violations[ev.tablet_id]={'id':ev.id,'kind':ev.kind,'detail':ev.detail,
       'at':iso(ev.created_at),'shift_id':ev.shift_id}
 result=[]
 for t, enabled, role, p in rows:
  ok=not t.revoked and t.expires_at is not None and t.expires_at.replace(tzinfo=dt.timezone.utc)+LICENSE_GRACE>now()
  result.append({"tablet_id":t.id,"name":t.name,"license_active":ok,
    "online":bool(p and (now()-p.seen_at.replace(tzinfo=dt.timezone.utc)).total_seconds()<60),
    "last_seen":iso(p.seen_at) if p else None,
    "driver_id":p.driver_id if p else "","speed_kmh":p.speed_kmh if p else "",
    "location":p.location if p else "","access_enabled":bool(enabled and role=='admin'),
    "shift_active":bool(p and p.shift_id and (now()-p.seen_at.replace(tzinfo=dt.timezone.utc)).total_seconds()<40),
    "shift_status":"active" if p and p.shift_id and (now()-p.seen_at.replace(tzinfo=dt.timezone.utc)).total_seconds()<40 else "inactive_or_unconfirmed",
    "latest_violation":latest_violations.get(t.id)})
 return {"tablets":result}

def fleet_packet_sync(token: str):
 """Authenticate each cycle so revoked/expired sessions lose realtime access."""
 with SessionLocal() as db:
  owner=fleet_guard(auth=token,db=db)
  result=fleet_tablets(owner=owner,db=db)
  return {'type':'fleet_overview','tablets':result['tablets']}

@app.websocket('/api/v1/fleet/live')
async def fleet_live_socket(websocket: WebSocket):
 await websocket.accept()
 try:
  auth=await asyncio.wait_for(websocket.receive_json(),timeout=10)
  token=str(auth.get('token',''))
  if not token or len(token)>256:
   await websocket.close(code=1008);return
  previous=None
  while True:
   try:packet=await run_in_threadpool(fleet_packet_sync,token)
   except HTTPException:
    await websocket.close(code=1008);return
   packed=json.dumps(packet,sort_keys=True,default=str)
   if packed!=previous:
    await websocket.send_text(packed)
    previous=packed
   # Detect browser/app disconnect promptly even when telemetry does not change.
   # A periodic receive timeout is normal; client frames are ignored after auth.
   try:await asyncio.wait_for(websocket.receive_text(),timeout=1)
   except asyncio.TimeoutError:pass
 except (WebSocketDisconnect,asyncio.TimeoutError):pass
 except Exception:
  import logging;logging.getLogger('heshtab.fleet.live').exception('Fleet WS failure')
  try:await websocket.close(code=1011)
  except Exception:pass

@app.delete('/api/v1/fleet/tablets/{tablet_id}')
def fleet_unlink(tablet_id:str,owner=Depends(fleet_guard),db:Session=Depends(session)):
 link=db.scalar(select(FleetLink).where(FleetLink.owner_id==owner.id,FleetLink.tablet_id==tablet_id))
 if not link:raise HTTPException(404,"Not linked")
 db.delete(link);return {"ok":True}

@app.post('/api/v1/fleet/logout')
def fleet_logout(auth:str=Depends(get_bearer),owner=Depends(fleet_guard),db:Session=Depends(session)):
 f=db.scalar(select(FleetSession).where(FleetSession.token_digest==digest(auth)))
 if f:db.delete(f)
 return {"ok":True}

@app.delete('/api/v1/remote/users/{username}')
def remote_remove_driver(username:str,ctx=Depends(remote_guard),db:Session=Depends(session)):
 a=db.scalar(select(Account).where(Account.tablet_id==ctx[0],Account.username==username))
 if not a:raise HTTPException(404,"Unknown driver")
 if a.role!='driver':raise HTTPException(403,"Cannot remove admin")
 a.enabled=False
 db.query(LoginToken).filter(LoginToken.account_id==a.id).delete(synchronize_session=False)
 remote_audit(db,ctx[0],"REMOTE_DRIVER_DISABLE",username)
 return {"ok":True,"disabled":True,"note":"Disabled; historical events retained"}

class RemoteCommandInput(BaseModel):
 action:Literal['set_recording','request_call','request_snapshot','refresh_evidence','deliver_evidence']
 enabled:Optional[bool]=None
 slot:Optional[int]=Field(default=None,ge=1,le=30)
 camera:Optional[int]=Field(default=None,ge=1,le=4)
 media_id:Optional[str]=Field(default=None,pattern=r'^[a-f0-9]{32}v?$')
 kind:Optional[Literal['video','snapshot']]=None

@app.post('/api/v1/remote/commands')
def remote_command(body:RemoteCommandInput,ctx=Depends(remote_guard),db:Session=Depends(session)):
 args={}
 if body.action=='set_recording':
  if body.enabled is None:raise HTTPException(422,"enabled required")
  args={'enabled':body.enabled}
 elif body.action=='request_call':
  if body.slot is None:raise HTTPException(422,"Saved contact slot required")
  approved=db.scalar(select(AuthorizedContact).where(AuthorizedContact.tablet_id==ctx[0],AuthorizedContact.slot==body.slot))
  if approved is None:raise HTTPException(403,"Contact not approved for this forklift")
  args={'slot':body.slot,'requires_local_confirmation':True}
 elif body.action=='refresh_evidence':
  args={}
 elif body.action=='deliver_evidence':
  if not body.media_id or not body.kind:raise HTTPException(422,"Evidence selection required")
  with EVIDENCE_LOCK:
   meta=db.get(EvidenceMetadata,body.media_id)
   if not meta or meta.tablet_id!=ctx[0] or meta.kind!=body.kind:
    raise HTTPException(404,"Evidence not registered for this forklift.")
  args={'media_id':body.media_id,'kind':body.kind}
 else:
  if body.camera is None:raise HTTPException(422,"Camera number required")
  args={'camera':body.camera}
 row=DeviceCommand(tablet_id=ctx[0],action=body.action,args_json=json.dumps(args),created_at=now())
 db.add(row);db.flush()
 remote_audit(db,ctx[0],'REMOTE_COMMAND_REQUEST',body.action)
 return {'command_id':row.id,'status':'pending','note':'Request queued, not yet executed'}

@app.get('/api/v1/remote/commands')
def remote_commands(ctx=Depends(remote_guard),db:Session=Depends(session)):
 rows=db.scalars(select(DeviceCommand).where(DeviceCommand.tablet_id==ctx[0]).order_by(DeviceCommand.id.desc()).limit(50)).all()
 return {'commands':[{'id':r.id,'action':r.action,'created_at':iso(r.created_at),'status':r.status,'result':r.result} for r in rows]}

@app.get('/api/v1/device/commands')
def device_commands(tid=Depends(device_guard),db:Session=Depends(session)):
 rows=db.scalars(select(DeviceCommand).where(DeviceCommand.tablet_id==tid,DeviceCommand.status=='pending').order_by(DeviceCommand.id).limit(20)).all()
 # At-most-once dispatch: do not replay a call request when its acknowledgement is lost.
 for r in rows:r.status='dispatched'
 db.flush()
 return {'commands':[{'id':r.id,'action':r.action,'args':json.loads(r.args_json)} for r in rows]}

class CommandAck(BaseModel):
 status:Literal['completed','rejected','unsupported','failed']
 result:str=Field(default='',max_length=240)
@app.post('/api/v1/device/commands/{command_id}/ack')
def device_ack(command_id:int,body:CommandAck,tid=Depends(device_guard),db:Session=Depends(session)):
 row=db.scalar(select(DeviceCommand).where(DeviceCommand.id==command_id,DeviceCommand.tablet_id==tid))
 if not row:raise HTTPException(404,"Command not found")
 if row.status in ('pending','dispatched'):
  row.status=body.status;row.result=body.result;row.completed_at=now()
 return {'ok':True,'status':row.status}


class SnapshotUpload(BaseModel):
 camera:int=Field(ge=1,le=4)
 jpeg_base64:str=Field(min_length=8,max_length=160000)

# V10.2: Optional Redis-only, short-lived multi-worker snapshot cache.
# Redis keys expire automatically; no media is stored in Postgres or persistent files.
# Production: use a dedicated Redis with persistence (AOF/RDB) DISABLED and TLS.
# Without Redis, single-process in-memory fallback is used for local testing only.
SNAPSHOT_CACHE={}
SNAPSHOT_CACHE_LOCK=threading.RLock()
SNAPSHOT_CACHE_TTL=120.0
VIOLATION_IMAGE_CACHE={}
REDIS_URL=os.getenv('HESHTAB_TRANSIENT_REDIS_URL','').strip()
REDIS_PREFIX='heshtab:ephemeral:v1:'
REDIS_CLIENT=None
if REDIS_URL:
 try:
  import redis
  REDIS_CLIENT=redis.Redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=3,
                                   health_check_interval=30, decode_responses=False)
  REDIS_CLIENT.ping()
 except Exception as ex:
  raise RuntimeError('HESHTAB_TRANSIENT_REDIS_URL configured but unavailable') from ex

def _cache_key(kind,tablet_id,identity):
 # Tablet IDs and media keys must not be used directly as Redis key components.
 digest=hashlib.sha256(f'{kind}:{tablet_id}:{identity}'.encode('utf-8')).hexdigest()
 return REDIS_PREFIX+digest

def _put_frame(kind,tablet_id,identity,frame):
 if REDIS_CLIENT is not None:
  REDIS_CLIENT.setex(_cache_key(kind,tablet_id,identity), int(SNAPSHOT_CACHE_TTL),frame)
  return
 with SNAPSHOT_CACHE_LOCK:
  cache=SNAPSHOT_CACHE if kind=='live' else VIOLATION_IMAGE_CACHE
  if len(cache)>=64:
   expired=[key for key,row in cache.items() if time.monotonic()-row[1]>SNAPSHOT_CACHE_TTL]
   for key in expired:cache.pop(key,None)
   while len(cache)>=64:cache.pop(next(iter(cache)))
  cache[(tablet_id,identity)]=(frame,time.monotonic(),now())

def _get_frame(kind,tablet_id,identity):
 if REDIS_CLIENT is not None:
  return REDIS_CLIENT.get(_cache_key(kind,tablet_id,identity))
 with SNAPSHOT_CACHE_LOCK:
  cache=SNAPSHOT_CACHE if kind=='live' else VIOLATION_IMAGE_CACHE
  row=cache.get((tablet_id,identity))
  if row is None:return None
  if time.monotonic()-row[1]>SNAPSHOT_CACHE_TTL:
   cache.pop((tablet_id,identity),None)
   return None
  return row[0]

def put_transient_snapshot(tablet_id,camera,frame):
 _put_frame('live',tablet_id,camera,frame)

def get_transient_snapshot(tablet_id,camera):
 frame=_get_frame('live',tablet_id,camera)
 return (frame,None,now()) if frame is not None else None

@app.post('/api/v1/device/snapshot')
def device_snapshot(body:SnapshotUpload,tid=Depends(device_guard),db:Session=Depends(session)):
 try:frame=base64.b64decode(body.jpeg_base64,validate=True)
 except (ValueError,binascii.Error):raise HTTPException(422,"Invalid JPEG encoding")
 if len(frame)>120000 or len(frame)<40 or not frame.startswith(b'\xff\xd8\xff') or not frame.endswith(b'\xff\xd9'):
  raise HTTPException(422,"JPEG invalid or over 120KB")
 put_transient_snapshot(tid,body.camera,frame)
 return {'ok':True,'camera':body.camera,'captured_at':iso(now()),'storage':'transient-redis' if REDIS_CLIENT is not None else 'transient-memory'}

# V10: violation metadata is retained, while JPEG evidence remains on the tablet SD card.
# Never expose frame bytes on public unauthenticated URLs.
class ViolationSnapshotUpload(BaseModel):
 media_id:str=Field(pattern=r"^[a-f0-9]{32}$")
 camera:int=Field(ge=1,le=4)
 event:str=Field(min_length=1,max_length=80)
 jpeg_base64:str=Field(min_length=8,max_length=650000)
 timestamp_ms:int
 shift_id:str=Field(default="",max_length=64)
 driver_id:str=Field(default="",max_length=64)

@app.post('/api/v1/device/violation-snapshots')
def upload_violation_snapshot(body:ViolationSnapshotUpload,tid=Depends(device_guard),db:Session=Depends(session)):
 # Legacy upload contract accepted during rollout; never retain JPEG bytes in Postgres.
 # Reject malformed data without causing a large persistent binary write.
 try: frame=base64.b64decode(body.jpeg_base64,validate=True)
 except (ValueError,binascii.Error):raise HTTPException(422,"Invalid JPEG")
 if not (40<=len(frame)<=450000 and frame[:3]==b'\xff\xd8\xff' and frame[-2:]==b'\xff\xd9'):
  raise HTTPException(422,"JPEG invalid or too large")
 _put_frame('violation',tid,body.media_id,frame)
 existing=db.get(ViolationSnapshot,body.media_id)
 if existing:
  if existing.tablet_id!=tid:raise HTTPException(409,"Media ID belongs to another device")
  return {'ok':True,'duplicate':True,'storage':'metadata-only'}
 presence=db.get(DevicePresence,tid)
 driver=body.driver_id or (presence.driver_id if presence else '')
 db.add(ViolationSnapshot(media_id=body.media_id,tablet_id=tid,camera=body.camera,
  event=body.event,driver_id=driver,shift_id=body.shift_id,
  frame=b'',captured_at=safe_ts(body.timestamp_ms)))
 return {'ok':True,'duplicate':False,'storage':'metadata-only'}

@app.get('/api/v1/remote/violation-snapshots')
def remote_violation_snapshots(day:str='',driver:str='',limit:int=50,ctx=Depends(remote_guard),db:Session=Depends(session)):
 if not 1<=limit<=100:raise HTTPException(422,'Invalid limit')
 stmt=select(ViolationSnapshot).options(defer(ViolationSnapshot.frame)).where(ViolationSnapshot.tablet_id==ctx[0])
 if day:
  try: d=dt.date.fromisoformat(day)
  except ValueError:raise HTTPException(422,'Invalid date')
  start=dt.datetime.combine(d,dt.time.min,tzinfo=dt.timezone.utc)
  stmt=stmt.where(ViolationSnapshot.captured_at>=start,ViolationSnapshot.captured_at<start+dt.timedelta(days=1))
 if driver:stmt=stmt.where(ViolationSnapshot.driver_id==driver)
 rows=db.scalars(stmt.order_by(ViolationSnapshot.captured_at.desc()).limit(limit)).all()
 return {'items':[{'id':x.media_id,'event':x.event,'camera':x.camera,'driver':x.driver_id,
  'shift_id':x.shift_id,'at':iso(x.captured_at),'kind':'snapshot'} for x in rows]}

@app.get('/api/v1/remote/violation-snapshots/{media_id}')
def remote_violation_snapshot(media_id:str,ctx=Depends(remote_guard),db:Session=Depends(session)):
 row=db.get(ViolationSnapshot,media_id)
 if not row or row.tablet_id!=ctx[0]:raise HTTPException(404,'Snapshot unavailable')
 frame=_get_frame('violation',ctx[0],media_id) or row.frame
 if not frame:raise HTTPException(410,'Open this snapshot from Violation Evidence while the forklift is online')
 return {'id':row.media_id,'event':row.event,'driver':row.driver_id,'camera':row.camera,
  'at':iso(row.captured_at),'jpeg_base64':base64.b64encode(frame).decode('ascii')}

@app.get('/api/v1/remote/snapshot/{camera}')
def remote_snapshot(camera:int,ctx=Depends(remote_guard)):
 if camera<1 or camera>4:raise HTTPException(422,"Camera number 1..4")
 row=get_transient_snapshot(ctx[0],camera)
 if row is None:raise HTTPException(404,"No recent on-demand frame: request fresh snapshot; tablet must be online")
 frame,_,captured_at=row
 return {'camera':camera,'captured_at':iso(captured_at),'jpeg_base64':base64.b64encode(frame).decode('ascii'),'storage':'transient-redis' if REDIS_CLIENT is not None else 'transient-memory'}



# On-demand media relay. All bytes are transient process memory and expire rapidly.
# Single worker recommended; no Redis or object storage used. Loss on deploy is expected.
EVIDENCE_LOCK=threading.RLock()
EVIDENCE_LISTS={}
EVIDENCE_TRANSFERS={}
EVIDENCE_MAX_BYTES=48*1024*1024
EVIDENCE_TTL=20*60

def evidence_gc():
 current=time.monotonic()
 for key,row in list(EVIDENCE_TRANSFERS.items()):
  if current-row['touched']>EVIDENCE_TTL: EVIDENCE_TRANSFERS.pop(key,None)
 for tid,row in list(EVIDENCE_LISTS.items()):
  if current-row['touched']>3600:EVIDENCE_LISTS.pop(tid,None)

class EvidenceItem(BaseModel):
 id:str=Field(pattern=r'^[a-f0-9]{32}v?$')
 kind:Literal['snapshot','video']
 camera:int=Field(ge=1,le=4)
 timestamp_ms:int=Field(gt=1500000000000)
 size:int=Field(ge=0,le=EVIDENCE_MAX_BYTES)
 event:str=Field(max_length=80)

class EvidenceCatalog(BaseModel):
 items:list[EvidenceItem]=Field(max_length=200)

@app.post('/api/v1/device/evidence/catalog')
def device_evidence_catalog(data:EvidenceCatalog,tid=Depends(device_guard),db:Session=Depends(session)):
 # Persist metadata only. Video/image bytes always remain on the tablet SD card.
 incoming={i.id for i in data.items}
 old=db.scalars(select(EvidenceMetadata).where(EvidenceMetadata.tablet_id==tid)).all()
 for row in old:
  if row.media_id not in incoming:db.delete(row)
 for item in data.items:
  row=db.get(EvidenceMetadata,item.id)
  if row and row.tablet_id!=tid:raise HTTPException(409,'Evidence identifier conflict')
  if not row:
   row=EvidenceMetadata(media_id=item.id,tablet_id=tid)
   db.add(row)
  row.kind=item.kind
  row.camera=item.camera
  row.timestamp_ms=str(item.timestamp_ms)
  row.size_bytes=item.size
  row.event=item.event
  row.last_synced=now()
 db.flush()
 with EVIDENCE_LOCK:
  evidence_gc()
  EVIDENCE_LISTS[tid]={'items':[i.model_dump() for i in data.items], 'touched':time.monotonic()}
 return {'ok':True,'count':len(data.items)}

@app.get('/api/v1/remote/evidence')
def remote_evidence(ctx=Depends(remote_guard),db:Session=Depends(session)):
 rows=db.scalars(select(EvidenceMetadata).where(EvidenceMetadata.tablet_id==ctx[0])
                  .order_by(EvidenceMetadata.timestamp_ms.desc()).limit(200)).all()
 return {'items':[{'id':r.media_id,'kind':r.kind,'camera':r.camera,
                   'timestamp_ms':int(r.timestamp_ms),'size':r.size_bytes,'event':r.event}
                  for r in rows], 'available':True,
         'note':'Original media remains on the forklift SD card. The forklift must be online to retrieve it.'}

class EvidenceBegin(BaseModel):
 kind:Literal['snapshot','video']
 size:int=Field(gt=0,le=EVIDENCE_MAX_BYTES)
 sha256:str=Field(pattern=r'^[a-f0-9]{64}$')

@app.post('/api/v1/device/evidence/{media_id}/begin')
def evidence_begin(media_id:str,body:EvidenceBegin,tid=Depends(device_guard),db:Session=Depends(session)):
 if not re.fullmatch(r'[a-f0-9]{32}v?',media_id):raise HTTPException(404,'Invalid media ID')
 with EVIDENCE_LOCK:
  evidence_gc()
  listed=db.get(EvidenceMetadata,media_id)
  if not listed or listed.tablet_id!=tid or listed.kind!=body.kind:
   raise HTTPException(403,'Media not registered by this device')
  if len(EVIDENCE_TRANSFERS)>=2 and (tid,media_id) not in EVIDENCE_TRANSFERS:
   raise HTTPException(429,'Too many active transfers')
  EVIDENCE_TRANSFERS[(tid,media_id)]={'kind':body.kind,'size':body.size,'sha256':body.sha256,'data':bytearray(),'next':0,'ready':False,'touched':time.monotonic()}
 return {'ok':True}

class EvidenceChunk(BaseModel):
 index:int=Field(ge=0,le=2000)
 data:str=Field(min_length=4,max_length=90000)

@app.post('/api/v1/device/evidence/{media_id}/chunk')
def evidence_chunk(media_id:str,body:EvidenceChunk,tid=Depends(device_guard)):
 try:raw=base64.b64decode(body.data,validate=True)
 except (ValueError,binascii.Error):raise HTTPException(422,'Invalid chunk')
 if not raw or len(raw)>49152:raise HTTPException(413,'Chunk too large')
 with EVIDENCE_LOCK:
  row=EVIDENCE_TRANSFERS.get((tid,media_id))
  if not row or row['ready']:raise HTTPException(404,'Transfer not active')
  if body.index!=row['next']:raise HTTPException(409,'Unexpected chunk order')
  if len(row['data'])+len(raw)>row['size']:raise HTTPException(413,'Payload exceeds requested size')
  row['data'].extend(raw);row['next']+=1;row['touched']=time.monotonic()
 return {'ok':True,'next':row['next']}

@app.post('/api/v1/device/evidence/{media_id}/complete')
def evidence_complete(media_id:str,tid=Depends(device_guard)):
 with EVIDENCE_LOCK:
  row=EVIDENCE_TRANSFERS.get((tid,media_id))
  if not row:raise HTTPException(404,'Transfer not found')
  if len(row['data'])!=row['size'] or hashlib.sha256(row['data']).hexdigest()!=row['sha256']:
   EVIDENCE_TRANSFERS.pop((tid,media_id),None)
   raise HTTPException(422,'Media verification failed')
  row['ready']=True;row['touched']=time.monotonic()
 return {'ok':True}

@app.get('/api/v1/remote/evidence/{media_id}/status')
def evidence_status(media_id:str,ctx=Depends(remote_guard)):
 with EVIDENCE_LOCK:
  evidence_gc()
  row=EVIDENCE_TRANSFERS.get((ctx[0],media_id))
  if not row:return {'state':'waiting'}
  return {'state':'ready' if row['ready'] else 'transferring','received':len(row['data']),'size':row['size']}

@app.get('/api/v1/remote/evidence/{media_id}/file')
def evidence_file(media_id:str,ctx=Depends(remote_guard)):
 with EVIDENCE_LOCK:
  evidence_gc()
  row=EVIDENCE_TRANSFERS.get((ctx[0],media_id))
  if not row or not row['ready']:raise HTTPException(404,'Media not ready')
  media='image/jpeg' if row['kind']=='snapshot' else 'video/mp4'
  suffix='jpg' if row['kind']=='snapshot' else 'mp4'
  payload=bytes(row['data'])
 return Response(payload,media_type=media,headers={'Cache-Control':'private, no-store','Content-Disposition':f'inline; filename="evidence-{media_id}.{suffix}"','X-Content-Type-Options':'nosniff'})


# V4: Short-lived, tablet-scoped playback tickets. Content remains in short-lived
# process memory only; originals stay on removable tablet storage.
EVIDENCE_VIEW_TICKETS = {}
EVIDENCE_VIEW_LOCK = threading.RLock()
EVIDENCE_TICKET_TTL = 15*60

class EvidenceTicketInput(BaseModel):
    kind: Literal["video", "snapshot"]

@app.post("/api/v1/remote/evidence/{media_id}/view-ticket")
def remote_evidence_view_ticket(media_id: str, body: EvidenceTicketInput,
                                ctx=Depends(remote_guard)):
    if not re.fullmatch(r"[a-f0-9]{32}v?", media_id):
        raise HTTPException(404, "Invalid media ID")
    with EVIDENCE_LOCK:
        evidence_gc()
        item = EVIDENCE_TRANSFERS.get((ctx[0], media_id))
        if not item or not item["ready"] or item["kind"] != body.kind:
            raise HTTPException(404, "Media is not ready")
    ticket = secrets.token_urlsafe(36)
    with EVIDENCE_VIEW_LOCK:
        current = time.monotonic()
        for k, v in list(EVIDENCE_VIEW_TICKETS.items()):
            if current > v["expires"]:
                EVIDENCE_VIEW_TICKETS.pop(k, None)
        EVIDENCE_VIEW_TICKETS[digest(ticket)] = {
            "tablet_id": ctx[0], "media_id": media_id,
            "kind": body.kind, "expires": current + EVIDENCE_TICKET_TTL,
        }
    return {"url": f"/api/v1/media/view/{ticket}",
            "expires_in_seconds": EVIDENCE_TICKET_TTL,
            "kind": body.kind, "ready": True}

@app.get("/api/v1/media/view/{ticket}")
def remote_view_media(ticket: str, request: Request):
    # This URL contains an unguessable, short-lived ticket and must not be logged,
    # cached or shared. Validating the original bearer occurs at ticket issuance.
    if not 32 <= len(ticket) <= 96:
        raise HTTPException(404, "Media unavailable")
    with EVIDENCE_VIEW_LOCK:
        entry = EVIDENCE_VIEW_TICKETS.get(digest(ticket))
        if not entry or time.monotonic() >= entry["expires"]:
            raise HTTPException(404, "Media link expired")
    with EVIDENCE_LOCK:
        evidence_gc()
        item = EVIDENCE_TRANSFERS.get((entry["tablet_id"], entry["media_id"]))
        if not item or not item["ready"] or item["kind"] != entry["kind"]:
            raise HTTPException(404, "Media unavailable")
        body = bytes(item["data"])
    total = len(body)
    media_type = "video/mp4" if entry["kind"] == "video" else "image/jpeg"
    headers = {
        "Cache-Control": "private, no-store, max-age=0",
        "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff",
        "Accept-Ranges": "bytes",
        "Referrer-Policy": "no-referrer",
        "Content-Disposition": "inline",
    }
    range_header = request.headers.get("range")
    if range_header:
        # Single byte ranges only; browser seeks are supported.
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
        if not match or (not match.group(1) and not match.group(2)) or len(match.group(1)) > 18 or len(match.group(2)) > 18:
            return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{total}"})
        if not match.group(1):
            suffix = int(match.group(2))
            if suffix <= 0:
                return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{total}"})
            start = max(0, total - suffix)
            end = total - 1
        else:
            start = int(match.group(1))
            end = int(match.group(2)) if match.group(2) else total - 1
        if start >= total or start > end:
            return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{total}"})
        end = min(end, total - 1)
        headers.update({"Content-Range": f"bytes {start}-{end}/{total}",
                        "Content-Length": str(end - start + 1)})
        return Response(content=body[start:end+1], status_code=206,
                        media_type=media_type, headers=headers)
    headers["Content-Length"] = str(total)
    return Response(content=body, media_type=media_type, headers=headers)


def live_packet_sync(token:str,tablet_id:str):
 """Short-lived ORM sessions executed in a worker thread, off the ASGI event loop."""
 with SessionLocal() as db:
  remote_guard(auth=token,tablet_scope=tablet_id,db=db)
  presence=db.get(DevicePresence,tablet_id)
  if presence:
   seen=presence.seen_at.replace(tzinfo=dt.timezone.utc)
   status={"online":(now()-seen).total_seconds()<60,
           "driver_id":presence.driver_id,"speed_kmh":presence.speed_kmh,
           "location":presence.location,
           "coordinates":parse_location_coordinates(presence.location),
           "plc_status":presence.plc_status,"last_seen":iso(presence.seen_at)}
  else:status={"online":False}
  latest=db.scalars(select(DeviceCommand).where(DeviceCommand.tablet_id==tablet_id).order_by(DeviceCommand.id.desc()).limit(1)).first()
  latest_event=db.scalars(select(Event).where(Event.tablet_id==tablet_id).order_by(Event.id.desc()).limit(1)).first()
  latest_photo=db.scalars(select(ViolationSnapshot).options(defer(ViolationSnapshot.frame)).where(ViolationSnapshot.tablet_id==tablet_id).order_by(ViolationSnapshot.captured_at.desc()).limit(1)).first()
  count=db.scalar(select(func.count()).select_from(EvidenceMetadata).where(EvidenceMetadata.tablet_id==tablet_id)) or 0
  packet={"type":"fleet_status","tablet_id":tablet_id,"status":status,
    "evidence_count":count,
    "latest_command":{"id":latest.id,"status":latest.status} if latest else None,
    "latest_event":{"id":latest_event.id,"kind":latest_event.kind,"detail":latest_event.detail,"at":iso(latest_event.created_at)} if latest_event else None,
    "latest_snapshot":{"id":latest_photo.media_id,"at":iso(latest_photo.captured_at)} if latest_photo else None}
 with EVIDENCE_LOCK:
  evidence_gc()
  packet["transfers"]=[{"id":key[1],"state":"ready" if info["ready"] else "transferring",
        "received":len(info["data"]),"size":info["size"]}
        for key,info in EVIDENCE_TRANSFERS.items() if key[0]==tablet_id]
 return packet

@app.websocket("/api/v1/remote/live")
async def remote_live_socket(websocket:WebSocket):
 await websocket.accept()
 try:
  auth_message=await asyncio.wait_for(websocket.receive_json(),timeout=10)
  token=str(auth_message.get("token",""))
  tablet_id=str(auth_message.get("tablet_id",""))
  if not token or not valid_tablet(tablet_id):
   await websocket.close(code=1008);return
  previous=None
  while True:
   try:
    packet=await run_in_threadpool(live_packet_sync,token,tablet_id)
   except HTTPException:
    await websocket.close(code=1008);return
   text=json.dumps(packet,sort_keys=True,default=str)
   if text!=previous:
    await websocket.send_text(text)
    previous=text
   # Detect browser/app disconnect promptly even when telemetry does not change.
   # A periodic receive timeout is normal; client frames are ignored after auth.
   try:await asyncio.wait_for(websocket.receive_text(),timeout=1)
   except asyncio.TimeoutError:pass
 except (WebSocketDisconnect,asyncio.TimeoutError):pass
 except Exception:
  import logging;logging.getLogger("heshtab.live").exception("Live telemetry socket failed")
  try:await websocket.close(code=1011)
  except Exception:pass

# V6: Contacts controlled exclusively by superadmin, scoped per forklift.
# Remote operators receive names and slots, never the SIM phone numbers.
class ApprovedContactInput(BaseModel):
 slot:int=Field(ge=1,le=30)
 name:str=Field(min_length=1,max_length=80)
 phone:str=Field(pattern=r"^\+?[0-9]{7,15}$")

@app.get("/api/v1/superadmin/tablets/{tablet_id}/contacts")
def root_list_contacts(tablet_id:str,db:Session=Depends(session),_=Depends(root_guard)):
 if not db.get(Tablet,tablet_id):raise HTTPException(404,"Forklift not found")
 records=db.scalars(select(AuthorizedContact).where(AuthorizedContact.tablet_id==tablet_id).order_by(AuthorizedContact.slot)).all()
 # Full numbers are visible ONLY with superadmin authentication, never fleet admin.
 return {"contacts":[{"slot":r.slot,"name":r.display_name,"phone":CONTACT_CIPHER.decrypt(r.phone_ciphertext.encode()).decode()} for r in records]}

@app.put("/api/v1/superadmin/tablets/{tablet_id}/contacts")
def root_put_contact(tablet_id:str,body:ApprovedContactInput,db:Session=Depends(session),_=Depends(root_guard)):
 if not db.get(Tablet,tablet_id):raise HTTPException(404,"Forklift not found")
 rec=db.scalar(select(AuthorizedContact).where(AuthorizedContact.tablet_id==tablet_id,AuthorizedContact.slot==body.slot))
 if rec is None:
  rec=AuthorizedContact(tablet_id=tablet_id,slot=body.slot);db.add(rec)
 rec.display_name=body.name.strip()
 rec.phone_ciphertext=CONTACT_CIPHER.encrypt(body.phone.encode()).decode()
 remote_audit(db,tablet_id,"ROOT_CALL_CONTACT_UPDATE",f"Approved slot {body.slot}")
 return {"ok":True,"slot":body.slot,"name":rec.display_name}

@app.delete("/api/v1/superadmin/tablets/{tablet_id}/contacts/{slot}")
def root_delete_contact(tablet_id:str,slot:int,db:Session=Depends(session),_=Depends(root_guard)):
 rec=db.scalar(select(AuthorizedContact).where(AuthorizedContact.tablet_id==tablet_id,AuthorizedContact.slot==slot))
 if rec is None:raise HTTPException(404,"Contact not found")
 db.delete(rec);remote_audit(db,tablet_id,"ROOT_CALL_CONTACT_REMOVE",f"Slot {slot}")
 return {"ok":True}

@app.get("/api/v1/device/approved-contacts")
def device_approved_contacts(tid=Depends(device_guard),db:Session=Depends(session)):
 records=db.scalars(select(AuthorizedContact).where(AuthorizedContact.tablet_id==tid).order_by(AuthorizedContact.slot)).all()
 return {"managed":True,"contacts":[{"slot":r.slot,"name":r.display_name,
             "phone":CONTACT_CIPHER.decrypt(r.phone_ciphertext.encode()).decode()} for r in records]}

@app.get("/api/v1/remote/approved-contacts")
def remote_approved_contacts(ctx=Depends(remote_guard),db:Session=Depends(session)):
 records=db.scalars(select(AuthorizedContact).where(AuthorizedContact.tablet_id==ctx[0]).order_by(AuthorizedContact.slot)).all()
 return {"contacts":[{"slot":r.slot,"name":r.display_name} for r in records],
         "note":"Calls require operator confirmation and supported tablet SIM firmware"}

@app.get('/api/v1/remote/driver-activity')
def remote_driver_activity(day:str='',driver:str='',limit:int=400,ctx=Depends(remote_guard),db:Session=Depends(session)):
 """Per-forklift immutable activity audit: login, shift, checklist, DMS, human, speed and safety events."""
 if not 1<=limit<=500:raise HTTPException(422,'Invalid limit')
 stmt=select(Event).where(Event.tablet_id==ctx[0])
 if day:
  try: d=dt.date.fromisoformat(day)
  except ValueError:raise HTTPException(422,'Invalid date')
  start=dt.datetime.combine(d,dt.time.min,tzinfo=dt.timezone.utc)-dt.timedelta(hours=5,minutes=30)
  stmt=stmt.where(Event.created_at>=start,Event.created_at<start+dt.timedelta(days=1))
 mappings={r.shift_id:r.driver_id for r in db.scalars(select(DriverShiftMap).where(DriverShiftMap.tablet_id==ctx[0])).all()}
 records=[]
 for ev in db.scalars(stmt.order_by(Event.created_at.desc()).limit(1000)).all():
  name=mappings.get(ev.shift_id,'Unassigned')
  if name=='Unassigned' and ev.detail.startswith('Driver: '):name=ev.detail.split(' / ',1)[0][8:]
  if driver and name!=driver:continue
  records.append({'id':ev.event_uid,'at':iso(ev.created_at),'driver':name,'shift_id':ev.shift_id,
      'kind':ev.kind,'detail':ev.detail})
  if len(records)>=limit:break
 return {'events':records,'tablet_id':ctx[0],'timezone':'Asia/Kolkata',
         'note':'Events are the records submitted by the tablet; missing events may indicate offline synchronization pending.'}

@app.get("/api/v1/remote/driver-performance")
def remote_driver_performance(day:str,driver:str="",tz_offset_minutes:int=330,
    ctx=Depends(remote_guard),db:Session=Depends(session)):
 """Daily per-driver and per-forklift event-derived report. tz_offset_minutes=local UTC offset."""
 try: local_date=dt.date.fromisoformat(day)
 except ValueError:raise HTTPException(422,"Use YYYY-MM-DD")
 if abs((now().date()-local_date).days)>365:raise HTTPException(422,"Date outside supported range")
 if not (-720<=tz_offset_minutes<=840):raise HTTPException(422,"Invalid timezone offset")
 utc_start=dt.datetime.combine(local_date,dt.time.min,tzinfo=dt.timezone.utc)-dt.timedelta(minutes=tz_offset_minutes)
 utc_end=utc_start+dt.timedelta(days=1)
 shift_map={x.shift_id:x.driver_id for x in db.scalars(select(DriverShiftMap).where(DriverShiftMap.tablet_id==ctx[0])).all()}
 accounts={x.username for x in db.scalars(select(Account).where(Account.tablet_id==ctx[0],Account.role=="driver")).all()}
 accum={}
 def record(name):
  return accum.setdefault(name,{"driver":name,"dms":0,"human":0,"overspeed":0,"checklists":0,"checklist_passed":0,"stops":0,"speed":[]})
 events=db.scalars(select(Event).where(Event.tablet_id==ctx[0],Event.created_at>=utc_start,Event.created_at<utc_end)).all()
 for event in events:
  name=shift_map.get(event.shift_id,event.shift_id if event.shift_id in accounts else "Unassigned")
  if driver and name!=driver:continue
  row=record(name);kind=event.kind.upper()
  if kind.startswith("DMS_"):row["dms"]+=1
  elif "HUMAN" in kind:row["human"]+=1
  elif kind=="OVERSPEED":row["overspeed"]+=1
  elif kind.startswith("CHECKLIST"):
   row["checklists"]+=1
   if kind=="CHECKLIST_PASS":row["checklist_passed"]+=1
  elif kind in ("FORKLIFT_STOP","FORKLIFT_STOP_EST"):row["stops"]+=1
 samples=db.scalars(select(DriverSpeedSample).where(DriverSpeedSample.tablet_id==ctx[0],
           DriverSpeedSample.seen_at>=utc_start,DriverSpeedSample.seen_at<utc_end)).all()
 for sample in samples:
  if driver and sample.driver_id!=driver:continue
  record(sample.driver_id)["speed"].append(sample.speed_kmh)
 for name in accounts:
  if not driver or name==driver:record(name)
 # Use explicit shift start/end events for duration. Missing end events are NOT assumed.
 all_shift_events=db.scalars(select(Event).where(Event.tablet_id==ctx[0],
   Event.created_at>=utc_start-dt.timedelta(days=1),
   Event.created_at<utc_end+dt.timedelta(days=1),
   Event.kind.in_(['SHIFT_START','SHIFT_END'])).order_by(Event.created_at)).all()
 shift_windows={}
 for event in all_shift_events:
  if not event.shift_id:continue
  window=shift_windows.setdefault(event.shift_id,{})
  if event.kind=='SHIFT_START':window.setdefault('start',event.created_at)
  elif event.kind=='SHIFT_END':window.setdefault('end',event.created_at)
 durations={}
 for shift,window in shift_windows.items():
  start=window.get('start');end=window.get('end')
  if not start or not end or end<=start:continue
  clipped=max(0.0,(min(end,utc_end)-max(start,utc_start)).total_seconds())
  if clipped<=0:continue
  name=shift_map.get(shift)
  if name and (not driver or name==driver):
   old=durations.get(name,(0,0))
   durations[name]=(old[0]+round(clipped/60),old[1]+1)
 output=[]
 for name,row in sorted(accum.items()):
  samples=row.pop("speed")
  # A zero count is not evidence the DMS was operational throughout the shift.
  score=max(0,4-row["dms"])+max(0,2-row["human"])+max(0,2-row["overspeed"])+(2 if row["checklist_passed"] else 0)
  row.update({"score_provisional":score if (row["checklists"] or samples or row["dms"] or row["human"]) else None,
      "score_breakdown":{"dms_max":4,"human_max":2,"overspeed_max":2,"checklist_max":2},
      "min_speed_kmh":round(min(samples),2) if samples else None,
      "max_speed_kmh":round(max(samples),2) if samples else None,
      "avg_speed_kmh":round(sum(samples)/len(samples),2) if samples else None,
      "speed_samples":len(samples),"stop_count_observed":row["stops"]>0,
      "completed_shift_minutes":durations[name][0] if name in durations else None,
      "completed_shifts":durations[name][1] if name in durations else 0})
  output.append(row)
 return {"tablet_id":ctx[0],"day":day,"drivers":output,
  "notice":"Provisional event-based score, not a validated driver safety rating; no data does not prove safe operation. Stops are GPS estimates from observed speed transitions, not calibrated stop counts."}


DEVICE_ADMIN_AUTH_FAILURES={}
@app.post('/api/v1/device/admin-authorize')
def device_authorize_settings(body:Login,request:Request,tid=Depends(device_guard),db:Session=Depends(session)):
 """Validate the very same password as tablet login without opening a new session.
 Temporary settings authorization is maintained locally for two minutes.
 """
 key=(tid,body.username.strip(),request.client.host if request.client else '')
 count,previous=DEVICE_ADMIN_AUTH_FAILURES.get(key,(0,0))
 if count>=6 and time.time()-previous<300:
  raise HTTPException(429,'Too many attempts; retry later')
 account=db.scalar(select(Account).where(Account.tablet_id==tid,
   Account.username==body.username.strip(),Account.role=='admin',Account.enabled==True))
 if not account or not verify_pw(body.password,account):
  DEVICE_ADMIN_AUTH_FAILURES[key]=(count+1,time.time())
  raise HTTPException(401,'Administrator access denied')
 DEVICE_ADMIN_AUTH_FAILURES.pop(key,None)
 return {'ok':True,'role':'admin','username':account.username}
