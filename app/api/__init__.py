# у всех маршрутов этого модуля общий префикс /api
from fastapi import APIRouter
from . import auth, users, models, datasets, audits, reports, logs, settings

router = APIRouter(prefix="/api")
# подключаем обработчики каждого раздела к общему маршрутизатору приложения
router.include_router(auth.router)
router.include_router(users.router)
router.include_router(models.router)
router.include_router(datasets.router)
router.include_router(audits.router)
router.include_router(reports.router)
router.include_router(logs.router)
router.include_router(settings.router)
