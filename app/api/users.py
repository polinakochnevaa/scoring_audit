# администратор управляет учётными записями и назначает роли
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import LoginSession, User
from ..schemas import UserCreate, UserUpdate
from ..security import hash_password
from ..services import get_entity, log
from .common import admin, write, serialize, commit, list_entities

router = APIRouter()


# в списке для администратора оставляем и активных, и отключённых пользователей
@router.get('/users')
def users(db: Session = Depends(get_db), user: User = admin):
    return list_entities(db, User)



# при редактировании учётной записи возвращаем профиль без хеша пароля
@router.get('/users/{id}')
def get_user(id: int, db: Session = Depends(get_db), user: User = admin):
    return serialize(get_entity(db, User, id))



# создаём пользователя с выбранной ролью и отклоняем повторную регистрацию того же адреса
@router.post('/users', dependencies=write, status_code=201)
def add_user(body: UserCreate, db: Session = Depends(get_db), user: User = admin):
    # исключаем исходный пароль из полей пользователя и передаём в базу только его хеш
    obj = User(**body.model_dump(exclude={'password'}), password_hash=hash_password(body.password))
    db.add(obj)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, 'Email уже занят') from exc
    log(db, user, 'create','users',obj.id)
    commit(db)
    return serialize(obj)



# администратор может сменить роль, пароль и статус учётной записи
@router.patch('/users/{id}', dependencies=write)
def update_user(id: int, body: UserUpdate, db: Session = Depends(get_db), user: User = admin):
    obj = get_entity(db, User, id)
    # администратор не может случайно заблокировать себе доступ к управлению пользователями
    if id == user.id and (not body.active or body.role != 'admin'):
        raise HTTPException(409, 'Нельзя лишить себя прав администратора')
    for k,v in body.model_dump(exclude={'password'}).items():
        setattr(obj,k,v)
    # после смены пароля пользователю придётся заново войти на всех устройствах
    if body.password:
        obj.password_hash = hash_password(body.password)
        db.execute(delete(LoginSession).where(LoginSession.user_id == id))
    log(db,user,'update','users',id)
    commit(db)
    return serialize(obj)



# вместо удаления истории пользователя отключаем учётную запись и завершаем все её сессии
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

