import os
os.environ.setdefault('SUPERADMIN_TOKEN','root_'+'r'*48)
os.environ.setdefault('LICENSE_KEY_PEPPER','pepper_'+'p'*48)
os.environ['DATABASE_URL']='sqlite:///./fleet_test_local.sqlite3'
from server import app,engine,Base
from fastapi.testclient import TestClient
Base.metadata.drop_all(engine)
root={'Authorization':'Bearer '+os.environ['SUPERADMIN_TOKEN']}
def req(c,method,path,code=200,headers=None,payload=None):
 r=c.request(method,path,headers=headers,json=payload)
 assert r.status_code==code,(method,path,code,r.status_code,r.text[:500]);return r.json()
with TestClient(app) as c:
 ids=[];dev=[]
 for i in range(3):
  t=req(c,'POST','/api/v1/superadmin/tablets',headers=root,payload={'name':'Forklift '+str(i)})['tablet_id']
  lic=req(c,'POST',f'/api/v1/superadmin/tablets/{t}/license',headers=root,payload={'days':60})
  req(c,'POST',f'/api/v1/superadmin/tablets/{t}/users',headers=root,payload={'username':'admin','password':'StrongPassword123456','role':'admin','forklift':''})
  device=req(c,'POST','/api/v1/device/activate',payload={'tablet_id':t,'license_key':lic['license_key'],'device_fingerprint':'FINGERPRINT_'+str(i)})['device_token']
  ids.append(t);dev.append(device)
 registered=req(c,'POST','/api/v1/fleet/register',payload={'fleet':{'username':'factorymanager','password':'FleetStrongPass123'},'tablet':{'tablet_id':ids[0],'username':'admin','password':'StrongPassword123456'}})
 f={'Authorization':'Bearer '+registered['session_token']}
 assert len(req(c,'GET','/api/v1/fleet/tablets',headers=f)['tablets'])==1
 req(c,'POST','/api/v1/fleet/link',payload={'tablet':{'tablet_id':ids[1],'username':'admin','password':'incorrect'}},headers=f,code=401)
 req(c,'POST','/api/v1/fleet/link',payload={'tablet':{'tablet_id':ids[1],'username':'admin','password':'StrongPassword123456'}},headers=f)
 assert len(req(c,'GET','/api/v1/fleet/tablets',headers=f)['tablets'])==2
 forbidden={**f,'X-Hesham-Tablet-ID':ids[2]}
 req(c,'GET','/api/v1/remote/users',headers=forbidden,code=403)
 req(c,'POST','/api/v1/remote/commands',headers=forbidden,payload={'action':'request_call','slot':1},code=403)
 scoped={**f,'X-Hesham-Tablet-ID':ids[1]}
 cfg=req(c,'GET','/api/v1/remote/config',headers=scoped)
 req(c,'PATCH','/api/v1/remote/config',headers=scoped,payload={'version':cfg['version'],'settings':{'speed_limit':12,'dms.dms_2':True}})
 req(c,'POST','/api/v1/remote/users',headers=scoped,payload={'username':'driver1','password':'StrongDriverPassword1','role':'driver','forklift':'F-01'})
 req(c,'DELETE','/api/v1/remote/users/driver1',headers=scoped)
 cmd=req(c,'POST','/api/v1/remote/commands',headers=scoped,payload={'action':'set_recording','enabled':True})
 assert cmd['status']=='pending'
 cmdid=cmd['command_id'];dv={'Authorization':'Bearer '+dev[1]}
 assert len(req(c,'GET','/api/v1/device/commands',headers=dv)['commands'])==1
 assert len(req(c,'GET','/api/v1/device/commands',headers=dv)['commands'])==0
 req(c,'POST',f'/api/v1/device/commands/{cmdid}/ack',headers={'Authorization':'Bearer '+dev[2]},payload={'status':'completed'},code=404)
 req(c,'POST',f'/api/v1/device/commands/{cmdid}/ack',headers=dv,payload={'status':'completed','result':'Recorder started'})
 valid='/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAACAAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDkKKKK9g8g/9k='
 req(c,'POST','/api/v1/device/snapshot',headers=dv,payload={'camera':1,'jpeg_base64':valid})
 assert req(c,'GET','/api/v1/remote/snapshot/1',headers=scoped)['jpeg_base64']==valid
 req(c,'GET','/api/v1/remote/snapshot/1',headers=forbidden,code=403)
 req(c,'POST','/api/v1/device/snapshot',headers=dv,payload={'camera':3,'jpeg_base64':'invalidbase64'},code=422)
 assert req(c,'GET','/api/v1/remote/commands',headers=scoped)['commands'][0]['status']=='completed'
 req(c,'POST','/api/v1/remote/commands',headers=scoped,payload={'action':'plc_override'},code=422)
 req(c,'POST','/api/v1/remote/commands',headers=scoped,payload={'action':'request_call','slot':7},code=403)
 req(c,'DELETE','/api/v1/fleet/tablets/'+ids[1],headers=f)
 req(c,'GET','/api/v1/remote/users',headers=scoped,code=403)
 req(c,'POST','/api/v1/fleet/logout',headers=f)
 req(c,'GET','/api/v1/fleet/tablets',headers=f,code=401)
 print('PASS fleet registration, linking, isolation, settings, drivers, snapshot scope/validation, command ack, anti-replay, unlink/logout')
