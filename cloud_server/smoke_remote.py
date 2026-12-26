import os
os.environ.setdefault("SUPERADMIN_TOKEN","root_"+"r"*48)
os.environ.setdefault("LICENSE_KEY_PEPPER","pepper_"+"p"*48)
os.environ.setdefault("DATABASE_URL","sqlite:///./remote_smoke_local.sqlite3")
from fastapi.testclient import TestClient
from server import app
ROOT={"Authorization":"Bearer "+os.environ["SUPERADMIN_TOKEN"]}
def request(c,method,path,status=200,headers=None,json=None):
 r=c.request(method,path,headers=headers,json=json)
 assert r.status_code==status,(method,path,status,r.status_code,r.text[:600])
 return r.json()
with TestClient(app) as c:
 tablet=request(c,"POST","/api/v1/superadmin/tablets",headers=ROOT,json={"name":"Forklift-1"})["tablet_id"]
 lic=request(c,"POST",f"/api/v1/superadmin/tablets/{tablet}/license",headers=ROOT,json={"days":365})
 request(c,"POST",f"/api/v1/superadmin/tablets/{tablet}/users",headers=ROOT,
         json={"username":"chief","password":"ComplexAdminPass123","role":"admin","forklift":""})
 request(c,"POST",f"/api/v1/superadmin/tablets/{tablet}/users",headers=ROOT,
         json={"username":"driver","password":"ComplexDriverPass123","role":"driver","forklift":"FL-1"})
 request(c,"POST","/api/v1/remote/login",status=401,
         json={"tablet_id":tablet,"username":"driver","password":"ComplexDriverPass123"})
 request(c,"POST","/api/v1/remote/login",status=401,
         json={"tablet_id":tablet,"username":"chief","password":"wrong"})
 token=request(c,"POST","/api/v1/remote/login",
         json={"tablet_id":tablet,"username":"chief","password":"ComplexAdminPass123"})["session_token"]
 AUTH={"Authorization":"Bearer "+token}
 request(c,"GET","/api/v1/remote/me",headers=AUTH)
 assert request(c,"GET","/api/v1/remote/status",headers=AUTH)["online"] is False
 dev=request(c,"POST","/api/v1/device/activate",
    json={"tablet_id":tablet,"license_key":lic["license_key"],"device_fingerprint":"SAMPLEDEVICE123"})
 device_auth={"Authorization":"Bearer "+dev["device_token"]}
 request(c,"POST","/api/v1/device/heartbeat",headers=device_auth,json={
     "driver_id":"21","shift_id":"12","speed_kmh":13.7,
     "location":"Factory floor","plc_status":"PLC CONNECTED"})
 status=request(c,"GET","/api/v1/remote/status",headers=AUTH)
 assert status["online"] is True and status["plc_status"]=="PLC CONNECTED"
 request(c,"GET","/api/v1/remote/users",headers=AUTH)
 request(c,"POST","/api/v1/remote/users",headers=AUTH,status=403,
         json={"username":"newadmin","password":"SuperLongPassword123","role":"admin","forklift":""})
 request(c,"POST","/api/v1/remote/users",headers=AUTH,
         json={"username":"newdriver","password":"SuperLongPassword123","role":"driver","forklift":"F3"})
 request(c,"PUT","/api/v1/remote/users/newdriver/enabled",headers=AUTH,json={"enabled":False})
 request(c,"GET","/api/v1/remote/checklist",headers=AUTH)
 item=request(c,"POST","/api/v1/remote/checklist",headers=AUTH,json={"label":"Seat inspection"})
 request(c,"DELETE",f"/api/v1/remote/checklist/{item['id']}",headers=AUTH)
 config=request(c,"GET","/api/v1/remote/config",headers=AUTH)
 caps=request(c,"GET","/api/v1/remote/capabilities",headers=AUTH)
 assert "dms.dms_8" in caps["settings"]
 assert "contacts.phone5" not in caps["settings"]
 assert "ai.zone_2" in caps["settings"]
 request(c,"PATCH","/api/v1/remote/config",headers=AUTH,json={
   "version":config["version"],"settings":{"ai.confidence":0.62,
    "ai.zone_2":"0.1,0.1;0.8,0.1;0.8,0.9",
    "dms.dms_4":True,"dms.dwell_seconds_4":4,
    "welcome.message":"Welcome %s"}})
 request(c,"PATCH","/api/v1/remote/config",headers=AUTH,status=409,
         json={"version":config["version"],"settings":{"speed_limit":16}})
 config=request(c,"GET","/api/v1/remote/config",headers=AUTH)
 request(c,"PATCH","/api/v1/remote/config",headers=AUTH,status=422,
         json={"version":config["version"],"settings":{"plc_override":True}})
 request(c,"PATCH","/api/v1/remote/config",headers=AUTH,status=422,
         json={"version":config["version"],"settings":{"ai.zone_2":"1.2,0;0.4,0;0.5,0.5"}})
 request(c,"GET","/api/v1/remote/events",headers=AUTH)
 request(c,"GET","/api/v1/remote/config",status=401)
 # Cross-tenant isolation: other Tablet ID cannot be read with an admin session.
 other=request(c,"POST","/api/v1/superadmin/tablets",headers=ROOT,json={"name":"Forklift-2"})["tablet_id"]
 request(c,"POST",f"/api/v1/superadmin/tablets/{other}/license",headers=ROOT,json={"days":5})
 request(c,"POST",f"/api/v1/superadmin/tablets/{other}/users",headers=ROOT,
         json={"username":"chief","password":"AnotherStrongPass123","role":"admin","forklift":""})
 assert request(c,"GET","/api/v1/remote/me",headers=AUTH)["tablet_id"]==tablet
 request(c,"POST","/api/v1/remote/logout",headers=AUTH)
 request(c,"GET","/api/v1/remote/me",headers=AUTH,status=401)
 print("PASS: Remote admin login, tenant scope, settings, AHD/ROI, DMS, users, checklist, logs, revocation")
