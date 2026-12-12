from fastapi.testclient import TestClient
import os
from uuid import uuid4
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import sessionmaker
import pytest
from app.db import Base, get_db
from app.main import app
from app.models import ActionLog, User, Metric, Finding
from app.security import hash_password

HEADERS = {'X-Requested-With':'ScoringAudit'}
PASSWORD = 'TestPassword2026!'


@pytest.fixture
def client(tmp_path):
    postgres = os.getenv('TEST_DATABASE_URL')
    if postgres:
        schema = 'test_' + uuid4().hex
        admin_engine = create_engine(postgres)
        with admin_engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA {schema}'))
        engine = create_engine(postgres, connect_args={'options': f'-csearch_path={schema}'})
    else:
        engine = create_engine(f'sqlite:///{tmp_path}/test.db', connect_args={'check_same_thread':False})
        @event.listens_for(engine, 'connect')
        def fk(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with factory() as db:
        hashed = hash_password(PASSWORD)
        db.add_all(User(email=f'{role}@test.local', full_name=role, role=role, password_hash=hashed) for role in ['admin','analyst','validator','manager'])
        db.commit()
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    # без lifespan: тестовая БД уже создана, реальная не затрагивается
    try:
        with TestClient(app, headers=HEADERS) as c:
            yield c, factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        if postgres:
            with admin_engine.begin() as conn:
                conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin_engine.dispose()


def login(c, role):
    return c.post('/api/login',json={'email':f'{role}@test.local','password':PASSWORD})


def model_and_dataset(c):
    m = c.post('/api/models',json={'name':'Test','version':'1'}).json()
    d = c.post('/api/datasets', data={'model_id':m['id']}, files={'file':('test.csv',b'external_key,score,actual_default,group_label\na,.1,0,A\nb,.2,1,A\nc,.8,0,B\nd,.9,1,B\n','text/csv')})
    assert d.status_code == 201, d.text
    return m, d.json()


def test_access_and_csrf(client):
    c,_ = client
    assert c.get('/api/models').status_code == 401
    assert login(c,'manager').status_code == 200
    assert c.post('/api/models',json={'name':'X','version':'1'}).status_code == 403
    assert c.get('/api/users').status_code == 403
    assert c.get('/api/models').status_code == 200
    assert c.post('/api/logout',headers={'X-Requested-With':''}).status_code == 403
    assert c.post('/api/logout').status_code == 200
    assert c.get('/api/me').status_code == 401


def test_complete_workflow(client):
    c,factory = client
    assert login(c,'analyst').status_code == 200
    m,d = model_and_dataset(c)
    assert c.get(f'/api/datasets/{d["id"]}/groups').json() == ['A','B']
    response = c.post('/api/audits',json={'title':'Audit','dataset_id':d['id'],'min_group_size':2})
    assert response.status_code == 201, response.text
    audit = response.json()
    assert audit['result']['fairness']['dp_difference'] == 1
    assert c.patch(f'/api/audits/{audit["id"]}',json={'title':'Audit','conclusion':'text'}).status_code == 403
    assert login(c,'validator').status_code == 200
    assert c.patch(f'/api/audits/{audit["id"]}',json={'title':'Audit','conclusion':'Проверено'}).status_code == 200
    assert login(c,'manager').status_code == 200
    report = c.post(f'/api/audits/{audit["id"]}/reports',json={'title':'Report'})
    assert report.status_code == 201, report.text[:500]
    download = c.get(report.json()['file_path'])
    assert download.status_code == 200
    assert 'Проверено' in download.text and 'plotly' in download.text
    assert login(c,'admin').status_code == 200
    assert c.delete(f'/api/models/{m["id"]}').status_code == 409
    with factory() as db:
        assert db.scalars(select(Metric)).first()
        assert db.scalars(select(Finding)).first()
        assert 'download' in [item.action for item in db.scalars(select(ActionLog)).all()]


def test_user_management_and_bad_upload(client):
    c,_ = client
    assert login(c,'admin').status_code == 200
    u = c.post('/api/users',json={'email':'new@test.local','password':PASSWORD,'role':'analyst','full_name':'New'})
    assert u.status_code == 201
    assert 'password_hash' not in u.json()
    assert c.delete(f'/api/users/{u.json()["id"]}').status_code == 200
    assert c.post('/api/login',json={'email':'new@test.local','password':PASSWORD}).status_code == 401
    m = c.post('/api/models',json={'name':'Test','version':'1'}).json()
    response = c.post('/api/datasets',data={'model_id':m['id']},files={'file':('bad.csv',b'external_key,score\na,2\n','text/csv')})
    assert response.status_code == 422
    assert c.get('/api/datasets').json() == []


def test_model_artifact_and_incompatible_baseline(client):
    c,_ = client
    assert login(c,'analyst').status_code == 200
    bad = {'kind':'linear_logit','features':['feature_x'],'coef':[1,2], 'intercept':0,'background':[[0],[1]]}
    assert c.post('/api/models',json={'name':'Bad','version':'1','artifact':bad}).status_code == 422
    good = {**bad,'coef':[1]}
    model = c.post('/api/models',json={'name':'Good','version':'1','artifact':good})
    assert model.status_code == 201
    assert model.json()['explainable'] is True
    assert 'artifact' not in model.json()
    m,d = model_and_dataset(c)
    base = c.post('/api/audits',json={'title':'Base','dataset_id':d['id'],'threshold':.5})
    assert base.status_code == 201
    comparison = c.post('/api/audits',json={'title':'Compare','dataset_id':d['id'],'threshold':.6,'baseline_id':base.json()['id']})
    assert comparison.status_code == 422
    assert c.get('/api/models/'+str(m['id'])).status_code == 200


def test_static_and_openapi(client):
    c,_ = client
    assert c.get('/').status_code == 200
    assert 'login-form' in c.get('/').text
    assert c.get('/static/app.js').status_code == 200
    assert c.get('/static/style.css').status_code == 200
    assert c.get('/plotly.js').status_code == 200
    assert '/api/audits' in c.get('/openapi.json').json()['paths']


def test_admin_defaults_and_explicit_override(client):
    c,_ = client
    assert login(c,'analyst').status_code == 200
    defaults = c.get('/api/settings').json()
    assert c.put('/api/settings',json={**defaults,'threshold':.4}).status_code == 403
    assert login(c,'admin').status_code == 200
    assert c.put('/api/settings',json={**defaults,'threshold':.4,'max_psi':.2}).status_code == 200
    assert login(c,'analyst').status_code == 200
    _,d = model_and_dataset(c)
    audit = c.post('/api/audits',json={'title':'Defaults','dataset_id':d['id'],'min_group_size':2}).json()
    assert audit['settings']['threshold'] == .4
    assert audit['settings']['max_psi'] == .2
    explicit = c.post('/api/audits',json={'title':'Override','dataset_id':d['id'],'threshold':.8}).json()
    assert explicit['settings']['threshold'] == .8


def test_failed_audit_is_persisted_and_report_blocked(client):
    c,factory = client
    login(c,'analyst')
    _,d = model_and_dataset(c)
    response = c.post('/api/audits',json={'title':'Bad group','dataset_id':d['id'],'groups':['Missing']})
    assert response.status_code == 201
    audit = response.json()
    assert audit['status'] == 'failed' and audit['finished_at']
    assert 'отсутствующие группы' in audit['result']['error']
    assert c.get(f'/api/audits/{audit["id"]}').json()['status'] == 'failed'
    assert c.post(f'/api/audits/{audit["id"]}/reports',json={'title':'Bad'}).status_code == 409
    assert c.post('/api/audits',json={'title':'Invalid base','dataset_id':d['id'],'baseline_id':audit['id']}).status_code == 422
    with factory() as db:
        assert 'run_failed' in [item.action for item in db.scalars(select(ActionLog)).all()]


def test_crud_and_report_snapshot(client):
    c,_ = client
    login(c,'admin')
    model,dataset = model_and_dataset(c)
    mid,did = model['id'],dataset['id']
    assert c.patch(f'/api/models/{mid}',json={'description':'Updated'}).json()['description'] == 'Updated'
    assert c.patch(f'/api/datasets/{did}',json={'title':'Renamed.csv'}).json()['filename'] == 'Renamed.csv'
    audit = c.post('/api/audits',json={'title':'CRUD','dataset_id':did,'min_group_size':2}).json()
    aid = audit['id']
    report = c.post(f'/api/audits/{aid}/reports',json={'title':'Initial'}).json()
    rid = report['id']
    url = f'/api/reports/{rid}'
    generated_at = c.get(url).json()['generated_at']
    original = c.get(f'{url}/download').text
    assert c.patch(f'/api/audits/{aid}', json={'title':'New audit name','conclusion':'New conclusion'}).status_code == 200
    assert c.patch(f'/api/datasets/{did}', json={'title':'New.csv'}).status_code == 200
    renamed = c.patch(url, json={'title':'Updated <report> & "name"'})
    assert renamed.status_code == 200
    assert renamed.json()['generated_at'] == generated_at
    escaped = 'Updated &lt;report&gt; &amp; &#34;name&#34;'
    expected = original.replace('<title>Initial</title>', f'<title>{escaped}</title>', 1)
    expected = expected.replace('<h1>Initial</h1>', f'<h1>{escaped}</h1>', 1)
    assert c.get(f'{url}/download').text == expected
    assert c.delete(f'/api/reports/{rid}').status_code == 200
    assert c.get(f'/api/reports/{rid}').status_code == 404
    assert c.delete(f'/api/audits/{aid}').status_code == 200
    assert c.delete(f'/api/datasets/{did}').status_code == 200
    assert c.delete(f'/api/models/{mid}').status_code == 200
