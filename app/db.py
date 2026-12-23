# приложение берёт адрес базы из DATABASE_URL, по умолчанию использует локальный файл SQLite
import os
from collections.abc import Iterator
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///./scoring_audit.db')
engine = create_engine(DATABASE_URL, pool_pre_ping=True,
                       connect_args={'check_same_thread': False} if DATABASE_URL.startswith('sqlite') else {})
if DATABASE_URL.startswith('sqlite'):
    # в SQLite проверку внешних ключей нужно включать для каждого нового соединения
    @event.listens_for(engine, 'connect')
    def enable_foreign_keys(connection, _):
        connection.execute('PRAGMA foreign_keys=ON')

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


# через общий базовый класс SQLAlchemy собирает описания таблиц для создания схемы базы данных
class Base(DeclarativeBase):
    pass


# каждый запрос получает отдельную сессию базы данных, которая закрывается после обработки
def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        try:
            # обработчик сам подтверждает изменения, при исключении откатываем незавершённую транзакцию
            yield session
        except Exception:
            session.rollback()
            raise
