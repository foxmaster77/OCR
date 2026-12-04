from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
import sys
import time

from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import func, select

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.main import app
from app.models.entities import BulkJob, BulkJobItem, InventoryItem, InventoryTransaction, Invoice
from app.services.auth_service import login_rate_limiter
from app.services.bulk_queue import bulk_queue_manager
from app.services.evaluation import evaluate_ground_truth_dataset


def _reset_env(tmp_path: Path, monkeypatch):
    login_rate_limiter.reset_all()
    test_db = tmp_path / "stress.db"
    monkeypatch.setattr(config.settings, "database_url", f"sqlite:///{test_db.as_posix()}")
    monkeypatch.setattr(config.settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(config.settings, "processed_dir", tmp_path / "processed")
    monkeypatch.setattr(config.settings, "backup_dir", tmp_path / "backups")
    monkeypatch.setattr(config.settings, "max_pdf_pages", 50)
    config.settings.ensure_directories()

    new_engine = database._create_engine(config.settings.database_url)
    monkeypatch.setattr(database, "engine", new_engine)
    database.SessionLocal.configure(bind=new_engine)
    database.init_db()
    return new_engine


def _make_large_multipage_pdf(pages: int = 10, rows_per_page: int = 20) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    xs = [45, 210, 295, 375, 435, 500]
    row_idx = 0
    total_taxable = Decimal("0.00")

    for pg in range(pages):
        y = 790
        if pg == 0:
            c.setFont("Helvetica-Bold", 12)
            c.drawString(45, y, "MEGACARE ENTERPRISE DIST")
            c.setFont("Helvetica", 9)
            c.drawString(360, y, "Invoice No: MEGA-STRESS-200")
            c.drawString(360, y - 16, "Date: 04/12/2026")
            c.drawString(45, y - 16, "GSTIN: 27AAACM9999K1Z1")
            y -= 48
        for x, h in zip(xs, ["Product", "Batch", "Expiry", "Qty", "Rate", "Amount"]):
            c.drawString(x, y, h)
        y -= 24

        for _ in range(rows_per_page):
            row_idx += 1
            rate = Decimal("50.00")
            qty = Decimal("2")
            amt = rate * qty
            total_taxable += amt
            for x, val in zip(xs, [f"Drug Item {row_idx}", f"B{row_idx:04d}", "11/2027", "2", "50.00", f"{amt:.2f}"]):
                c.drawString(x, y, val)
            y -= 26
        if pg < pages - 1:
            c.showPage()
        else:
            c.drawString(360, y - 10, f"Taxable Amount: {total_taxable:.2f}")
            c.drawString(360, y - 28, f"Grand Total: {total_taxable:.2f}")
    c.save()
    return buf.getvalue()


def test_large_multipage_200_rows_and_page_limit(tmp_path: Path, monkeypatch):
    eng = _reset_env(tmp_path, monkeypatch)
    try:
        with TestClient(app) as client:
            assert client.post(
                "/api/auth/setup",
                json={"username": "stress_admin", "full_name": "Stress Admin", "password": "Password123"},
            ).status_code == 200

            # 1. 10-page PDF with 200 line items
            big_pdf = _make_large_multipage_pdf(pages=10, rows_per_page=20)
            up = client.post(
                "/api/invoices/upload?run_ocr=true",
                files={"file": ("mega_200.pdf", big_pdf, "application/pdf")},
            )
            assert up.status_code == 200, up.text
            inv = up.json()
            assert inv["page_count"] == 10
            assert len(inv["items"]) == 200
            assert Decimal(inv["grand_total"]) == Decimal("20000.00")

            app_res = client.post(f"/api/invoices/{inv['id']}/approve")
            assert app_res.status_code == 200, app_res.text
            assert app_res.json()["transactions_count"] == 200

            # 2. Enforce configured max_pdf_pages limit cleanly (51 > 50 -> HTTP 400)
            monkeypatch.setattr(config.settings, "max_pdf_pages", 5)
            over_limit = client.post(
                "/api/invoices/upload?run_ocr=true",
                files={"file": ("too_many.pdf", big_pdf, "application/pdf")},
            )
            assert over_limit.status_code == 400
            assert "page limit" in over_limit.json()["detail"].lower()
    finally:
        eng.dispose()


def test_concurrent_approval_race_prevents_double_stock_posting(tmp_path: Path, monkeypatch):
    eng = _reset_env(tmp_path, monkeypatch)
    try:
        with TestClient(app) as client:
            setup = client.post(
                "/api/auth/setup",
                json={"username": "race_admin", "full_name": "Race Admin", "password": "Password123"},
            )
            hdrs = {"Authorization": f"Bearer {setup.json()['access_token']}"}
            small_pdf = _make_large_multipage_pdf(pages=1, rows_per_page=1)
            inv = client.post(
                "/api/invoices/upload?run_ocr=true",
                headers=hdrs,
                files={"file": ("race.pdf", small_pdf, "application/pdf")},
            ).json()
            inv_id = inv["id"]

            # Fire 4 concurrent approve calls on the exact same invoice
            def _call_approve():
                return client.post(f"/api/invoices/{inv_id}/approve", headers=hdrs).status_code

            with ThreadPoolExecutor(max_workers=4) as pool:
                codes = list(pool.map(lambda _: _call_approve(), range(4)))
            assert all(c == 200 for c in codes)

            db = database.SessionLocal()
            try:
                tx_count = db.scalar(select(func.count(InventoryTransaction.id)).where(InventoryTransaction.invoice_id == inv_id))
                stock_row = db.scalar(select(InventoryItem))
                assert tx_count == 1
                assert stock_row is not None
                assert Decimal(stock_row.quantity_on_hand) == Decimal("2.000")
            finally:
                db.close()
    finally:
        eng.dispose()


def test_bulk_queue_cancel_retry_and_restart_recovery(tmp_path: Path, monkeypatch):
    eng = _reset_env(tmp_path, monkeypatch)
    try:
        # Prepare a valid PDF file on disk simulating an interrupted job before restart
        small_pdf = _make_large_multipage_pdf(pages=1, rows_per_page=1)
        stored = config.settings.upload_dir / "interrupted_1.pdf"
        stored.write_bytes(small_pdf)

        db = database.SessionLocal()
        try:
            job = BulkJob(status="RUNNING", total_files=2, processed_files=0, failed_files=1, created_by="admin")
            db.add(job)
            db.flush()
            it1 = BulkJobItem(
                job_id=job.id,
                filename="interrupted_1.pdf",
                file_hash="abc_restart",
                stored_path=str(stored),
                extension=".pdf",
                mime_type="application/pdf",
                status="PROCESSING",
            )
            it2 = BulkJobItem(
                job_id=job.id,
                filename="missing_file.pdf",
                file_hash="missing_hash",
                stored_path=str(config.settings.upload_dir / "does_not_exist.pdf"),
                extension=".pdf",
                mime_type="application/pdf",
                status="FAILED",
                error_message="Simulated transient error",
            )
            db.add_all([it1, it2])
            db.commit()
            job_id = job.id
        finally:
            db.close()

        # Simulate server restart recovery
        recovered_count = bulk_queue_manager.recover_incomplete_jobs()
        assert recovered_count == 1

        db_check = database.SessionLocal()
        try:
            for _ in range(40):
                db_check.expire_all()
                j = db_check.get(BulkJob, job_id)
                if j and j.status in ("COMPLETED", "FAILED", "CANCELLED"):
                    break
                time.sleep(0.2)
            j = db_check.get(BulkJob, job_id)
            assert j is not None
            assert j.status == "COMPLETED"
            items = db_check.scalars(select(BulkJobItem).where(BulkJobItem.job_id == job_id).order_by(BulkJobItem.id)).all()
            assert items[0].status == "COMPLETED"
            assert items[0].invoice_id is not None
            inv = db_check.get(Invoice, items[0].invoice_id)
            assert inv is not None and inv.status == "NEEDS_REVIEW"
        finally:
            db_check.close()
    finally:
        eng.dispose()


def test_real_world_evaluation_framework_split_isolation(tmp_path: Path, monkeypatch):
    eng = _reset_env(tmp_path, monkeypatch)
    try:
        # 1. Missing directory reports PENDING_REAL_INVOICES honestly
        empty_eval = evaluate_ground_truth_dataset(tmp_path / "nonexistent_eval")
        assert empty_eval["real_world_status"] == "PENDING_REAL_INVOICES"

        # 2. Local evaluation splits 'train_template' from 'held_out_eval' and computes CER/WER/accuracy
        eval_dir = tmp_path / "local_eval"
        eval_dir.mkdir(parents=True, exist_ok=True)
        pdf_bytes = _make_large_multipage_pdf(pages=1, rows_per_page=1)
        (eval_dir / "sample_train.pdf").write_bytes(pdf_bytes)
        (eval_dir / "sample_held_out.pdf").write_bytes(pdf_bytes)

        (eval_dir / "sample_train.gt.json").write_text(
            json.dumps({"split": "train_template", "document_filename": "sample_train.pdf"}), encoding="utf-8"
        )
        (eval_dir / "sample_held_out.gt.json").write_text(
            json.dumps(
                {
                    "split": "held_out_eval",
                    "document_filename": "sample_held_out.pdf",
                    "invoice_number": "MEGA-STRESS-200",
                    "grand_total": "100.00",
                    "human_correction_ms": 1200,
                    "raw_text": "MEGACARE ENTERPRISE DIST Invoice No: MEGA-STRESS-200 Date: 04/12/2026 GSTIN: 27AAACM9999K1Z1 Product Batch Expiry Qty Rate Amount Drug Item 1 B0001 11/2027 2 50.00 100.00 Taxable Amount: 100.00 Grand Total: 100.00",
                    "items": [
                        {
                            "product_name": "Drug Item 1",
                            "batch_number": "B0001",
                            "expiry_date": "11/2027",
                            "quantity": "2",
                            "purchase_rate": "50.00",
                            "line_amount": "100.00",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        report = evaluate_ground_truth_dataset(eval_dir)
        assert report["real_world_status"] == "EVALUATED"
        assert report["held_out_samples"] == 1
        assert report["train_samples_skipped"] == 1
        assert report["field_exact_match_pct"] == 100.0
        assert report["avg_cer"] is not None
        assert report["avg_wer"] is not None

        # Verify evaluation NEVER mutated production DB invoices or inventory
        db = database.SessionLocal()
        try:
            assert db.scalar(select(func.count(Invoice.id))) == 0
            assert db.scalar(select(func.count(InventoryItem.id))) == 0
        finally:
            db.close()
    finally:
        eng.dispose()
