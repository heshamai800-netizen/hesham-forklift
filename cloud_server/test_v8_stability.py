"""Isolated offline regression: no Render or physical forklift involved."""
import os,tempfile,sys
from pathlib import Path
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'v8.db')
os.environ['SUPERADMIN_TOKEN']='root_'+'r'*48
os.environ['LICENSE_KEY_PEPPER']='pepper_'+'p'*48
sys.path.insert(0,str(Path(__file__).parent))
from fastapi.testclient import TestClient
import server

def check():
 with TestClient(server.app) as c:
  root={'Authorization':'Bearer '+os.environ['SUPERADMIN_TOKEN']}
  def rq(method,url,expect=200,**kw):
   r=c.request(method,url,**kw)
   assert r.status_code==expect,(url,r.status_code,r.text[:500]);return r.json()
  tid=rq('POST','/api/v1/superadmin/tablets',headers=root,json={'name':'V8 Quality Test'})['tablet_id']
  rq('POST',f'/api/v1/superadmin/tablets/{tid}/users',headers=root,json={'username':'admin','password':'SafetyPass123','role':'admin'})
  rq('POST',f'/api/v1/superadmin/tablets/{tid}/license',headers=root,json={'days':60})
  registration={'fleet':{'username':'fleetv8','password':'SafetyFleet123'},'tablet':{'tablet_id':tid,'username':'admin','password':'SafetyPass123'}}
  token=rq('POST','/api/v1/fleet/register',json=registration)['session_token']
  fleet={'Authorization':'Bearer '+token,'X-Hesham-Tablet-ID':tid}
  capabilities=rq('GET','/api/v1/remote/capabilities',headers=fleet)['settings']
  assert capabilities['media_used_threshold']['min']==50 and capabilities['media_used_threshold']['max']==95
  cfg=rq('GET','/api/v1/remote/config',headers=fleet)
  rq('PATCH','/api/v1/remote/config',headers=fleet,json={'version':cfg['version'],'settings':{'media_used_threshold':85,'media_retention_days':30}})
  # Rate limit only failed verification, not successful normal multi-forklift activity.
  bad={'tablet':{'tablet_id':tid,'username':'admin','password':'badcode'}}
  for i in range(6):rq('POST','/api/v1/fleet/link',headers=fleet,json=bad,expect=401)
  rq('POST','/api/v1/fleet/link',headers=fleet,json=bad,expect=429)
  # Reset must revoke fleet link without deleting registered forklift / driver records.
  rq('POST',f'/api/v1/superadmin/tablets/{tid}/users/admin/password',headers=root,json={'password':'NewSafetyPass123'})
  rq('GET','/api/v1/remote/config',headers=fleet,expect=403)
  # Lengthy PLC diagnostic must be bounded instead of rejecting heartbeat with 422.
  obj=server.HeartbeatPayload.model_validate({'plc_status':'X'*800})
  assert len(obj.plc_status)==160
  # 20 authorized sockets; health endpoint must answer while active.
  from contextlib import ExitStack
  registration2={'fleet':{'username':'fleetv8b','password':'SafetyFleet123'},'tablet':{'tablet_id':tid,'username':'admin','password':'NewSafetyPass123'}}
  token2=rq('POST','/api/v1/fleet/register',json=registration2)['session_token']
  with ExitStack() as stack:
   sockets=[]
   for _ in range(20):
    ws=stack.enter_context(c.websocket_connect('/api/v1/remote/live'))
    ws.send_json({'token':token2,'tablet_id':tid})
    packet=ws.receive_json()
    assert packet['type']=='fleet_status'
    sockets.append(ws)
   rq('GET','/healthz')
  print('PASS V8: storage policy, failed-auth throttle, reset link revocation, status truncation, 20 live sockets')
if __name__=='__main__':check()
