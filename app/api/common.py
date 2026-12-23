# общие правила доступа и обработки записей используются во всех разделах API
from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import ScoringModel
from ..security import current_user, protect_write, require_roles
from ..services import log

read = Depends(current_user)
admin = Depends(require_roles('admin'))
# проверку может запустить аналитик, валидатор или администратор
writer = Depends(require_roles('admin','analyst','validator'))
# право менять заключение есть только у валидатора и администратора
validator = Depends(require_roles('admin','validator'))
# проверка заголовка запроса выполняется отдельно от проверки роли
write = [Depends(protect_write)]


# готовим поля записи для ответа API и отдельно отмечаем наличие параметров модели
def serialize(obj):
    # в обычные ответы API не включаем хеш пароля, параметры модели и полный HTML отчёта
    hidden = {'password_hash','artifact','html'}
    result = {col.name: getattr(obj, col.name) for col in obj.__table__.columns if col.name not in hidden}
    if isinstance(obj, ScoringModel):
        result['explainable'] = obj.artifact is not None
    return result



# при нарушении уникальности или внешнего ключа возвращаем клиенту код конфликта 409
def commit(db):
    try:
        db.commit()
    except IntegrityError as exc:
        # при конфликте ключей отменяем всю операцию вместе с записью в журнале
        db.rollback()
        raise HTTPException(409, 'Запись уже существует или связана с другими данными') from exc



# общий порядок для всех списков выводит записи с большими идентификаторами первыми
def list_entities(db, entity):
    return [serialize(x) for x in db.scalars(select(entity).order_by(entity.id.desc())).all()]



# удаление записи и действие в журнале подтверждаем одной транзакцией
def remove(db, obj, user):
    log(db, user, 'delete', obj.__tablename__, obj.id)
    db.delete(obj)
    commit(db)
    return {'deleted': True}

