"""V10 isolated API smoke test: media is ephemeral, scoped, and absent from PostgreSQL."""
import os, tempfile, pathlib, base64
with tempfile.TemporaryDirectory() as tmp:
 os.environ['DATABASE_URL']='sqlite:///'+str(pathlib.Path(tmp)/'test.db')
 os.environ['SUPERADMIN_TOKEN']='root_'+'r'*48
 os.environ['LICENSE_KEY_PEPPER']='pepper_'+'p'*48
 os.environ.pop('RENDER',None);os.environ.pop('RENDER_SERVICE_ID',None)
 from fastapi.testclient import TestClient
 import server
 from sqlalchemy import select
 root={'Authorization':'Bearer '+os.environ['SUPERADMIN_TOKEN']}
 with TestClient(server.app) as c:
  def req(method,url,h=None,j=None,expected=200):
   r=c.request(method,url,headers=h,json=j)
   assert r.status_code==expected,(url,r.status_code,r.text[:500]);return r.json()
  tid=req('POST','/api/v1/superadmin/tablets',root,{'name':'HESHTAB V10 testing'})['tablet_id']
  key=req('POST',f'/api/v1/superadmin/tablets/{tid}/license',root,{'days':60})['license_key']
  req('POST',f'/api/v1/superadmin/tablets/{tid}/users',root,{'username':'admin','password':'StrongPassword12345','role':'admin','forklift':''})
  device=req('POST','/api/v1/device/activate',j={'tablet_id':tid,'license_key':key,'device_fingerprint':'V10TEST_ANDROID'})['device_token']
  dh={'Authorization':'Bearer '+device}
  admin=req('POST','/api/v1/remote/login',j={'tablet_id':tid,'username':'admin','password':'StrongPassword12345'})['session_token']
  ah={'Authorization':'Bearer '+admin}
  # Fake structurally valid JPEG; API checks markers + size, not decodability.
  jpg=b'\xff\xd8\xff'+b'a'*48+b'\xff\xd9'
  enc=base64.b64encode(jpg).decode()
  req('POST','/api/v1/device/snapshot',dh,{'camera':1,'jpeg_base64':enc})
  latest=req('GET','/api/v1/remote/snapshot/1',ah)
  assert base64.b64decode(latest['jpeg_base64'])==jpg
  assert latest['storage']=='transient-memory'
  with server.SessionLocal() as db:
   assert db.scalars(select(server.LatestSnapshot)).all()==[]
  mid='c'*32
  req('POST','/api/v1/device/violation-snapshots',dh,{'media_id':mid,'camera':1,'event':'DMS_PHONE','jpeg_base64':enc,'timestamp_ms':1766575000000,'shift_id':'','driver_id':''})
  with server.SessionLocal() as db:
   row=db.get(server.ViolationSnapshot,mid)
   assert row is not None and row.frame==b''
  assert req('GET',f'/api/v1/remote/violation-snapshots/{mid}',ah)['jpeg_base64']==enc
  assert c.get('/remote').status_code==200
  assert c.get('/remote/assets/hesham-logo.png').headers['content-type'].startswith('image/png')
  assert c.get('/api/v1/remote/snapshot/1').status_code==401
  print('PASS V10 transient snapshot, metadata-only violation, auth and brand asset')
