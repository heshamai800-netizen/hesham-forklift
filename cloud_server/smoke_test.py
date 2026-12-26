
import sys
sys.path.insert(0,".")
from fastapi.testclient import TestClient
from server import app
root={"Authorization":"Bearer "+("root_"+"r"*48)}
with TestClient(app) as c:
 def req(method,path,expected,**kw):
  r=getattr(c,method)(path,**kw)
  assert r.status_code==expected,(method,path,expected,r.status_code,r.text[:400])
  return r.json()
 a=req("post","/api/v1/superadmin/tablets",200,headers=root,json={"name":"Factory A"});tid=a["tablet_id"]
 assert tid=="0001"
 b=req("post","/api/v1/superadmin/tablets",200,headers=root,json={"name":"Factory B"});tid2=b["tablet_id"]
 assert tid2=="0002"
 x=req("post",f"/api/v1/superadmin/tablets/{tid}/license",200,headers=root,json={"days":30})
 key=x["license_key"]
 req("post",f"/api/v1/superadmin/tablets/{tid}/users",200,headers=root,json={"username":"admin","password":"SuperSecret12345","role":"admin","forklift":""})
 req("post",f"/api/v1/superadmin/tablets/{tid}/users",200,headers=root,json={"username":"driver1","password":"DriverPass12345","role":"driver","forklift":"FL01"})
 req("post","/api/v1/device/activate",401,json={"tablet_id":tid,"license_key":"HS3R-"+'x'*48,"device_fingerprint":"ANDROID111"})
 dev=req("post","/api/v1/device/activate",200,json={"tablet_id":tid,"license_key":key,"device_fingerprint":"ANDROID111"})
 req("post","/api/v1/device/activate",409,json={"tablet_id":tid,"license_key":key,"device_fingerprint":"ANDROID222"})
 dh={"Authorization":"Bearer "+dev["device_token"]}
 req("get","/api/v1/device/license",200,headers=dh)
 req("post","/api/v1/device/login",401,headers=dh,json={"username":"admin","password":"wrongpw"})
 token=req("post","/api/v1/device/login",200,headers=dh,json={"username":"admin","password":"SuperSecret12345"})["session_token"]
 ah={"Authorization":"Bearer "+token}
 req("get","/api/v1/device/users",200,headers=ah)
 req("post","/api/v1/device/users",403,headers=ah,json={"username":"admin2","password":"AnythingLength123","role":"admin","forklift":""})
 req("post","/api/v1/device/users",200,headers=ah,json={"username":"driver2","password":"DriverPass12345","role":"driver","forklift":"FL02"})
 req("get","/api/v1/device/directory",200,headers=dh)
 req("post","/api/v1/device/face-authorize/driver2",200,headers=dh,json={})
 req("put","/api/v1/device/users/driver2/enabled",200,headers=ah,json={"enabled":False})
 req("post","/api/v1/device/face-authorize/driver2",403,headers=dh,json={})
 ck=req("get","/api/v1/device/checklist",200,headers=dh)
 assert len(ck["items"])==10
 req("post","/api/v1/device/checklist",200,headers=ah,json={"label":"Mirrors"})
 req("post","/api/v1/device/events",200,headers=dh,json={"event_uid":"a"*30,"kind":"DMS_PHONE","detail":"test","shift_id":"22"})
 req("post","/api/v1/device/events",200,headers=dh,json={"event_uid":"a"*30,"kind":"DMS_PHONE","detail":"test","shift_id":"22"})
 ev=req("get",f"/api/v1/superadmin/tablets/{tid}/events",200,headers=root)
 assert len(ev["events"])==1
 req("put",f"/api/v1/superadmin/tablets/{tid}/config",422,headers=root,json={"version":1,"settings":{"plc_override":1}})
 req("put",f"/api/v1/superadmin/tablets/{tid}/config",200,headers=root,json={"version":1,"settings":{"speed_limit":20}})
 req("get","/api/v1/device/config",200,headers=dh)
 req("post",f"/api/v1/superadmin/tablets/{tid}/revoke",200,headers=root)
 req("get","/api/v1/device/license",403,headers=dh)
 print("PASS: 27 API requests + licenses, auth, device binding, roles, queue idempotency, cloud template/config and revocation")
