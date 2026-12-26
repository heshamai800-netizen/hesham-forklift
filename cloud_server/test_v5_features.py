"""V5 integration regression: catalog persistence, fleet-scoped controls, driver statistics."""
import os, pathlib, tempfile, hashlib
from fastapi.testclient import TestClient
from sqlalchemy import select
with tempfile.TemporaryDirectory() as temp:
 os.environ['DATABASE_URL']='sqlite:///'+str(pathlib.Path(temp)/'v5.sqlite')
 os.environ['SUPERADMIN_TOKEN']='root_'+'r'*48
 os.environ['LICENSE_KEY_PEPPER']='pepper_'+'p'*48
 os.environ.pop('RENDER',None)
 os.environ.pop('RENDER_SERVICE_ID',None)
 from server import app, EVIDENCE_LISTS, SessionLocal, EvidenceMetadata, DriverShiftMap, DriverSpeedSample
 root={'Authorization':'Bearer '+os.environ['SUPERADMIN_TOKEN']}
 with TestClient(app) as c:
  def req(method,path,code=200,headers=None,data=None):
   r=c.request(method,path,headers=headers,json=data)
   assert r.status_code==code,(method,path,code,r.status_code,r.text[:700])
   return r.json()
  tid=req('POST','/api/v1/superadmin/tablets',headers=root,data={'name':'Forklift V5'})['tablet_id']
  key=req('POST',f'/api/v1/superadmin/tablets/{tid}/license',headers=root,data={'days':100})['license_key']
  req('POST',f'/api/v1/superadmin/tablets/{tid}/users',headers=root,data={'username':'admin','password':'LongAdminPassword123','role':'admin','forklift':''})
  req('POST',f'/api/v1/superadmin/tablets/{tid}/users',headers=root,data={'username':'driver1','password':'LongDriverPassword123','role':'driver','forklift':'F1'})
  dtok=req('POST','/api/v1/device/activate',data={'tablet_id':tid,'license_key':key,'device_fingerprint':'DEVICE_0001_TEST'})['device_token']
  dh={'Authorization':'Bearer '+dtok}
  owner=req('POST','/api/v1/fleet/register',data={'fleet':{'username':'fleetowner','password':'OwnerStrongPass123'},'tablet':{'tablet_id':tid,'username':'admin','password':'LongAdminPassword123'}})
  ah={'Authorization':'Bearer '+owner['session_token'],'X-Hesham-Tablet-ID':tid}
  req('POST','/api/v1/device/heartbeat',headers=dh,data={'driver_id':'driver1','shift_id':'shift123','speed_kmh':13.1,'location':'22.3039,70.8022','plc_status':'OK'})
  status=req('GET','/api/v1/remote/status',headers=ah)
  assert status['coordinates']=={'latitude':22.3039,'longitude':70.8022},status
  req('POST','/api/v1/device/events',headers=dh,data={'event_uid':'V5_EVENT_UID_10001','kind':'DMS_PHONE','detail':'phone','shift_id':'shift123'})
  stats=req('GET','/api/v1/remote/driver-statistics?days=30',headers=ah)
  driver=next(x for x in stats['drivers'] if x['driver']=='driver1')
  assert driver['violations']==1 and driver['speed_samples']==1 and driver['speed_avg_kmh']==13.1,driver
  cfg=req('GET','/api/v1/remote/config',headers=ah)
  updated=req('PATCH','/api/v1/remote/config',headers=ah,data={'version':cfg['version'],'settings':{'dms.confidence_2':0.78,'ai.confidence':0.66,'speed_limit':15}})
  assert updated['settings']['dms.confidence_2']==0.78
  req('PATCH','/api/v1/remote/config',code=409,headers=ah,data={'version':cfg['version'],'settings':{'ai.confidence':0.22}})
  item=req('POST','/api/v1/remote/checklist',headers=ah,data={'label':'V5 Inspection'})
  req('PUT',f"/api/v1/remote/checklist/{item['id']}",headers=ah,data={'label':'V5 Updated Inspection'})
  ck=req('GET','/api/v1/remote/checklist',headers=ah)
  assert any(x['label']=='V5 Updated Inspection' for x in ck['items'])
  req('DELETE',f"/api/v1/remote/checklist/{item['id']}",headers=ah)
  req('POST','/api/v1/remote/users',headers=ah,data={'username':'newdriver','password':'NewDriverPassword456','role':'driver','forklift':tid})
  req('DELETE','/api/v1/remote/users/newdriver',headers=ah)
  media_id='f'*32
  req('POST','/api/v1/device/evidence/catalog',headers=dh,data={'items':[{'id':media_id,'kind':'snapshot','camera':4,'timestamp_ms':1766575000000,'size':300,'event':'DMS_PHONE'}]})
  EVIDENCE_LISTS.clear()
  items=req('GET','/api/v1/remote/evidence',headers=ah)['items']
  assert len(items)==1 and items[0]['id']==media_id
  req('POST','/api/v1/remote/commands',headers=ah,data={'action':'deliver_evidence','media_id':media_id,'kind':'snapshot'})
  with SessionLocal() as db:
   assert db.scalar(select(EvidenceMetadata).where(EvidenceMetadata.tablet_id==tid)) is not None
   assert db.scalar(select(DriverShiftMap).where(DriverShiftMap.tablet_id==tid)) is not None
   assert db.scalar(select(DriverSpeedSample).where(DriverSpeedSample.tablet_id==tid)) is not None
  req('DELETE',f'/api/v1/superadmin/tablets/{tid}',headers=root,data={'confirmation':f'DELETE {tid}'})
  print('PASS V5: GPS, shift attribution, speed stats, confidence, checklist CRUD, driver CRUD, evidence metadata persistence, command, full cleanup')
