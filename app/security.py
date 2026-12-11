"""Argon2id, серверные сессии и проверка прав на стороне сервера."""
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


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except VerificationError:
        return False


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=token_digest(token), user_id=user.id,
                        expires_at=datetime.now(timezone.utc) + timedelta(hours=8)))
    response.set_cookie(COOKIE, token, httponly=True, samesite='strict',
                        secure=os.getenv('COOKIE_SECURE') == '1', max_age=28800)


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE)
    session = db.get(LoginSession, token_digest(token)) if token else None
    if session:
        expiry = session.expires_at
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        user = db.get(User, session.user_id)
        if expiry > datetime.now(timezone.utc) and user and user.active:
            return user
    raise HTTPException(401, 'Необходимо войти в систему')


def require_roles(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, 'Недостаточно прав')
        return user
    return check


def protect_write(x_requested_with: str = Header(default='')) -> None:
    # нестандартный заголовок недоступен обычной межсайтовой HTML-форме
    if x_requested_with != 'ScoringAudit':
        raise HTTPException(403, 'Требуется заголовок X-Requested-With: ScoringAudit')
