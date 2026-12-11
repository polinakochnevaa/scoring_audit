"""Операции с данными, запуск проверки и сохранение результатов."""
import logging
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from .models import ActionLog, Application, Audit, Dataset, Finding, Metric, ScoringModel, now
from .analytics.metrics import analyze
from .schemas import AuditCreate


def get_entity(db, entity, entity_id):
    obj = db.get(entity, entity_id)
    if obj is None:
        raise HTTPException(404, 'Запись не найдена')
    return obj


def log(db, user, action, entity, entity_id=None):
    db.add(ActionLog(user_id=user.id if user else None, action=action, entity=entity, entity_id=entity_id))


def save_dataset(db: Session, model_id: int, filename: str, rows: list[dict], user_id: int) -> Dataset:
    get_entity(db, ScoringModel, model_id)
    dataset = Dataset(model_id=model_id, filename=filename, row_count=len(rows), uploaded_by=user_id)
    db.add(dataset)
    db.flush()
    db.add_all(Application(dataset_id=dataset.id, **row) for row in rows)
    return dataset


def run_audit(db: Session, config: AuditCreate, user_id: int, *, publish_status: bool = False) -> Audit:
    started = now()
    dataset = get_entity(db, Dataset, config.dataset_id)
    model = get_entity(db, ScoringModel, dataset.model_id)
    baseline = get_entity(db, Audit, config.baseline_id) if config.baseline_id else None
    if baseline:
        if baseline.status != 'completed':
            raise HTTPException(422, 'Базовая проверка должна быть завершена')
        comparable = ('threshold', 'decision_source', 'target', 'min_group_size')
        if (any(baseline.settings[k] != getattr(config, k) for k in comparable)
                or set(baseline.settings['groups']) != set(config.groups)):
            raise HTTPException(422, 'Базовая проверка должна иметь те же группы, порог, источник решения, целевое событие и минимум группы')
    audit = Audit(model_id=model.id, dataset_id=dataset.id, initiated_by=user_id, baseline_id=config.baseline_id,
                  threshold=config.threshold, settings=config.model_dump(mode='json'), result={},
                  title=config.title, status='pending', started_at=started)
    db.add(audit)
    db.flush()
    if publish_status:
        db.commit()
    audit.status = 'running'
    db.flush()
    if publish_status:
        db.commit()
    try:
        with db.begin_nested():
            apps = db.scalars(select(Application).where(Application.dataset_id == dataset.id).order_by(Application.id)).all()
            rows = [{k: getattr(a, k) for k in ('external_key','score','decision','actual_default','group_label','features')} for a in apps]
            result = analyze(rows, config, model.artifact, baseline.result if baseline else None)
            persist_results(db, audit, config, result)
            audit.result = result
            audit.status = 'completed'
    except Exception as exc:
        logging.getLogger(__name__).exception('Audit %s failed', audit.id)
        audit.status = 'failed'
        audit.result = {'error': str(exc) if isinstance(exc, ValueError) else 'Внутренняя ошибка анализа; см. журнал сервера.'}
    audit.finished_at = now()
    return audit


def persist_results(db: Session, audit: Audit, config: AuditCreate, result: dict) -> None:
    references = {'roc_auc': config.min_auc, 'false_denial': config.max_false_denial,
                  'false_approval': config.max_false_approval, 'dp_difference': config.max_dp, 'eo_difference': config.max_eo}
    values = {**result['quality'], **result['fairness'], 'approval_rate': result['approval_rate'], 'mean_score': result['mean_score']}
    for key, value in values.items():
        if key != 'confusion':
            db.add(Metric(audit_id=audit.id, metric_name=key, metric_value=value, reference_value=references.get(key)))
    for group in result['groups']:
        for key in ('approval_rate','tpr','fpr'):
            db.add(Metric(audit_id=audit.id, metric_name=key, group_label=group['group'], metric_value=group[key]))
    for key, item in result['stability'].items():
        db.add(Metric(audit_id=audit.id, metric_name=f'drift_{key}', metric_value=item['current'] if key == 'psi' else item['delta'], reference_value=config.max_psi if key == 'psi' else config.max_drift))
    db.add_all(Finding(audit_id=audit.id, **finding) for finding in result['findings'])
