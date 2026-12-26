"""V6 contact permission, login, fleet and per-driver report regressions.
Run with distinct test DATABASE_URL and strong test tokens. NEVER run on production.
"""
from fastapi.testclient import TestClient
from server import app,SessionLocal,AuthorizedContact,CONTACT_CIPHER,Event,now
from sqlalchemy import select
import os,datetime as dt
root={'Authorization':'Bearer '+os.environ['SUPERADMIN_TOKEN']}
with TestClient(app) as c:
 def req(method,path,status=200,headers=None,**kwargs):
  response=c.request(method,path,headers=headers,**kwargs)
  assert response.status_code==status,(method,path,status,response.status_code,response.text[:600])
  return response.json()
 a=req('POST','/api/v1/superadmin/tablets',headers=root,json={'name':'V6 QA'})['tablet_id']
 b=req('POST','/api/v1/superadmin/tablets',headers=root,json={'name':'V6 OTHER'})['tablet_id']
 key=req('POST',f'/api/v1/superadmin/tablets/{a}/license',headers=root,json={'days':30})['license_key']
 key2=req('POST',f'/api/v1/superadmin/tablets/{b}/license',headers=root,json={'days':30})['license_key']
 for t in [a,b]:
  req('POST',f'/api/v1/superadmin/tablets/{t}/users',headers=root,json={'username':'admin','password':'SecurePassword1234','role':'admin'})
  req('POST',f'/api/v1/superadmin/tablets/{t}/users',headers=root,json={'username':'alice','password':'SecurePassword1234','role':'driver'})
 req('PUT',f'/api/v1/superadmin/tablets/{a}/contacts',headers=root,json={'slot':1,'name':'Supervisor','phone':'+919812345678'})
 req('PUT',f'/api/v1/superadmin/tablets/{a}/contacts',headers=root,json={'slot':2,'name':'Safety Manager','phone':'+919812345679'})
 assert len(req('GET',f'/api/v1/superadmin/tablets/{a}/contacts',headers=root)['contacts'])==2
 assert req('GET',f'/api/v1/superadmin/tablets/{a}/contacts',status=401)['detail']
 with SessionLocal() as db:
  rows=db.scalars(select(AuthorizedContact).where(AuthorizedContact.tablet_id==a)).all()
  assert len(rows)==2 and '+919812345678' not in rows[0].phone_ciphertext
 da=req('POST','/api/v1/device/activate',json={'tablet_id':a,'license_key':key,'device_fingerprint':'TESTDEV111'})['device_token']
 db=req('POST','/api/v1/device/activate',json={'tablet_id':b,'license_key':key2,'device_fingerprint':'TESTDEV222'})['device_token']
 device_a={'Authorization':'Bearer '+da}
 device_b={'Authorization':'Bearer '+db}
 req('POST','/api/v1/device/admin-authorize',headers=device_a,json={'username':'admin','password':'SecurePassword1234'})
 req('POST','/api/v1/device/admin-authorize',headers=device_a,json={'username':'alice','password':'SecurePassword1234'},status=401)
 req('POST','/api/v1/device/admin-authorize',headers=device_a,json={'username':'admin','password':'incorrect'},status=401)
 req('POST','/api/v1/device/heartbeat',headers=device_a,json={'driver_id':'alice','shift_id':'shift-qa-1','speed_kmh':8.5,'location':'','plc_status':'OK'})
 req('POST','/api/v1/device/events',headers=device_a,json={'event_uid':'v6human001','kind':'FRONT_HUMAN','detail':'Test person','shift_id':'shift-qa-1'})
 req('POST','/api/v1/device/events',headers=device_a,json={'event_uid':'v6dms000001','kind':'DMS_YAWNING','detail':'Test yawn','shift_id':'shift-qa-1'})
 assert len(req('GET','/api/v1/device/approved-contacts',headers=device_a)['contacts'])==2
 assert not req('GET','/api/v1/device/approved-contacts',headers=device_b)['contacts']
 admin=req('POST','/api/v1/remote/login',json={'tablet_id':a,'username':'admin','password':'SecurePassword1234'})['session_token']
 remote={'Authorization':'Bearer '+admin}
 req('PATCH','/api/v1/remote/config',headers=remote,json={'settings':{'contacts.phone1':'+919800000001'}},status=422)
 cfg=req('GET','/api/v1/device/config',headers=device_a)
 assert all(not k.startswith('contacts.') for k in cfg['settings'])
 result=req('GET','/api/v1/remote/approved-contacts',headers=remote)
 assert len(result['contacts'])==2 and all('phone' not in x for x in result['contacts'])
 req('POST','/api/v1/remote/commands',headers=remote,json={'action':'request_call','slot':3},status=403)
 req('POST','/api/v1/remote/commands',headers=remote,json={'action':'request_call','slot':1},status=200)
 req('DELETE',f'/api/v1/superadmin/tablets/{a}/contacts/2',headers=root)
 assert len(req('GET',f'/api/v1/superadmin/tablets/{a}/contacts',headers=root)['contacts'])==1
 day=dt.datetime.now(dt.timezone(dt.timedelta(hours=5,minutes=30))).date().isoformat()
 report=req('GET',f'/api/v1/remote/driver-performance?day={day}&tz_offset_minutes=330',headers=remote)
 assert report['tablet_id']==a and 'alice' in [x['driver'] for x in report['drivers']]
 alice=next(row for row in report['drivers'] if row['driver']=='alice')
 assert alice['dms']==1 and alice['human']==1 and alice['speed_samples']==1
 req('DELETE',f'/api/v1/superadmin/tablets/{a}',headers=root,json={'confirmation':'DELETE '+a})
 with SessionLocal() as db:
  assert not db.scalars(select(AuthorizedContact).where(AuthorizedContact.tablet_id==a)).all()
print('V6 integration contact access, multi-tenant isolation, report, cleanup: PASSED')
