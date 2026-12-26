
"""V4 video-view and websocket security regression."""
import os, tempfile, pathlib, hashlib, base64, time
from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as tmp:
 os.environ["DATABASE_URL"]="sqlite:///"+str(pathlib.Path(tmp)/"v4.db")
 os.environ["SUPERADMIN_TOKEN"]="r"*48
 os.environ["LICENSE_KEY_PEPPER"]="p"*48
 os.environ.pop("RENDER",None);os.environ.pop("RENDER_SERVICE_ID",None)
 from server import app
 with TestClient(app) as client:
  root={"Authorization":"Bearer "+os.environ["SUPERADMIN_TOKEN"]}
  def q(method,path,headers=None,data=None,code=200):
   res=client.request(method,path,headers=headers,json=data)
   assert res.status_code==code,(path,res.status_code,res.text[:500])
   return res.json()
  tid=q("POST","/api/v1/superadmin/tablets",root,{"name":"Range test"})["tablet_id"]
  license=q("POST",f"/api/v1/superadmin/tablets/{tid}/license",root,{"days":30})["license_key"]
  q("POST",f"/api/v1/superadmin/tablets/{tid}/users",root,{"username":"admin","password":"VeryStrongPassword123","role":"admin","forklift":""})
  dev=q("POST","/api/v1/device/activate",data={"tablet_id":tid,"license_key":license,"device_fingerprint":"V4_ANDROID"})["device_token"]
  auth=q("POST","/api/v1/remote/login",data={"tablet_id":tid,"username":"admin","password":"VeryStrongPassword123"})["session_token"]
  dh={"Authorization":"Bearer "+dev};ah={"Authorization":"Bearer "+auth}
  mid="b"*32+"v";clip=b"\x00\x00\x00\x18ftypmp42"+bytes(range(255))*400
  q("POST","/api/v1/device/evidence/catalog",dh,{"items":[{"id":mid,"kind":"video","camera":4,"timestamp_ms":1766575000000,"size":len(clip),"event":"PHONE_USE"}]})
  q("POST",f"/api/v1/device/evidence/{mid}/begin",dh,{"kind":"video","size":len(clip),"sha256":hashlib.sha256(clip).hexdigest()})
  idx=0
  for offset in range(0,len(clip),32768):
   q("POST",f"/api/v1/device/evidence/{mid}/chunk",dh,{"index":idx,"data":base64.b64encode(clip[offset:offset+32768]).decode()});idx+=1
  q("POST",f"/api/v1/device/evidence/{mid}/complete",dh,{})
  assert client.post(f"/api/v1/remote/evidence/{mid}/view-ticket",json={"kind":"video"}).status_code==401
  url=q("POST",f"/api/v1/remote/evidence/{mid}/view-ticket",ah,{"kind":"video"})["url"]
  response=client.get(url,headers={"Range":"bytes=10-30"})
  assert response.status_code==206 and response.content==clip[10:31]
  assert response.headers["content-range"]==f"bytes 10-30/{len(clip)}"
  assert response.headers["cache-control"].startswith("private")
  assert client.get(url,headers={"Range":"bytes=9999999-"}).status_code==416
  assert client.get(url).content==clip
  assert client.get("/api/v1/media/view/unknown").status_code==404
  with client.websocket_connect("/api/v1/remote/live") as ws:
   ws.send_json({"token":auth,"tablet_id":tid})
   m=ws.receive_json()
   assert m["tablet_id"]==tid and m["type"]=="fleet_status"
  print("PASS V4 authenticated playback, byte ranges, invalid range, WebSocket")
