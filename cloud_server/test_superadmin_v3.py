"""Super Admin V3 regression tests. Run with strong env tokens and SQLite test DB."""
from fastapi.testclient import TestClient
from sqlalchemy import select
from server import app, SessionLocal, Tablet, Account, Event
import os
root={'Authorization': 'Bearer '+os.environ['SUPERADMIN_TOKEN']}
with TestClient(app) as c:
 def req(method,path,status=200,**kw):
  r=c.request(method,path,headers=root,**kw)
  assert r.status_code==status,(method,path,status,r.status_code,r.text[:600])
  return r.json()
 assert c.get('/api/v1/superadmin/overview').status_code==401
 assert c.get('/admin').status_code==200
 assert 'Super Admin Command Center' in c.get('/admin').text
 t=req('POST','/api/v1/superadmin/tablets',json={'name':'QA Forklift'})['tablet_id']
 detail=req('GET',f'/api/v1/superadmin/tablets/{t}/detail')
 assert len(detail['checklist'])==10
 assert detail['license_key'] is None
 overview=req('GET','/api/v1/superadmin/overview')
 assert any(x['tablet_id']==t for x in overview['tablets'])
 key=req('POST',f'/api/v1/superadmin/tablets/{t}/license',json={'days':15})['license_key']
 assert key.startswith('HS3R-')
 assert req('GET',f'/api/v1/superadmin/tablets/{t}/detail')['license_key'] is None
 for username,role in [('supervisor','admin'),('driverqa','driver')]:
  req('POST',f'/api/v1/superadmin/tablets/{t}/users',json={'username':username,'role':role,'password':'long_secure_password_001','forklift':'FL1'})
 assert len(req('GET',f'/api/v1/superadmin/tablets/{t}/detail')['users'])==2
 req('PUT',f'/api/v1/superadmin/tablets/{t}/users/driverqa/enabled',json={'enabled':False})
 assert next(x for x in req('GET',f'/api/v1/superadmin/tablets/{t}/detail')['users'] if x['username']=='driverqa')['enabled']==False
 req('POST',f'/api/v1/superadmin/tablets/{t}/users/supervisor/password',json={'password':'new_long_secure_password_999'})
 with SessionLocal() as db:
  a=db.scalar(select(Account).where(Account.tablet_id==t,Account.username=='supervisor'))
  assert a is not None
  assert a.pass_hash!='new_long_secure_password_999'
 req('DELETE',f'/api/v1/superadmin/tablets/{t}',422,json={'confirmation':'DELETE WRONG'})
 assert req('GET',f'/api/v1/superadmin/tablets/{t}/detail')['tablet_id']==t
 req('DELETE',f'/api/v1/superadmin/tablets/{t}',json={'confirmation':f'DELETE {t}'})
 req('GET',f'/api/v1/superadmin/tablets/{t}/detail',404)
 with SessionLocal() as db:
  assert db.get(Tablet,t) is None
  assert db.scalars(select(Account).where(Account.tablet_id==t)).all()==[]
 print('PASS: V3 superadmin overview, per-tablet detail, hashed license redaction, role accounts, password reset, guarded deletion and FK cleanup')
