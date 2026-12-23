# проверяем API на отдельной базе с пользователем для каждой из четырёх ролей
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


# для каждого теста создаём отдельные таблицы и учётные записи, а после него освобождаем ресурсы
@pytest.fixture
def client(tmp_path):
    postgres = os.getenv('TEST_DATABASE_URL')
    if postgres:
        # для каждого теста PostgreSQL создаём отдельную схему со своими таблицами
        schema = 'test_' + uuid4().hex
        admin_engine = create_engine(postgres)
        with admin_engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA {schema}'))
        engine = create_engine(postgres, connect_args={'options': f'-csearch_path={schema}'})
    else:
        engine = create_engine(f'sqlite:///{tmp_path}/test.db', connect_args={'check_same_thread':False})
        # в тестовой SQLite включаем ту же проверку связей, что и при обычном запуске
        @event.listens_for(engine, 'connect')
        def fk(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with factory() as db:
        hashed = hash_password(PASSWORD)
        db.add_all(User(email=f'{role}@test.local', full_name=role, role=role, password_hash=hashed) for role in ['admin','analyst','validator','manager'])
        db.commit()
    # запросы тестового клиента получают сессию из той же базы, где созданы тестовые пользователи
    def override():
        with factory() as db:
            yield db
    # на время теста направляем запросы FastAPI в тестовую базу
    app.dependency_overrides[get_db] = override
    # таблицы уже созданы, поэтому пропускаем обычный запуск приложения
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


# выбираем тестовую учётную запись по роли и сохраняем сессию в клиенте
def login(c, role):
    return c.post('/api/login',json={'email':f'{role}@test.local','password':PASSWORD})


# регистрируем версию и загружаем четыре заявки для сравнения двух групп
def model_and_dataset(c):
    m = c.post('/api/models',json={'name':'Test','version':'1'}).json()
    d = c.post('/api/datasets', data={'model_id':m['id']}, files={'file':('test.csv',b'external_key,score,actual_default,group_label\na,.1,0,A\nb,.2,1,A\nc,.8,0,B\nd,.9,1,B\n','text/csv')})
    assert d.status_code == 201, d.text
    return m, d.json()


# проверяем границы прав руководителя и отказ при запросе без защитного заголовка
def test_access_and_csrf(client):
    c,_ = client
    # различаем запрос без входа в систему и запрос пользователя с недостаточными правами
    assert c.get('/api/models').status_code == 401
    assert login(c,'manager').status_code == 200
    assert c.post('/api/models',json={'name':'X','version':'1'}).status_code == 403
    assert c.get('/api/users').status_code == 403
    assert c.get('/api/models').status_code == 200
    assert c.post('/api/logout',headers={'X-Requested-With':''}).status_code == 403
    assert c.post('/api/logout').status_code == 200
    assert c.get('/api/me').status_code == 401


# проходим путь от загрузки данных аналитиком до скачивания отчёта руководителем
def test_complete_workflow(client):
    c,factory = client
    assert login(c,'analyst').status_code == 200
    m,d = model_and_dataset(c)
    assert c.get(f'/api/datasets/{d["id"]}/groups').json() == ['A','B']
    response = c.post('/api/audits',json={'title':'Audit','dataset_id':d['id'],'min_group_size':2})
    assert response.status_code == 201, response.text
    audit = response.json()
    # в тестовой выборке одной группе одобрили все заявки, другой отказали по всем заявкам
    assert audit['result']['fairness']['dp_difference'] == 1
    assert c.patch(f'/api/audits/{audit["id"]}',json={'title':'Audit','conclusion':'text'}).status_code == 403
    assert login(c,'validator').status_code == 200
    assert c.patch(f'/api/audits/{audit["id"]}',json={'title':'Audit','conclusion':'Проверено'}).status_code == 200
    assert login(c,'manager').status_code == 200
    # руководитель формирует отчёт с заключением, которое до этого добавил валидатор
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


# проверяем запрет входа после отключения пользователя и отказ в загрузке некорректного CSV
def test_user_management_and_bad_upload(client):
    c,_ = client
    assert login(c,'admin').status_code == 200
    u = c.post('/api/users',json={'email':'new@test.local','password':PASSWORD,'role':'analyst','full_name':'New'})
    assert u.status_code == 201
    assert 'password_hash' not in u.json()
    assert c.delete(f'/api/users/{u.json()["id"]}').status_code == 200
    assert c.post('/api/login',json={'email':'new@test.local','password':PASSWORD}).status_code == 401
    m = c.post('/api/models',json={'name':'Test','version':'1'}).json()
    # вероятность дефолта выше единицы должна привести к отклонению всего файла
    response = c.post('/api/datasets',data={'model_id':m['id']},files={'file':('bad.csv',b'external_key,score\na,2\n','text/csv')})
    assert response.status_code == 422
    assert c.get('/api/datasets').json() == []


# проверяем размеры коэффициентов модели и условия выбора базовой проверки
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
    # разные пороги делают проверки несопоставимыми даже на одной выборке
    comparison = c.post('/api/audits',json={'title':'Compare','dataset_id':d['id'],'threshold':.6,'baseline_id':base.json()['id']})
    assert comparison.status_code == 422
    assert c.get('/api/models/'+str(m['id'])).status_code == 200


# проверяем доступность страницы входа, скриптов, стилей и описания маршрутов API
def test_static_and_openapi(client):
    c,_ = client
    assert c.get('/').status_code == 200
    assert 'login-form' in c.get('/').text
    assert c.get('/static/app.js').status_code == 200
    assert c.get('/static/style.css').status_code == 200
    assert c.get('/plotly.js').status_code == 200
    assert '/api/audits' in c.get('/openapi.json').json()['paths']


# сравниваем запуск с настройками администратора и запуск с собственным порогом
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
    # порог из запроса должен заменить общую настройку только для текущего запуска
    explicit = c.post('/api/audits',json={'title':'Override','dataset_id':d['id'],'threshold':.8}).json()
    assert explicit['settings']['threshold'] == .8


# ошибка должна остаться в истории, а формирование отчёта по ней должно быть запрещено
def test_failed_audit_is_persisted_and_report_blocked(client):
    c,factory = client
    login(c,'analyst')
    _,d = model_and_dataset(c)
    # запись о запуске создаётся даже при ошибке анализа, поэтому проверяем и код ответа, и статус проверки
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


# проверяем сохранность выданного отчёта при изменении связанных записей и порядок их удаления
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
    # после правок в проверке и выборке у сохранённого отчёта должен измениться только заголовок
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
