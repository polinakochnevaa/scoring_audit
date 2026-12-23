# в реестре каждой версии модели соответствует отдельная запись
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import ScoringModel, User
from ..schemas import Description, ModelCreate
from ..services import get_entity, log
from .common import read, admin, writer, write, serialize, commit, list_entities, remove

router = APIRouter()


# в реестре каждая версия модели занимает отдельную строку
@router.get('/models')
def models(db: Session = Depends(get_db), user: User = read):
    return list_entities(db, ScoringModel)



# в карточке версии показываем описание и признак наличия параметров для объяснения прогнозов
@router.get('/models/{id}')
def get_model(id: int, db: Session = Depends(get_db), user: User = read):
    return serialize(get_entity(db, ScoringModel, id))



# при регистрации версии сохраняем идентификатор пользователя, который её добавил
@router.post('/models', dependencies=write, status_code=201)
def add_model(body: ModelCreate, db: Session = Depends(get_db), user: User = writer):
    obj = ScoringModel(**body.model_dump(), created_by=user.id)
    db.add(obj)
    try:
        # до записи в журнал получаем идентификатор модели и проверяем уникальность пары названия и версии
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, 'Такая версия уже существует') from exc
    log(db,user,'create','models',obj.id)
    commit(db)
    return serialize(obj)



# новое описание привязываем к выбранной версии и отмечаем правку в журнале
@router.patch('/models/{id}', dependencies=write)
def update_model(id: int, body: Description, db: Session = Depends(get_db), user: User = writer):
    obj = get_entity(db, ScoringModel,id)
    # менять можно только описание, для новых коэффициентов регистрируется другая версия
    obj.description = body.description
    log(db,user,'update','models',id)
    commit(db)
    return serialize(obj)



# удалить версию может администратор, пока на неё не ссылаются выборки и проверки
@router.delete('/models/{id}', dependencies=write)
def delete_model(id: int, db: Session = Depends(get_db), user: User = admin):
    return remove(db,get_entity(db,ScoringModel,id),user)

