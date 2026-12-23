# общие параметры применяются к новым проверкам и не меняют результаты прошлых запусков
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import User, SystemSettings
from ..schemas import AuditSettings
from ..services import log
from .common import read, admin, write, commit

router = APIRouter()


# форма новой проверки запрашивает текущие пороги и правила принятия решений
@router.get('/settings')
def get_settings(db: Session = Depends(get_db), user: User = read):
    obj = db.get(SystemSettings, 1)
    # до первого сохранения используем значения по умолчанию из схемы AuditSettings
    return AuditSettings.model_validate(obj.values if obj else {}).model_dump()



# только администратор может задать общие параметры для следующих проверок
@router.put('/settings', dependencies=write)
def update_settings(body: AuditSettings, db: Session = Depends(get_db), user: User = admin):
    obj = db.get(SystemSettings, 1)
    # при первом сохранении создаём запись настроек, в дальнейшем обновляем её на месте
    if obj is None:
        obj = SystemSettings(id=1, values=body.model_dump())
        db.add(obj)
    else:
        obj.values = body.model_dump()
    log(db, user, 'update', 'system_settings', 1)
    commit(db)
    return obj.values

