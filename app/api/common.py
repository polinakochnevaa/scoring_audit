"""Общие зависимости и операции REST API."""
from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import ScoringModel
from ..security import current_user, protect_write, require_roles
from ..services import log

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

