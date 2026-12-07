from contextlib import asynccontextmanager
import logging
import sys
import threading
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.core.config import settings
from app.core.database import SessionLocal, init_db
from app.services.auth_service import bootstrap_from_env_if_configured
from app.services.bulk_queue import bulk_queue_manager
from app.services.ocr_engine import ocr_engine


def _configure_logging() -> logging.Logger:
    level_name = (settings.log_level or "INFO").strip().upper()
    level = getattr(logging, level_name, logging.INFO)
    app_logger = logging.getLogger("pharma_ocr")
    app_logger.setLevel(level)
    app_logger.propagate = False
    if not app_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
        app_logger.addHandler(handler)
    return app_logger


logger = _configure_logging()


def _warmup_worker() -> None:
    started = time.perf_counter()
    logger.info("OCR model warmup started.")
    try:
        ocr_engine.get_ocr()
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        logger.info("OCR model warmup completed in %d ms.", elapsed_ms)
    except Exception:
        logger.exception("OCR model warmup failed.")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info(
        "Starting %s v%s (data_dir=%s, cors_origins=%s, warmup_on_startup=%s, ocr_threads=%d)",
        settings.app_name,
        settings.app_version,
        settings.data_dir,
        settings.cors_origins,
        settings.warmup_on_startup,
        settings.ocr_cpu_threads,
    )
    init_db()
    db = SessionLocal()
    try:
        bootstrap_from_env_if_configured(db)
    finally:
        db.close()
    recovered = bulk_queue_manager.recover_incomplete_jobs()
    if recovered:
        logger.info("Recovered %d incomplete bulk job(s) into sequential queue.", recovered)
    if settings.warmup_on_startup:
        threading.Thread(target=_warmup_worker, daemon=True, name="ocr-warmup").start()
    yield
    logger.info("Shutting down %s cleanly.", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Pharmacy Invoice OCR, Verification & Inventory Management API",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    duration_ms = int((time.perf_counter() - started) * 1000)
    if response.status_code >= 500 or duration_ms >= 5000:
        logger.warning("%s %s -> %d (%d ms)", request.method, request.url.path, response.status_code, duration_ms)
    else:
        logger.debug("%s %s -> %d (%d ms)", request.method, request.url.path, response.status_code, duration_ms)
    return response


@app.get("/", include_in_schema=False)
def root_status() -> dict[str, str]:
    return {
        "service": settings.app_name,
        "version": settings.app_version,
        "status": "ok",
        "health": "/api/health",
    }


app.include_router(router)
