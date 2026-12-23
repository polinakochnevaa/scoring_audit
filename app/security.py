# при входе проверяем пароль, при обращении к закрытым разделам — сессию и права пользователя
import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, Header, HTTPException, Request, Response
from sqlalchemy.orm import Session
from .db import get_db
from .models import LoginSession, User

hasher = PasswordHasher()
COOKIE = 'audit_session'


# перед сохранением учётной записи преобразуем пароль в хеш Argon2id
def hash_password(password: str) -> str:
    # для каждого пароля Argon2id создаёт случайную соль и включает её в строку хеша
    return hasher.hash(password)


# при несовпадении пароля возвращаем отказ во входе, обрабатывая исключение библиотеки
def verify_password(password: str, password_hash: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except VerificationError:
        return False


# по хешу случайного токена ищем сессию при входящих запросах и выходе из системы
def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# связываем новый токен с пользователем и ограничиваем время действия сессии
def create_session(db: Session, user: User, response: Response) -> None:
    # браузер получает случайный токен, в базе хранится только его хеш
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=token_digest(token), user_id=user.id,
                        expires_at=datetime.now(timezone.utc) + timedelta(hours=8)))
    # сессия и cookie действуют 8 часов, флаг HttpOnly закрывает скриптам доступ к токену
    response.set_cookie(COOKIE, token, httponly=True, samesite='strict',
                        secure=os.getenv('COOKIE_SECURE') == '1', max_age=28800)


# для доступа к закрытым разделам нужны действующая сессия и активная учётная запись
def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE)
    session = db.get(LoginSession, token_digest(token)) if token else None
    if session:
        expiry = session.expires_at
        # время из SQLite может прийти без часового пояса, при записи использовался UTC
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        # повторно читаем учётную запись, чтобы сразу учесть блокировку и смену роли
        user = db.get(User, session.user_id)
        if expiry > datetime.now(timezone.utc) and user and user.active:
            return user
    raise HTTPException(401, 'Необходимо войти в систему')


# для каждого маршрута задаём свой список ролей, которым разрешено выполнить действие
def require_roles(*roles: str):
    # если сессия действительна, но роль не подходит, сервер возвращает 403
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, 'Недостаточно прав')
        return user
    return check


# для запросов на изменение данных требуем заголовок, который добавляет веб-интерфейс
def protect_write(x_requested_with: str = Header(default='')) -> None:
    # нестандартный заголовок недоступен обычной межсайтовой HTML-форме
    if x_requested_with != 'ScoringAudit':
        raise HTTPException(403, 'Требуется заголовок X-Requested-With: ScoringAudit')
