from datetime import datetime, timezone
import logging
from pathlib import Path
import queue
import threading

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core import database
from app.models.entities import BulkJob, BulkJobItem
from app.services.ingestion import compute_sha256, save_uploaded_file, validate_upload
from app.services.invoice_pipeline import process_stored_document_into_invoice
from app.services.ocr_engine import normalize_ocr_mode

logger = logging.getLogger("pharma_ocr.bulk_queue")


class BulkQueueManager:
    """
    Single-worker sequential CPU queue for multi-invoice uploads.
    Ensures only one document enters PaddleOCR / pdfplumber at a time (no parallel model init).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._job_queue: queue.Queue[int] = queue.Queue()
        self._worker: threading.Thread | None = None

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run_loop, name="pharma-ocr-bulk-worker", daemon=True)
                self._worker.start()

    def enqueue_files(
        self,
        db: Session,
        files_payload: list[tuple[str, bytes, str | None]],
        actor: str = "department_staff",
        ocr_mode: str = "adaptive",
    ) -> BulkJob:
        """Persist uploaded files safely and create a QUEUED bulk job processed sequentially."""
        job = BulkJob(
            status="QUEUED",
            ocr_mode=normalize_ocr_mode(ocr_mode),
            total_files=len(files_payload),
            processed_files=0,
            failed_files=0,
            cancel_requested=False,
            created_by=actor,
        )
        db.add(job)
        db.flush()

        any_queued = False
        for filename, content, content_type in files_payload:
            clean_name = Path(filename or "invoice").name
            try:
                ext, mime_type = validate_upload(clean_name, content, content_type)
                file_hash = compute_sha256(content)
                stored_path = save_uploaded_file(clean_name, content, ext)
                db.add(
                    BulkJobItem(
                        job_id=job.id,
                        filename=clean_name,
                        file_hash=file_hash,
                        stored_path=str(stored_path),
                        extension=ext,
                        mime_type=mime_type,
                        status="QUEUED",
                    )
                )
                any_queued = True
            except Exception as exc:
                job.processed_files += 1
                job.failed_files += 1
                db.add(
                    BulkJobItem(
                        job_id=job.id,
                        filename=clean_name,
                        file_hash="",
                        stored_path="",
                        extension="",
                        mime_type=content_type or "application/octet-stream",
                        status="FAILED",
                        error_message=str(exc),
                    )
                )

        if not any_queued:
            job.status = "FAILED" if job.failed_files > 0 else "COMPLETED"
            job.completed_at = datetime.now(timezone.utc)
        db.commit()

        if any_queued:
            self._job_queue.put(job.id)
            self._ensure_worker()

        return db.scalar(select(BulkJob).options(selectinload(BulkJob.items)).where(BulkJob.id == job.id))  # type: ignore[return-value]

    def cancel_job(self, db: Session, job_id: int) -> BulkJob | None:
        job = db.scalar(select(BulkJob).options(selectinload(BulkJob.items)).where(BulkJob.id == job_id))
        if job is None:
            return None
        if job.status in ("COMPLETED", "CANCELLED"):
            return job

        job.cancel_requested = True
        for item in job.items:
            if item.status == "QUEUED":
                item.status = "CANCELLED"
                item.error_message = "Cancelled by user."
        if job.status == "QUEUED":
            job.status = "CANCELLED"
            job.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(job)
        return db

    def retry_failed_items(self, db: Session, job_id: int) -> BulkJob | None:
        job = db.scalar(select(BulkJob).options(selectinload(BulkJob.items)).where(BulkJob.id == job_id))
        if job is None:
            return None

        requeued = 0
        for item in job.items:
            if item.status == "FAILED" and item.stored_path and Path(item.stored_path).exists():
                item.status = "QUEUED"
                item.error_message = None
                job.failed_files = max(0, job.failed_files - 1)
                job.processed_files = max(0, job.processed_files - 1)
                requeued += 1

        if requeued > 0:
            job.cancel_requested = False
            job.status = "QUEUED"
            job.completed_at = None
            db.commit()
            self._job_queue.put(job.id)
            self._ensure_worker()
            db.refresh(job)

        return job

    def recover_incomplete_jobs(self) -> int:
        """
        Reset any RUNNING/QUEUED bulk jobs left incomplete by an unclean shutdown or restart
        and re-enqueue them cleanly on the sequential CPU worker.
        """
        db = database.SessionLocal()
        recovered = 0
        try:
            incomplete = db.scalars(
                select(BulkJob)
                .options(selectinload(BulkJob.items))
                .where(BulkJob.status.in_(["QUEUED", "RUNNING"]), BulkJob.cancel_requested.is_(False))
                .order_by(BulkJob.id.asc())
            ).all()
            for job in incomplete:
                has_pending = False
                for item in job.items:
                    if item.status == "PROCESSING":
                        item.status = "QUEUED"
                    if item.status == "QUEUED":
                        has_pending = True
                if has_pending:
                    job.status = "QUEUED"
                    db.commit()
                    self._job_queue.put(job.id)
                    recovered += 1
                else:
                    job.status = "COMPLETED"
                    job.completed_at = datetime.now(timezone.utc)
                    db.commit()
            if recovered > 0:
                self._ensure_worker()
        finally:
            db.close()
        return recovered

    def _run_loop(self) -> None:
        while True:
            job_id = self._job_queue.get()
            try:
                self._process_job(job_id)
            except Exception:
                logger.exception("Unhandled error in bulk job worker for job_id=%s", job_id)
            finally:
                self._job_queue.task_done()

    def _process_job(self, job_id: int) -> None:
        db = database.SessionLocal()
        try:
            job = db.scalar(select(BulkJob).options(selectinload(BulkJob.items)).where(BulkJob.id == job_id))
            if job is None or job.status == "CANCELLED":
                return

            if job.cancel_requested:
                job.status = "CANCELLED"
                job.completed_at = datetime.now(timezone.utc)
                db.commit()
                return

            job.status = "RUNNING"
            db.commit()

            item_ids = [it.id for it in job.items if it.status == "QUEUED"]
            for item_id in item_ids:
                db.expire_all()
                job = db.get(BulkJob, job_id)
                item = db.get(BulkJobItem, item_id)
                if job is None or item is None:
                    continue

                if job.cancel_requested:
                    item.status = "CANCELLED"
                    item.error_message = "Cancelled before processing."
                    db.commit()
                    continue

                item.status = "PROCESSING"
                db.commit()

                try:
                    inv = process_stored_document_into_invoice(
                        db,
                        stored_path=Path(item.stored_path),
                        clean_name=item.filename,
                        file_hash=item.file_hash,
                        ext=item.extension,
                        mime_type=item.mime_type,
                        run_ocr=True,
                        ocr_mode=job.ocr_mode,
                        actor=job.created_by,
                        audit_action="BULK_UPLOAD_INVOICE",
                    )
                    item = db.get(BulkJobItem, item_id)
                    job = db.get(BulkJob, job_id)
                    if item is not None and job is not None:
                        item.status = "COMPLETED"
                        item.invoice_id = inv.id
                        job.processed_files += 1
                        db.commit()
                except Exception as exc:
                    db.rollback()
                    item = db.get(BulkJobItem, item_id)
                    job = db.get(BulkJob, job_id)
                    if item is not None and job is not None:
                        item.status = "FAILED"
                        item.error_message = str(exc)
                        job.processed_files += 1
                        job.failed_files += 1
                        db.commit()

            db.expire_all()
            job = db.get(BulkJob, job_id)
            if job is not None:
                if job.cancel_requested:
                    for rem in db.scalars(select(BulkJobItem).where(BulkJobItem.job_id == job_id, BulkJobItem.status == "QUEUED")).all():
                        rem.status = "CANCELLED"
                        rem.error_message = "Cancelled by user."
                    job.status = "CANCELLED"
                elif job.failed_files > 0 and job.failed_files == job.total_files:
                    job.status = "FAILED"
                else:
                    job.status = "COMPLETED"
                job.completed_at = datetime.now(timezone.utc)
                db.commit()
        finally:
            db.close()


bulk_queue_manager = BulkQueueManager()
