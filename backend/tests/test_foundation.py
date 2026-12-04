from decimal import Decimal
from io import BytesIO
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from PIL import Image
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.main import app
from app.models.entities import BulkJob
from app.services.auth_service import login_rate_limiter


def _reset_test_env(tmp_path: Path, monkeypatch):
    login_rate_limiter.reset_all()
    test_db = tmp_path / "test_pharma_ocr.db"
    monkeypatch.setattr(config.settings, "database_url", f"sqlite:///{test_db.as_posix()}")
    monkeypatch.setattr(config.settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(config.settings, "processed_dir", tmp_path / "processed")
    config.settings.ensure_directories()

    new_engine = database._create_engine(config.settings.database_url)
    monkeypatch.setattr(database, "engine", new_engine)
    database.SessionLocal.configure(bind=new_engine)
    database.init_db()


def _make_sample_pdf() -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 760, "APEX PHARMA DISTRIBUTORS")
    c.drawString(72, 740, "Invoice No: INV-2026-001   Date: 04-12-2026")
    c.drawString(72, 720, "GSTIN: 27AABCU9603R1ZM")
    c.drawString(72, 680, "Amoxicillin 500mg  Batch: AMX204  Exp: 11/2027  Qty: 10  Rate: 120.00  Amount: 1200.00")
    c.save()
    return buf.getvalue()


def test_health_and_dashboard(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch)
    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        res = client.get("/api/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok"
        assert body["database_connected"] is True

        stats = client.get("/api/dashboard/stats")
        assert stats.status_code == 200
        s = stats.json()
        assert s["invoices_processed"] == 0
        assert s["inventory_records"] == 0


def test_pdf_ingestion_draft_and_idempotent_approval(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch)
    pdf_bytes = _make_sample_pdf()

    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        upload = client.post(
            "/api/invoices/upload?run_ocr=true",
            files={"file": ("sample_invoice.pdf", pdf_bytes, "application/pdf")},
        )
        assert upload.status_code == 200, upload.text
        inv = upload.json()
        inv_id = inv["id"]
        assert inv["status"] == "NEEDS_REVIEW"
        assert inv["page_count"] == 1
        assert "pdfplumber_native" in (inv["processing_method"] or "")

        # Page preview exists
        page_res = client.get(f"/api/invoices/{inv_id}/pages/1")
        assert page_res.status_code == 200
        assert page_res.headers["content-type"] == "image/png"

        # Save verified draft manually
        draft_payload = {
            "invoice_number": "INV-2026-001",
            "invoice_date": "2026-12-04",
            "supplier_name_raw": "Apex Pharma Distributors",
            "supplier_gstin_raw": "27AABCU9603R1ZM",
            "taxable_amount": "1200.00",
            "cgst_amount": "72.00",
            "sgst_amount": "72.00",
            "grand_total": "1344.00",
            "items": [
                {
                    "row_index": 1,
                    "product_name": "Amoxicillin 500mg",
                    "batch_number": "AMX204",
                    "expiry_date": "11/2027",
                    "expiry_precision": "MONTH",
                    "pack_size": "10x10",
                    "quantity": "10",
                    "free_quantity": "0",
                    "mrp": "160.00",
                    "purchase_rate": "120.00",
                    "tax_percent": "12.00",
                    "line_amount": "1200.00",
                    "needs_review": False,
                }
            ],
        }
        draft = client.put(f"/api/invoices/{inv_id}/draft", json=draft_payload)
        assert draft.status_code == 200, draft.text

        # Approve twice (idempotency check)
        app1 = client.post(f"/api/invoices/{inv_id}/approve")
        assert app1.status_code == 200, app1.text
        assert app1.json()["status"] == "APPROVED"

        app2 = client.post(f"/api/invoices/{inv_id}/approve")
        assert app2.status_code == 200

        stock = client.get("/api/inventory").json()
        assert len(stock) == 1
        assert Decimal(stock[0]["quantity_on_hand"]) == Decimal("10.000")

        # Export Excel & CSV
        xlsx = client.get("/api/reports/export/excel")
        assert xlsx.status_code == 200
        assert len(xlsx.content) > 100

        csv_res = client.get("/api/reports/export/csv")
        assert csv_res.status_code == 200
        assert "INV-2026-001" in csv_res.text


def test_corrupted_and_unsupported_uploads_rejected(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch)
    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        bad_ext = client.post(
            "/api/invoices/upload?run_ocr=false",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert bad_ext.status_code == 400

        bad_pdf = client.post(
            "/api/invoices/upload?run_ocr=false",
            files={"file": ("corrupt.pdf", b"not a pdf", "application/pdf")},
        )
        assert bad_pdf.status_code == 400

        # Valid PNG upload (without OCR in foundation test)
        img_buf = BytesIO()
        Image.new("RGB", (200, 100), color="white").save(img_buf, format="PNG")
        ok_png = client.post(
            "/api/invoices/upload?run_ocr=false",
            files={"file": ("scan.png", img_buf.getvalue(), "image/png")},
        )
        assert ok_png.status_code == 200
        assert ok_png.json()["page_count"] == 1


def test_existing_bulk_jobs_default_to_adaptive_after_upgrade(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch)
    with database.engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE bulk_jobs DROP COLUMN ocr_mode")
        conn.exec_driver_sql(
            "INSERT INTO bulk_jobs (id, status, total_files, processed_files, failed_files, "
            "cancel_requested, created_by, created_at) "
            "VALUES (1, 'QUEUED', 1, 0, 0, 0, 'operator', CURRENT_TIMESTAMP)"
        )
    database.init_db()
    database.init_db()

    with database.SessionLocal() as db:
        assert db.get(BulkJob, 1).ocr_mode == "adaptive"
        db.add(BulkJob(id=2, ocr_mode="precision"))
        db.commit()

    with database.SessionLocal() as db:
        assert db.get(BulkJob, 2).ocr_mode == "precision"


def test_document_pixel_limits(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch)
    monkeypatch.setattr(config.settings, "max_image_pixels", 10_000)
    with TestClient(app) as client:
        assert client.post("/api/auth/setup", json={
            "username": "limit_admin", "full_name": "Admin", "password": "Password123",
        }).status_code == 200
        image = BytesIO()
        Image.new("RGB", (101, 100), "white").save(image, format="PNG")
        for filename, payload, mime in (
            ("invoice.pdf", _make_sample_pdf(), "application/pdf"),
            ("invoice.png", image.getvalue(), "image/png"),
        ):
            response = client.post(
                "/api/invoices/upload?run_ocr=false",
                files={"file": (filename, payload, mime)},
            )
            assert response.status_code == 400
            assert "pixel limit" in response.json()["detail"]
