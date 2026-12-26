"""Standalone local SQLite API regression for V7. Does NOT test Render PostgreSQL or the tablet hardware."""
import os, tempfile, sys, base64
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'v7_test.db')
os.environ['SUPERADMIN_TOKEN']='root_'+'r'*48
os.environ['LICENSE_KEY_PEPPER']='pepper_'+'p'*48
sys.path.insert(0,str(Path(__file__).parent))
import server as appmod

def test_v7():
 with TestClient(appmod.app) as client:
  root={'Authorization':'Bearer '+os.environ['SUPERADMIN_TOKEN']}
  def req(method,path,status=200,**kwargs):
   result=client.request(method,path,**kwargs)
   assert result.status_code==status,(path,result.status_code,result.text[:400]);return result.json()
  id=req('POST','/api/v1/superadmin/tablets',headers=root,json={'name':'Device A'})['tablet_id']
  id2=req('POST','/api/v1/superadmin/tablets',headers=root,json={'name':'Device B'})['tablet_id']
  for tid in (id,id2):
   key=req('POST',f'/api/v1/superadmin/tablets/{tid}/license',headers=root,json={'days':30})['license_key']
   req('POST',f'/api/v1/superadmin/tablets/{tid}/users',headers=root,json={'username':'admin','password':'abc123','role':'admin'})
   req('POST',f'/api/v1/superadmin/tablets/{tid}/users',headers=root,json={'username':'driver','password':'123456','role':'driver'})
   token=req('POST','/api/v1/device/activate',json={'tablet_id':tid,'license_key':key,'device_fingerprint':'FINGERPRINT'+tid})['device_token']
   if tid==id: device={'Authorization':'Bearer '+token}
   else: device2={'Authorization':'Bearer '+token}
  login=req('POST','/api/v1/device/login',headers=device,json={'username':'admin','password':'abc123'})
  remote=req('POST','/api/v1/remote/login',json={'tablet_id':id,'username':'admin','password':'abc123'})
  rh={'Authorization':'Bearer '+remote['session_token']}
  # Device ID must always scope media, even with a valid remote token.
  jpeg=b'\xff\xd8\xff'+(b'\x11'*100)+b'\xff\xd9'
  req('POST','/api/v1/device/violation-snapshots',headers=device,json={'media_id':'a'*32,'camera':4,'event':'DMS_YAWNING','jpeg_base64':base64.b64encode(jpeg).decode(),'timestamp_ms':1766630000000,'shift_id':'23','driver_id':'driver'})
  req('POST','/api/v1/device/violation-snapshots',headers=device,json={'media_id':'a'*32,'camera':4,'event':'DMS_YAWNING','jpeg_base64':base64.b64encode(jpeg).decode(),'timestamp_ms':1766630000000,'shift_id':'23','driver_id':'driver'})
  listed=req('GET','/api/v1/remote/violation-snapshots',headers=rh)['items'];assert len(listed)==1
  photo=req('GET','/api/v1/remote/violation-snapshots/'+'a'*32,headers=rh)
  assert base64.b64decode(photo['jpeg_base64'])==jpeg
  req('POST','/api/v1/device/violation-snapshots',headers=device2,status=409,json={'media_id':'a'*32,'camera':4,'event':'DMS_YAWNING','jpeg_base64':base64.b64encode(jpeg).decode(),'timestamp_ms':1766630000000})
  req('POST','/api/v1/device/events',headers=device,json={'event_uid':'x'*30,'kind':'CHECKLIST_ANSWER','detail':'Driver: driver / Horn: NOT OK','shift_id':'23'})
  req('POST','/api/v1/device/events',headers=device,json={'event_uid':'y'*30,'kind':'SHIFT_START','detail':'Driver started','shift_id':'23'})
  req('POST','/api/v1/device/events',headers=device,json={'event_uid':'z'*30,'kind':'SHIFT_END','detail':'Driver ended','shift_id':'23'})
  items=req('GET','/api/v1/remote/checklist-history?driver=driver',headers=rh)['events']
  assert items and items[0]['answer']=='NOT OK'
  acts=req('GET','/api/v1/remote/driver-activity',headers=rh)['events']
  assert any(x['kind']=='SHIFT_END' for x in acts)
  req('GET','/api/v1/remote/checklist-history?day=bad',headers=rh,status=422)
  req('GET','/api/v1/remote/violation-snapshots/'+'a'*32,status=401)
  req('DELETE',f'/api/v1/superadmin/tablets/{id}',headers=root,json={'confirmation':'DELETE '+id})
  with Session(appmod.engine) as session:
   assert session.get(appmod.ViolationSnapshot,'a'*32) is None
  print('PASS V7: 6-char logins, bounded image, duplicate handling, isolation, history filters, shift trace, guarded delete')

if __name__=='__main__':test_v7()
