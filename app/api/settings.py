"""REST API: settings."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import User, SystemSettings
from ..schemas import AuditSettings
from ..services import log
from .common import read, admin, write, commit

router = APIRouter()


@router.get('/settings')
def get_settings(db: Session = Depends(get_db), user: User = read):
    obj = db.get(SystemSettings, 1)
    return AuditSettings.model_validate(obj.values if obj else {}).model_dump()



@router.put('/settings', dependencies=write)
def update_settings(body: AuditSettings, db: Session = Depends(get_db), user: User = admin):
    obj = db.get(SystemSettings, 1)
    if obj is None:
        obj = SystemSettings(id=1, values=body.model_dump())
        db.add(obj)
    else:
        obj.values = body.model_dump()
    log(db, user, 'update', 'system_settings', 1)
    commit(db)
    return obj.values

