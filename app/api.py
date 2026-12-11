"""REST API; все изменения защищены проверкой роли и CSRF-заголовком."""
from pathlib import PurePath
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .db import get_db
from .models import ActionLog, Audit, Dataset, LoginSession, Report, ScoringModel, User
from .schemas import AuditCreate, AuditUpdate, Description, Login, ModelCreate, Named, UserCreate, UserUpdate
from .security import COOKIE, create_session, current_user, hash_password, protect_write, require_roles, token_digest, verify_password
from .services import get_entity, log, run_audit, save_dataset
from .analytics.importer import MAX_BYTES, ImportErrorCSV, parse_csv
from .reporting import render_report

router = APIRouter(prefix='/api')
read = Depends(current_user)
admin = Depends(require_roles('admin'))
writer = Depends(require_roles('admin','analyst','validator'))
validator = Depends(require_roles('admin','validator'))
write = [Depends(protect_write)]


def serialize(obj):
    hidden = {'password_hash','artifact','html'}
    result = {col.name: getattr(obj, col.name) for col in obj.__table__.columns if col.name not in hidden}
    if isinstance(obj, ScoringModel):
        result['explainable'] = obj.artifact is not None
    return result


def commit(db):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Запись уже существует или связана с другими данными') from exc


def list_entities(db, entity):
    return [serialize(x) for x in db.scalars(select(entity).order_by(entity.id.desc())).all()]


def remove(db, obj, user):
    log(db, user, 'delete', obj.__tablename__, obj.id)
    db.delete(obj)
    commit(db)
    return {'deleted': True}


@router.post('/login', dependencies=write)
def login(body: Login, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, 'Неверный логин или пароль')
    create_session(db, user, response)
    log(db, user, 'login', 'users', user.id)
    commit(db)
    return serialize(user)


@router.post('/logout', dependencies=write)
def logout(request: Request, response: Response, db: Session = Depends(get_db), user: User = read):
    db.execute(delete(LoginSession).where(LoginSession.token_hash == token_digest(request.cookies[COOKIE])))
    log(db, user, 'logout', 'users', user.id)
    commit(db)
    response.delete_cookie(COOKIE)
    return {'ok': True}


@router.get('/me')
def me(user: User = read):
    return serialize(user)


@router.get('/users')
def users(db: Session = Depends(get_db), user: User = admin):
    return list_entities(db, User)


@router.get('/users/{id}')
def get_user(id: int, db: Session = Depends(get_db), user: User = admin):
    return serialize(get_entity(db, User, id))


@router.post('/users', dependencies=write, status_code=201)
def add_user(body: UserCreate, db: Session = Depends(get_db), user: User = admin):
    obj = User(**body.model_dump(exclude={'password'}), password_hash=hash_password(body.password))
    db.add(obj)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, 'Email уже занят') from exc
    log(db, user, 'create','users',obj.id)
    commit(db)
    return serialize(obj)


@router.patch('/users/{id}', dependencies=write)
def update_user(id: int, body: UserUpdate, db: Session = Depends(get_db), user: User = admin):
    obj = get_entity(db, User, id)
    if id == user.id and (not body.active or body.role != 'admin'):
        raise HTTPException(409, 'Нельзя лишить себя прав администратора')
    for k,v in body.model_dump(exclude={'password'}).items():
        setattr(obj,k,v)
    if body.password:
        obj.password_hash = hash_password(body.password)
        db.execute(delete(LoginSession).where(LoginSession.user_id == id))
    log(db,user,'update','users',id)
    commit(db)
    return serialize(obj)


@router.delete('/users/{id}', dependencies=write)
def delete_user(id: int, db: Session = Depends(get_db), user: User = admin):
    if id == user.id:
        raise HTTPException(409, 'Нельзя удалить собственную запись')
    # деактивация сохраняет историю действий и ссылки на автора проверок
    obj = get_entity(db, User,id)
    obj.active = False
    db.execute(delete(LoginSession).where(LoginSession.user_id == id))
    log(db,user,'deactivate','users',id)
    commit(db)
    return serialize(obj)


@router.get('/models')
def models(db: Session = Depends(get_db), user: User = read):
    return list_entities(db, ScoringModel)


@router.get('/models/{id}')
def get_model(id: int, db: Session = Depends(get_db), user: User = read):
    return serialize(get_entity(db, ScoringModel, id))


@router.post('/models', dependencies=write, status_code=201)
def add_model(body: ModelCreate, db: Session = Depends(get_db), user: User = writer):
    obj = ScoringModel(**body.model_dump(), created_by=user.id)
    db.add(obj)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, 'Такая версия уже существует') from exc
    log(db,user,'create','models',obj.id)
    commit(db)
    return serialize(obj)


@router.patch('/models/{id}', dependencies=write)
def update_model(id: int, body: Description, db: Session = Depends(get_db), user: User = writer):
    obj = get_entity(db, ScoringModel,id)
    obj.description = body.description
    log(db,user,'update','models',id)
    commit(db)
    return serialize(obj)


@router.delete('/models/{id}', dependencies=write)
def delete_model(id: int, db: Session = Depends(get_db), user: User = admin):
    return remove(db,get_entity(db,ScoringModel,id),user)


