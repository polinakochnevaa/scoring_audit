# при входе создаём серверную сессию, при выходе удаляем её и очищаем cookie
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import LoginSession, User
from ..schemas import Login
from ..security import COOKIE, create_session, token_digest, verify_password
from ..services import log
from .common import read, write, serialize, commit

router = APIRouter()


# при успешном входе создаём сессию и передаём браузеру данные пользователя для настройки меню
@router.post('/login', dependencies=write)
def login(body: Login, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    # одинаковый ответ при ошибке входа скрывает, зарегистрирован ли адрес
    if not user or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, 'Неверный логин или пароль')
    create_session(db, user, response)
    log(db, user, 'login', 'users', user.id)
    commit(db)
    return serialize(user)



# завершаем только текущую сессию, остальные устройства остаются подключёнными
@router.post('/logout', dependencies=write)
def logout(request: Request, response: Response, db: Session = Depends(get_db), user: User = read):
    db.execute(delete(LoginSession).where(LoginSession.token_hash == token_digest(request.cookies[COOKIE])))
    log(db, user, 'logout', 'users', user.id)
    commit(db)
    response.delete_cookie(COOKIE)
    return {'ok': True}



# после перезагрузки страницы браузер запрашивает профиль владельца действующей сессии
@router.get('/me')
def me(user: User = read):
    return serialize(user)

