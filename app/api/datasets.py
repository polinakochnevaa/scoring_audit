# каждая загруженная выборка относится к конкретной версии модели
from fastapi import APIRouter, Depends, HTTPException, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from pathlib import PurePath
from ..db import get_db
from ..models import Dataset, User, Application
from ..schemas import Named
from ..services import get_entity, log, save_dataset
from ..analytics.importer import MAX_BYTES, ImportErrorCSV, parse_csv
from .common import read, admin, writer, write, serialize, commit, list_entities, remove

router = APIRouter()


# для списка выборок возвращаем сведения о файлах без отдельных заявок
@router.get('/datasets')
def datasets(db: Session = Depends(get_db), user: User = read):
    return list_entities(db,Dataset)



# по номеру выборки можно узнать версию модели, размер выборки и автора загрузки
@router.get('/datasets/{id}')
def get_dataset(id: int, db: Session = Depends(get_db), user: User = read):
    return serialize(get_entity(db, Dataset, id))



# принимаем CSV и номер модели из одной формы, чтобы связать прогнозы с нужной версией
@router.post('/datasets', dependencies=write, status_code=201)
def upload_dataset(model_id: int = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db), user: User = writer):
    # из пути, который прислал браузер, оставляем только имя файла
    filename = PurePath((file.filename or '').replace('\\','/')).name
    if not filename.lower().endswith('.csv') or len(filename) > 255:
        raise HTTPException(422, 'Ожидается файл .csv')
    try:
        # дополнительный байт позволяет заметить превышение лимита, не читая весь большой файл
        rows = parse_csv(file.file.read(MAX_BYTES + 1))
    except ImportErrorCSV as exc:
        raise HTTPException(422,str(exc)) from exc
    # начинаем запись в базу только после успешной проверки всех строк CSV
    obj = save_dataset(db,model_id,filename,rows,user.id)
    log(db,user,'upload','datasets',obj.id)
    commit(db)
    return serialize(obj)



# меняем только отображаемое имя выборки, повторно загружать заявки не нужно
@router.patch('/datasets/{id}', dependencies=write)
def rename_dataset(id: int, body: Named, db: Session = Depends(get_db), user: User = writer):
    obj = get_entity(db,Dataset,id)
    obj.filename = body.title
    log(db,user,'rename','datasets',id)
    commit(db)
    return serialize(obj)



# при удалении выборки база удалит её заявки, если на выборку не ссылаются проверки
@router.delete('/datasets/{id}', dependencies=write)
def delete_dataset(id: int, db: Session = Depends(get_db), user: User = admin):
    return remove(db,get_entity(db,Dataset,id),user)



# для фильтра проверки выбираем уникальные непустые метки групп и сортируем их
@router.get('/datasets/{id}/groups')
def groups(id: int, db: Session = Depends(get_db), user: User = read):
    get_entity(db,Dataset,id)
    return db.scalars(select(Application.group_label).where(Application.dataset_id == id, Application.group_label.is_not(None)).distinct().order_by(Application.group_label)).all()

