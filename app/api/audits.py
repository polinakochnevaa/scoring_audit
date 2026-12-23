# через API можно запустить проверку, получить результаты и добавить заключение
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import Audit, User, SystemSettings
from ..schemas import AuditCreate, AuditUpdate
from ..services import get_entity, log, run_audit
from .common import read, admin, writer, validator, write, serialize, commit, list_entities, remove

router = APIRouter()


# для истории возвращаем все запуски, включая незавершённые и завершившиеся ошибкой
@router.get('/audits')
def audits(db: Session = Depends(get_db), user: User = read):
    return list_entities(db,Audit)



# по номеру проверки получаем её параметры, результаты и заключение валидатора
@router.get('/audits/{id}')
def audit_detail(id: int, db: Session = Depends(get_db), user: User = read):
    return serialize(get_entity(db,Audit,id))



# запускаем анализ выбранной выборки и записываем в журнал, чем закончился расчёт
@router.post('/audits', dependencies=write, status_code=201)
def create_audit(body: AuditCreate, db: Session = Depends(get_db), user: User = writer):
    defaults = db.get(SystemSettings, 1)
    if defaults:
        # явно заданные параметры имеют приоритет над общими настройками, даже если передан ноль
        body = AuditCreate.model_validate({**defaults.values, **body.model_dump(exclude_unset=True)})
    obj = run_audit(db,body,user.id,publish_status=True)
    log(db,user,'run' if obj.status == 'completed' else 'run_failed','audits',obj.id)
    commit(db)
    return serialize(obj)



# валидатор или администратор может добавить заключение и уточнить название проверки
@router.patch('/audits/{id}', dependencies=write)
def update_audit(id: int, body: AuditUpdate, db: Session = Depends(get_db), user: User = validator):
    obj = get_entity(db,Audit,id)
    # при редактировании заключения расчётные показатели остаются прежними
    obj.title, obj.conclusion = body.title, body.conclusion
    log(db,user,'conclusion','audits',id)
    commit(db)
    return serialize(obj)



# администратор может удалить проверку только после остановки расчёта
@router.delete('/audits/{id}', dependencies=write)
def delete_audit(id: int, db: Session = Depends(get_db), user: User = admin):
    obj = get_entity(db, Audit, id)
    # пока расчёт не завершён, его запись нужна для сохранения результатов или сообщения об ошибке
    if obj.status in ('pending', 'running'):
        raise HTTPException(409, 'Нельзя удалить выполняющуюся проверку')
    return remove(db, obj, user)

