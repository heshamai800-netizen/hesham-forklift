"""Regression: create tablet with FK enforcement must insert parent before children."""
import os, pathlib, tempfile
from sqlalchemy import event, select
from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as tmp:
    os.environ['DATABASE_URL'] = 'sqlite:///' + str(pathlib.Path(tmp) / 'fktest.db')
    os.environ.pop('RENDER',None)
    os.environ.pop('RENDER_SERVICE_ID',None)
    os.environ['SUPERADMIN_TOKEN'] = 'A'*48
    os.environ['LICENSE_KEY_PEPPER'] = 'B'*48
    import server
    @event.listens_for(server.engine, 'connect')
    def enable_fk(dbapi_conn, connection_record):
        cursor=dbapi_conn.cursor();cursor.execute('PRAGMA foreign_keys=ON');cursor.close()
    with TestClient(server.app) as client:
        r=client.post('/api/v1/superadmin/tablets',json={'name':'Regression forklift'},headers={'Authorization':'Bearer '+'A'*48})
        assert r.status_code==200, r.text
        assert r.json()['tablet_id']=='0001'
        with server.SessionLocal() as db:
            assert db.get(server.Tablet,'0001') is not None
            children=db.scalars(select(server.CheckItem).where(server.CheckItem.tablet_id=='0001')).all()
            assert len(children)==10, len(children)
    print('PASS: FK enforced; Tablet 0001 persisted before 10 checklist items')
