# журнал действий доступен только администратору
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import ActionLog, User
from .common import admin, list_entities

router = APIRouter()


# администратор получает историю действий, начиная с последних записей журнала
@router.get('/logs')
def logs(db: Session = Depends(get_db), user: User = admin):
    return list_entities(db,ActionLog)

