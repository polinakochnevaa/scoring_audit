"""REST API: models."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import ScoringModel, User
from ..schemas import Description, ModelCreate
from ..services import get_entity, log
from .common import read, admin, writer, write, serialize, commit, list_entities, remove

router = APIRouter()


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

