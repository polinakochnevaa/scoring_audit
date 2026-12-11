"""Явное создание демонстрационных учетных записей и двух версий модели."""
import argparse
import os
from sqlalchemy import select
from .db import Base, SessionLocal, engine
from .models import User, ScoringModel, Dataset, Audit
from .security import hash_password
from .analytics.demo import demo_artifact, demo_frame
from .analytics.importer import parse_csv
from .services import save_dataset, run_audit
from .schemas import AuditCreate


def seed(password: str, with_audits: bool = True):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        users = {}
        for role, name in [('admin','Администратор'),('analyst','Риск-аналитик'),('validator','Валидатор'),('manager','Руководитель')]:
            email = f'{role}@demo.local'
            user = db.scalar(select(User).where(User.email == email))
            if not user:
                user = User(email=email, full_name=name, role=role, password_hash=hash_password(password))
                db.add(user)
                db.flush()
            users[role] = user
        baseline = None
        for version in (1,2):
            model = db.scalar(select(ScoringModel).where(ScoringModel.name=='Demo Logistic', ScoringModel.version==f'v{version}'))
            if not model:
                model = ScoringModel(name='Demo Logistic', version=f'v{version}', description='Синтетический эксперимент', artifact=demo_artifact(version), created_by=users['analyst'].id)
                db.add(model)
                db.flush()
            dataset = db.scalar(select(Dataset).where(Dataset.model_id==model.id,Dataset.filename==f'demo_v{version}.csv'))
            if not dataset:
                content = demo_frame(version).to_csv(index=False).encode()
                dataset = save_dataset(db,model.id,f'demo_v{version}.csv',parse_csv(content),users['analyst'].id)
            if with_audits:
                audit = db.scalar(select(Audit).where(Audit.dataset_id==dataset.id,Audit.title==f'Демонстрационная проверка v{version}'))
                if not audit:
                    audit = run_audit(db, AuditCreate(title=f'Демонстрационная проверка v{version}',dataset_id=dataset.id,baseline_id=baseline),users['analyst'].id)
                baseline = audit.id
        db.commit()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-audits', action='store_true')
    args = parser.parse_args()
    password = os.getenv('DEMO_PASSWORD')
    if not password or len(password) < 12:
        parser.error('Задайте DEMO_PASSWORD длиной от 12 символов')
    seed(password, not args.no_audits)
    print('Демонстрационные записи созданы; существующие пароли не изменены.')
