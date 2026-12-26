"""V10+ isolated test of violation cards, WebSocket fanout and offline semantics."""
import os, pathlib, tempfile, datetime as dt
from fastapi.testclient import TestClient
from sqlalchemy import select
with tempfile.TemporaryDirectory() as work:
 os.environ['DATABASE_URL']='sqlite:///'+str(pathlib.Path(work)/'fleet_rt.db')
 os.environ['SUPERADMIN_TOKEN']='root_'+'r'*48
 os.environ['LICENSE_KEY_PEPPER']='pepper_'+'p'*48
 os.environ.pop('RENDER',None);os.environ.pop('RENDER_SERVICE_ID',None)
 import server
 with TestClient(server.app) as c:
  def request(method,url,headers=None,**kw):
   r=c.request(method,url,headers=headers,**kw)
   assert r.status_code==200,(url,r.status_code,r.text[:400]);return r.json()
  root={'Authorization':'Bearer '+os.environ['SUPERADMIN_TOKEN']}
  tid=request('POST','/api/v1/superadmin/tablets',root,json={'name':'Live forklift'})['tablet_id']
  key=request('POST',f'/api/v1/superadmin/tablets/{tid}/license',root,json={'days':30})['license_key']
  request('POST',f'/api/v1/superadmin/tablets/{tid}/users',root,json={'username':'admin','password':'StrongAdmPassword123','role':'admin'})
  dtoken=request('POST','/api/v1/device/activate',json={'tablet_id':tid,'license_key':key,'device_fingerprint':'DEVICE_V10_RT_0001'})['device_token']
  device={'Authorization':'Bearer '+dtoken}
  fleet_token=request('POST','/api/v1/fleet/register',json={'fleet':{'username':'liveowner','password':'StrongOwnerPassword123'},'tablet':{'tablet_id':tid,'username':'admin','password':'StrongAdmPassword123'}})['session_token']
  fleet={'Authorization':'Bearer '+fleet_token}
  request('POST','/api/v1/device/heartbeat',device,json={'driver_id':'driver1','shift_id':'shift1','speed_kmh':8.0,'plc_status':'OK'})
  request('POST','/api/v1/device/events',device,json={'event_uid':'TEST_LOGIN_001','kind':'CLOUD_LOGIN','detail':'this is not a violation','shift_id':'shift1'})
  with c.websocket_connect('/api/v1/fleet/live') as ws:
   ws.send_json({'token':fleet_token})
   first=ws.receive_json();assert first['type']=='fleet_overview',first
   assert first['tablets'][0]['shift_active'] is True,first
   assert first['tablets'][0]['latest_violation'] is None,first
   request('POST','/api/v1/device/events',device,json={'event_uid':'TEST_DMS_001','kind':'DMS_PHONE','detail':'Operator using phone','shift_id':'shift1'})
   updated=ws.receive_json();assert updated['tablets'][0]['latest_violation']['kind']=='DMS_PHONE',updated
   assert updated['tablets'][0]['latest_violation']['detail']=='Operator using phone',updated
  request('POST','/api/v1/device/events',device,json={'event_uid':'TEST_END_001','kind':'SHIFT_END','detail':'Tablet shutdown','shift_id':'shift1'})
  status=request('GET','/api/v1/remote/status',dict(fleet,**{'X-Hesham-Tablet-ID':tid}))
  assert status['shift_id']=='' and status['driver_id']=='',status
  # Late end event for an old shift must not close a new driver's active shift.
  request('POST','/api/v1/device/heartbeat',device,json={'driver_id':'driver2','shift_id':'shift2','plc_status':'OK'})
  request('POST','/api/v1/device/events',device,json={'event_uid':'TEST_END_LATE','kind':'SHIFT_END','detail':'Delayed old shift event','shift_id':'shift1'})
  status=request('GET','/api/v1/remote/status',dict(fleet,**{'X-Hesham-Tablet-ID':tid}))
  assert status['shift_id']=='shift2' and status['driver_id']=='driver2',status
  with server.SessionLocal() as db:
   p=db.get(server.DevicePresence,tid)
   p.seen_at=server.now()-dt.timedelta(seconds=61)
   db.commit()
  stale=request('GET','/api/v1/fleet/tablets',fleet)['tablets'][0]
  assert stale['online'] is False and stale['shift_active'] is False,stale
  assert stale['shift_status']=='inactive_or_unconfirmed',stale
  # Reauthentication is mandatory for fleet realtime; unrelated users cannot read.
  try:server.fleet_packet_sync('invalid')
  except Exception:pass
  else:raise AssertionError('Invalid fleet token accepted')
 print('PASS V10 fleet: non-violation filter, WebSocket violation update, stale shift, fleet auth')
