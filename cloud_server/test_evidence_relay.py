"""Integration regression for removable-SD evidence relay; no permanent media storage."""
import os, tempfile, pathlib, base64, hashlib
from fastapi.testclient import TestClient
with tempfile.TemporaryDirectory() as tmp:
 os.environ['DATABASE_URL']='sqlite:///'+str(pathlib.Path(tmp)/'test.db')
 os.environ['SUPERADMIN_TOKEN']='root_'+'r'*48
 os.environ['LICENSE_KEY_PEPPER']='pepper_'+'p'*48
 os.environ.pop('RENDER',None);os.environ.pop('RENDER_SERVICE_ID',None)
 from server import app
 root={'Authorization':'Bearer '+os.environ['SUPERADMIN_TOKEN']}
 with TestClient(app) as c:
  def req(method,url,h=None,j=None,expected=200):
   r=c.request(method,url,headers=h,json=j);assert r.status_code==expected,(url,r.status_code,r.text[:500]);return r.json()
  tid=req('POST','/api/v1/superadmin/tablets',root,{'name':'Evidence test'})['tablet_id']
  key=req('POST',f'/api/v1/superadmin/tablets/{tid}/license',root,{'days':60})['license_key']
  req('POST',f'/api/v1/superadmin/tablets/{tid}/users',root,{'username':'admin','password':'StrongPassword12345','role':'admin','forklift':''})
  device=req('POST','/api/v1/device/activate',j={'tablet_id':tid,'license_key':key,'device_fingerprint':'EVIDENCE_ANDROID'})['device_token']
  dh={'Authorization':'Bearer '+device}
  admin=req('POST','/api/v1/remote/login',j={'tablet_id':tid,'username':'admin','password':'StrongPassword12345'})['session_token']
  ah={'Authorization':'Bearer '+admin}
  media_id='a'*32;file=b'\xff\xd8\xff' + b'hello media' + b'\xff\xd9';sha=hashlib.sha256(file).hexdigest()
  req('POST','/api/v1/device/evidence/catalog',dh,{'items':[{'id':media_id,'kind':'snapshot','camera':4,'timestamp_ms':1766575000000,'size':len(file),'event':'DMS_PHONE'}]})
  got=req('GET','/api/v1/remote/evidence',ah);assert len(got['items'])==1
  req('POST','/api/v1/remote/commands',ah,{'action':'deliver_evidence','media_id':media_id,'kind':'snapshot'})
  req('POST',f'/api/v1/device/evidence/{media_id}/begin',dh,{'kind':'snapshot','size':len(file),'sha256':sha})
  req('POST',f'/api/v1/device/evidence/{media_id}/chunk',dh,{'index':0,'data':base64.b64encode(file).decode()})
  req('POST',f'/api/v1/device/evidence/{media_id}/complete',dh,{})
  assert req('GET',f'/api/v1/remote/evidence/{media_id}/status',ah)['state']=='ready'
  r=c.get(f'/api/v1/remote/evidence/{media_id}/file',headers=ah);assert r.status_code==200 and r.content==file
  assert c.get(f'/api/v1/remote/evidence/{media_id}/file').status_code==401
  other=req('POST','/api/v1/superadmin/tablets',root,{'name':'Forklift 2'})['tablet_id']
  other_key=req('POST',f'/api/v1/superadmin/tablets/{other}/license',root,{'days':60})['license_key']
  req('POST',f'/api/v1/superadmin/tablets/{other}/users',root,{'username':'admin','password':'OtherPassword12345','role':'admin','forklift':''})
  other_token=req('POST','/api/v1/remote/login',j={'tablet_id':other,'username':'admin','password':'OtherPassword12345'})['session_token']
  assert c.get(f'/api/v1/remote/evidence/{media_id}/file',headers={'Authorization':'Bearer '+other_token}).status_code==404
  print('PASS evidence relay, data integrity, auth and tenant isolation')
