"""Isolated test of TTL cache and tenant isolation without requiring Redis service."""
import os,tempfile,pathlib
with tempfile.TemporaryDirectory() as td:
 os.environ['DATABASE_URL']='sqlite:///'+str(pathlib.Path(td)/'db.sqlite')
 os.environ['SUPERADMIN_TOKEN']='root_'+'x'*48
 os.environ['LICENSE_KEY_PEPPER']='pepper_'+'y'*48
 os.environ.pop('HESHTAB_TRANSIENT_REDIS_URL',None)
 import server
 a=b'\xff\xd8\xff'+b'x'*48+b'\xff\xd9'
 server.put_transient_snapshot('0001',1,a)
 assert server.get_transient_snapshot('0001',1)[0]==a
 assert server.get_transient_snapshot('0002',1) is None
 server._put_frame('violation','0001','abc',a)
 assert server._get_frame('violation','0001','abc')==a
 assert server._get_frame('violation','0002','abc') is None
 class StubRedis:
  def __init__(self):self.data={};self.ttl={}
  def setex(self,key,seconds,value):self.data[key]=value;self.ttl[key]=seconds
  def get(self,key):return self.data.get(key)
 shared=StubRedis();server.REDIS_CLIENT=shared
 server.put_transient_snapshot('0001',2,a)
 assert server.get_transient_snapshot('0001',2)[0]==a
 assert server.get_transient_snapshot('0002',2) is None
 assert list(shared.ttl.values())==[120]
 assert '0001' not in list(shared.data)[0]
 print('PASS V10.2 snapshot cache tenant isolation, shared cache TTL and opaque keys')
