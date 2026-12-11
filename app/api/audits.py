"""REST API: audits."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import Audit, User, SystemSettings
from ..schemas import AuditCreate, AuditUpdate
from ..services import get_entity, log, run_audit
from .common import read, admin, writer, validator, write, serialize, commit, list_entities, remove

router = APIRouter()


@router.get('/audits')
def audits(db: Session = Depends(get_db), user: User = read):
    return list_entities(db,Audit)



@router.get('/audits/{id}')
def audit_detail(id: int, db: Session = Depends(get_db), user: User = read):
    return serialize(get_entity(db,Audit,id))



@router.post('/audits', dependencies=write, status_code=201)
def create_audit(body: AuditCreate, db: Session = Depends(get_db), user: User = writer):
    defaults = db.get(SystemSettings, 1)
    if defaults:
        body = AuditCreate.model_validate({**defaults.values, **body.model_dump(exclude_unset=True)})
    obj = run_audit(db,body,user.id,publish_status=True)
    log(db,user,'run' if obj.status == 'completed' else 'run_failed','audits',obj.id)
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
    obj = get_entity(db, Audit, id)
    if obj.status in ('pending', 'running'):
        raise HTTPException(409, 'Нельзя удалить выполняющуюся проверку')
    return remove(db, obj, user)