@router.get('/datasets')
def datasets(db: Session = Depends(get_db), user: User = read):
    return list_entities(db,Dataset)


@router.get('/datasets/{id}')
def get_dataset(id: int, db: Session = Depends(get_db), user: User = read):
    return serialize(get_entity(db, Dataset, id))


@router.post('/datasets', dependencies=write, status_code=201)
def upload_dataset(model_id: int = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db), user: User = writer):
    filename = PurePath((file.filename or '').replace('\\','/')).name
    if not filename.lower().endswith('.csv') or len(filename) > 255:
        raise HTTPException(422, 'Ожидается файл .csv')
    try:
        rows = parse_csv(file.file.read(MAX_BYTES + 1))
    except ImportErrorCSV as exc:
        raise HTTPException(422,str(exc)) from exc
    obj = save_dataset(db,model_id,filename,rows,user.id)
    log(db,user,'upload','datasets',obj.id)
    commit(db)
    return serialize(obj)


@router.patch('/datasets/{id}', dependencies=write)
def rename_dataset(id: int, body: Named, db: Session = Depends(get_db), user: User = writer):
    obj = get_entity(db,Dataset,id)
    obj.filename = body.title
    log(db,user,'rename','datasets',id)
    commit(db)
    return serialize(obj)


@router.delete('/datasets/{id}', dependencies=write)
def delete_dataset(id: int, db: Session = Depends(get_db), user: User = admin):
    return remove(db,get_entity(db,Dataset,id),user)


@router.get('/datasets/{id}/groups')
def groups(id: int, db: Session = Depends(get_db), user: User = read):
    from .models import Application
    get_entity(db,Dataset,id)
    return db.scalars(select(Application.group_label).where(Application.dataset_id == id, Application.group_label.is_not(None)).distinct().order_by(Application.group_label)).all()


@router.get('/audits')
def audits(db: Session = Depends(get_db), user: User = read):
    return list_entities(db,Audit)


@router.get('/audits/{id}')
def audit_detail(id: int, db: Session = Depends(get_db), user: User = read):
    return serialize(get_entity(db,Audit,id))


@router.post('/audits', dependencies=write, status_code=201)
def create_audit(body: AuditCreate, db: Session = Depends(get_db), user: User = writer):
    obj = run_audit(db,body,user.id)
    log(db,user,'run','audits',obj.id)
    commit(db)
    return serialize(obj)


@router.patch('/audits/{id}', dependencies=write)
def update_audit(id: int, body: AuditUpdate, db: Session = Depends(get_db), user: User = validator):
    obj = get_entity(db,Audit,id)
    obj.title, obj.conclusion = body.title, body.conclusion
    log(db,user,'conclusion','audits',id)
    commit(db)
    return serialize(obj)


@router.delete('/audits/{id}', dependencies=write)
def delete_audit(id: int, db: Session = Depends(get_db), user: User = admin):
    return remove(db,get_entity(db,Audit,id),user)


@router.get('/reports')
def reports(db: Session = Depends(get_db), user: User = read):
    return list_entities(db,Report)


@router.get('/reports/{id}')
def get_report(id: int, db: Session = Depends(get_db), user: User = read):
    return serialize(get_entity(db, Report, id))


@router.post('/audits/{id}/reports', dependencies=write, status_code=201)
def generate_report(id: int, body: Named, db: Session = Depends(get_db), user: User = read):
    audit = get_entity(db,Audit,id)
    model = get_entity(db,ScoringModel,audit.model_id)
    dataset = get_entity(db,Dataset,audit.dataset_id)
    obj = Report(audit_id=id,title=body.title,html=render_report(audit,body.title,f'{model.name} / {model.version}',dataset.filename))
    db.add(obj)
    db.flush()
    obj.file_path = f'/api/reports/{obj.id}/download'
    log(db,user,'generate','reports',obj.id)
    commit(db)
    return serialize(obj)


@router.patch('/reports/{id}', dependencies=write)
def rename_report(id: int, body: Named, db: Session = Depends(get_db), user: User = writer):
    obj = get_entity(db,Report,id)
    audit = get_entity(db,Audit,obj.audit_id)
    model = get_entity(db,ScoringModel,audit.model_id)
    dataset = get_entity(db,Dataset,audit.dataset_id)
    obj.title = body.title
    obj.html = render_report(audit,body.title,f'{model.name} / {model.version}',dataset.filename)
    log(db,user,'rename','reports',id)
    commit(db)
    return serialize(obj)


@router.get('/reports/{id}/download', response_class=HTMLResponse)
def download_report(id: int, db: Session = Depends(get_db), user: User = read):
    obj = get_entity(db,Report,id)
    log(db,user,'download','reports',id)
    commit(db)
    return HTMLResponse(obj.html,headers={'Content-Disposition':f'attachment; filename="audit-report-{id}.html"','X-Content-Type-Options':'nosniff'})


@router.delete('/reports/{id}', dependencies=write)
def delete_report(id: int, db: Session = Depends(get_db), user: User = admin):
    return remove(db,get_entity(db,Report,id),user)


@router.get('/logs')
def logs(db: Session = Depends(get_db), user: User = admin):
    return list_entities(db,ActionLog)
