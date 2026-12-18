import os
import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone

# Isolated SQLite test database; never modify the configured development DB.
_tmp = tempfile.TemporaryDirectory()
os.environ['DATABASE_URL'] = 'sqlite:///' + (Path(_tmp.name) / 'test.db').as_posix()
os.environ['JWT_SECRET'] = 'test-only-secret-not-for-use-in-deployment-1234'

from fastapi.testclient import TestClient
from app.db.database import Base, engine, SessionLocal
from app.core.security import hasher
from app.models import User, Warehouse
from app.main import app
import jwt


def test_cp1():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        wh = Warehouse(code='WH-CP1', name='Warehouse A', location='Warehouse A')
        db.add(wh)
        db.flush()
        for name, role in [('operator','operator'),('viewer','viewer'),('admin','admin')]:
            db.add(
                User(
                    username=name,
                    role=role,
                    password_hash=hasher.hash('TestPassword123!'),
                    assigned_warehouse_id=wh.id if role in ('operator', 'viewer') else None,
                )
            )
        db.commit()
        wh_id = wh.id
    with TestClient(app) as c:
        assert c.get('/api/health').status_code == 200
        assert c.get('/api/shipments').status_code == 401
        assert c.post('/api/auth/login', data={'username':'operator','password':'wrong'}).status_code == 401
        def log_in(name):
            r = c.post('/api/auth/login', data={'username':name,'password':'TestPassword123!'})
            assert r.status_code == 200
            return r.json()['access_token']
        token = log_in('operator')
        headers = {'Authorization':'Bearer '+token}
        viewer = {'Authorization':'Bearer '+log_in('viewer')}
        admin = {'Authorization':'Bearer '+log_in('admin')}
        assert c.get('/api/auth/me', headers=admin).json()['role'] == 'admin'
        now = datetime.now(timezone.utc)
        expired = jwt.encode({'sub':'1','iat':now-timedelta(hours=2),'exp':now-timedelta(hours=1)},os.environ['JWT_SECRET'],algorithm='HS256')
        assert c.get('/api/shipments',headers={'Authorization':'Bearer '+expired}).status_code == 401
        payload = {'product_name':'A4 paper','quantity':500,'origin':'Warehouse A','destination':'Warehouse B','origin_warehouse_id':wh_id}
        assert c.post('/api/shipments',json=payload,headers=viewer).status_code == 403
        assert c.post('/api/shipments',json={**payload,'quantity':0},headers=headers).status_code == 422
        with c.websocket_connect('/ws/shipments') as ws:
            ws.send_json({'token':token})
            assert ws.receive_json()['event'] == 'ready'
            r = c.post('/api/shipments',json=payload,headers=headers)
            assert r.status_code == 201, r.text
            tracking = r.json()['tracking_id']
            assert ws.receive_json() == {'event':'shipment:created','tracking_id':tracking}
            path = '/api/shipments/'+tracking
            assert c.get(path, headers=viewer).json()['status'] == 'CREATED'
            assert c.patch(path+'/status',json={'status':'DELIVERED'},headers=headers).status_code == 409
            assert c.patch(path+'/status',json={'status':'DISPATCHED'},headers=viewer).status_code == 403
            assert c.patch(path+'/status',json={'status':'DISPATCHED','location':'Warehouse A'},headers=headers).status_code == 200
            assert ws.receive_json()['event'] == 'shipment:updated'
            assert len(c.get(path+'/history',headers=headers).json()) == 2
            assert c.get('/api/track/'+tracking,headers=viewer).status_code == 200
            assert c.get('/api/dashboard/stats',headers=headers).json()['by_status']['DISPATCHED'] == 1
            assert c.get('/api/shipments/unknown',headers=headers).status_code == 404
        for status in ['IN_TRANSIT','OUT_FOR_DELIVERY','DELIVERED']:
            assert c.patch(path+'/status',json={'status':status},headers=admin).status_code == 200
        assert c.get(path,headers=headers).json()['delivered_at'] is not None
        assert c.patch(path+'/status',json={'status':'CREATED'},headers=headers).status_code == 409
    engine.dispose()
