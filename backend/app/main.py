from contextlib import asynccontextmanager
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.core.config import settings
from app.core.database import SessionLocal, init_db
from app.services.auth_service import bootstrap_from_env_if_configured
from app.services.bulk_queue import bulk_queue_manager
from app.services.ocr_engine import ocr_engine


def _warmup_worker() -> None:
    try:
        ocr_engine.get_ocr()
    except Exception:
        pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        bootstrap_from_env_if_configured(db)
    finally:
        db.close()
    bulk_queue_manager.recover_incomplete_jobs()
    if settings.warmup_on_startup:
        threading.Thread(target=_warmup_worker, daemon=True, name="ocr-warmup").start()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Local-first Pharmacy Invoice OCR, Verification & Inventory Management API",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
