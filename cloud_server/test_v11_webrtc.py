"""Live-view signalling: auth, tenant isolation, expiry, limits. No media involved."""
import datetime as dt, os, sys, tempfile
from pathlib import Path
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'w.db')
os.environ['SUPERADMIN_TOKEN']='root_'+'r'*48
os.environ['LICENSE_KEY_PEPPER']='pepper_'+'p'*48
os.environ['TURN_URLS']='turn:turn.example.org:3478'
os.environ['TURN_SECRET']='s'*32
sys.path.insert(0,str(Path(__file__).parent))
from fastapi.testclient import TestClient
import server

SDP="v=0\r\no=- 1 1 IN IP4 0.0.0.0\r\ns=-\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\n"

def check():
 with TestClient(server.app) as c:
  root={'Authorization':'Bearer '+os.environ['SUPERADMIN_TOKEN']}
  def rq(method,url,expect=200,**kw):
   r=c.request(method,url,**kw)
   assert r.status_code==expect,(url,r.status_code,r.text[:400]);return r.json()
  def forklift(n):
   tid=rq('POST','/api/v1/superadmin/tablets',headers=root,json={'name':'w'})['tablet_id']
   rq('POST',f'/api/v1/superadmin/tablets/{tid}/users',headers=root,json={'username':'admin','password':'SafetyPass123','role':'admin'})
   key=rq('POST',f'/api/v1/superadmin/tablets/{tid}/license',headers=root,json={'days':30})['license_key']
   dev=rq('POST','/api/v1/device/activate',json={'tablet_id':tid,'license_key':key,'device_fingerprint':f'device-000{n}'})['device_token']
   adm=rq('POST','/api/v1/remote/login',json={'tablet_id':tid,'username':'admin','password':'SafetyPass123'})['session_token']
   return tid,{'Authorization':'Bearer '+dev},{'Authorization':'Bearer '+adm}
  t1,d1,a1=forklift(1);t2,d2,a2=forklift(2)
  base='/api/v1/remote/webrtc'
  cfg=rq('GET',base+'/config',headers=a1)
  assert cfg['turn_configured'] and len(cfg['ice_servers'])==2
  rq('GET',base+'/config',expect=401)
  rq('POST',base+'/sessions',headers=d1,json={'sdp':SDP},expect=401)   # device token is not an operator
  rq('POST',base+'/sessions',headers=a1,json={'sdp':'nonsense sdp'},expect=422)
  rq('POST',base+'/sessions',headers=a1,json={'sdp':SDP,'cameras':[5]},expect=422)
  sid=rq('POST',base+'/sessions',headers=a1,json={'sdp':SDP})['session_id']
  seen=rq('GET','/api/v1/device/webrtc/sessions',headers=d1)['sessions']
  assert seen[0]['id']==sid and seen[0]['offer']==SDP and seen[0]['cameras']==[1,2,3,4]
  assert rq('GET','/api/v1/device/webrtc/sessions',headers=d2)['sessions']==[]
  rq('GET',f'{base}/sessions/{sid}',headers=a2,expect=404)           # other forklift
  rq('POST',f'/api/v1/device/webrtc/sessions/{sid}/answer',headers=d2,json={'sdp':SDP},expect=404)
  assert rq('GET',f'{base}/sessions/{sid}',headers=a1)['state']=='waiting'
  rq('POST',f'/api/v1/device/webrtc/sessions/{sid}/answer',headers=d1,json={'sdp':SDP})
  assert rq('GET',f'{base}/sessions/{sid}',headers=a1)['state']=='answered'
  rq('PATCH',f'{base}/sessions/{sid}',headers=a1,json={'cameras':[3],'quality':'high'})
  seen=rq('GET','/api/v1/device/webrtc/sessions',headers=d1)['sessions'][0]
  assert seen['cameras']==[3] and seen['quality']=='high' and seen['offer']==''
  rq('POST',base+'/sessions',headers=a1,json={'sdp':SDP})
  rq('POST',base+'/sessions',headers=a1,json={'sdp':SDP},expect=429)
  with server.SessionLocal() as db:                                    # viewer disappears
   db.get(server.LiveSession,sid).seen_at=server.now()-dt.timedelta(seconds=40);db.commit()
  assert sid not in [s['id'] for s in rq('GET','/api/v1/device/webrtc/sessions',headers=d1)['sessions']]
  rq('GET',f'{base}/sessions/{sid}',headers=a1,expect=404)
  rq('DELETE',f'/api/v1/superadmin/tablets/{t1}',headers=root,json={'confirmation':f'DELETE {t1}'})
  print('PASS V11 live signalling: auth, isolation, answer, controls, viewer limit, expiry, delete cleanup')
if __name__=='__main__':check()
