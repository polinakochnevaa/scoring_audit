"""REST API: reports."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import Audit, Dataset, Report, ScoringModel, User
from ..schemas import Named
from ..services import get_entity, log
from ..reporting import render_report
from .common import read, admin, writer, write, serialize, commit, list_entities, remove

router = APIRouter()


@router.get('/reports')
def reports(db: Session = Depends(get_db), user: User = read):
    return list_entities(db,Report)



@router.get('/reports/{id}')
def get_report(id: int, db: Session = Depends(get_db), user: User = read):
    return serialize(get_entity(db, Report, id))



@router.post('/audits/{id}/reports', dependencies=write, status_code=201)
def generate_report(id: int, body: Named, db: Session = Depends(get_db), user: User = read):
    audit = get_entity(db,Audit,id)
    if audit.status != "completed":
        raise HTTPException(409, "Отчет доступен только для завершенной проверки")
    model = get_entity(db,ScoringModel,audit.model_id)
    dataset = get_entity(db,Dataset,audit.dataset_id)
    obj = Report(audit_id=id,title=body.title,html=render_report(audit,body.title,f'{model.name} / {model.version}',dataset.filename))
    db.add(obj)
    db.flush()
    obj.file_path = f'/api/reports/{obj.id}/download'
    log(db,user,'generate','reports',obj.id)
    commit(db)
    return serialize(obj)



@router.patch('/reports/{id}', dependencies=write)
def rename_report(id: int, body: Named, db: Session = Depends(get_db), user: User = writer):
    obj = get_entity(db,Report,id)
    audit = get_entity(db,Audit,obj.audit_id)
    if audit.status != "completed":
        raise HTTPException(409, "Отчет доступен только для завершенной проверки")
    model = get_entity(db,ScoringModel,audit.model_id)
    dataset = get_entity(db,Dataset,audit.dataset_id)
    obj.title = body.title
    obj.html = render_report(audit,body.title,f'{model.name} / {model.version}',dataset.filename)
    log(db,user,'rename','reports',id)
    commit(db)
    return serialize(obj)



@router.get('/reports/{id}/download', response_class=HTMLResponse)
def download_report(id: int, db: Session = Depends(get_db), user: User = read):
    obj = get_entity(db,Report,id)
    log(db,user,'download','reports',id)
    commit(db)
    return HTMLResponse(obj.html,headers={'Content-Disposition':f'attachment; filename="audit-report-{id}.html"','X-Content-Type-Options':'nosniff'})



@router.delete('/reports/{id}', dependencies=write)
def delete_report(id: int, db: Session = Depends(get_db), user: User = admin):
    return remove(db,get_entity(db,Report,id),user)

