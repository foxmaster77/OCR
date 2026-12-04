from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.main import app
from app.services.auth_service import login_rate_limiter


def _reset_test_env(tmp_path: Path, monkeypatch):
    login_rate_limiter.reset_all()
    test_db = tmp_path / "test_store.db"
    monkeypatch.setattr(config.settings, "database_url", f"sqlite:///{test_db.as_posix()}")
    monkeypatch.setattr(config.settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(config.settings, "processed_dir", tmp_path / "processed")
    monkeypatch.setattr(config.settings, "enable_ppstructure", False)
    config.settings.ensure_directories()

    new_engine = database._create_engine(config.settings.database_url)
    monkeypatch.setattr(database, "engine", new_engine)
    database.SessionLocal.configure(bind=new_engine)
    database.init_db()


def _make_invoice_pdf(inv_no: str, exp_str: str) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(45, 790, "APEX PHARMA SUPPLIES")
    c.drawString(45, 770, "GSTIN: 27AAACA8821K1Z4")
    c.drawString(360, 790, f"Invoice No: {inv_no}")
    c.drawString(360, 770, "Date: 04/12/2026")
    xs = [45, 210, 295, 375, 435, 500]
    for x, h in zip(xs, ["Product", "Batch", "Expiry", "Qty", "Rate", "Amount"]):
        c.drawString(x, 725, h)
    for x, v in zip(xs, ["Amoxicillin 500mg", "AMX901", exp_str, "10", "100.00", "1000.00"]):
        c.drawString(x, 700, v)
    c.drawString(360, 650, "Taxable Amount: 1000.00")
    c.drawString(360, 632, "CGST 6%: 60.00  SGST 6%: 60.00")
    c.drawString(360, 612, "Grand Total: 1120.00")
    c.save()
    return buf.getvalue()


def test_file_hash_ocr_cache_and_rejection_workflow(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch)
    pdf_bytes = _make_invoice_pdf("CACHE-001", "11/2028")

    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        r1 = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("inv1.pdf", pdf_bytes, "application/pdf")})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["invoice_number"] == "CACHE-001"
        assert "hash_cache" not in (d1["processing_method"] or "")

        # Re-upload identical file bytes -> hits hash cache and flags DUPLICATE_FILE_HASH
        r2 = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("inv2.pdf", pdf_bytes, "application/pdf")})
        assert r2.status_code == 200
        d2 = r2.json()
        assert "hash_cache" in (d2["processing_method"] or "")
        warnings = json.loads(d2["validation_warnings_json"])
        assert any(w["code"] == "DUPLICATE_FILE_HASH" for w in warnings)

        # Reject duplicate invoice -> inventory remains untouched
        rej = client.post(f"/api/invoices/{d2['id']}/reject", json={"reason": "Duplicate upload"})
        assert rej.status_code == 200
        assert rej.json()["status"] == "REJECTED"
        assert client.get("/api/inventory").json() == []

        # Approve first invoice -> updates inventory & suppliers
        app1 = client.post(f"/api/invoices/{d1['id']}/approve")
        assert app1.status_code == 200
        assert app1.json()["status"] == "APPROVED"
        assert app1.json()["transactions_count"] == 1

        suppliers = client.get("/api/suppliers").json()
        assert len(suppliers) == 1
        assert Decimal(suppliers[0]["total_spend"]) == Decimal("1120.00")

        # Filtered export checks
        csv_app = client.get("/api/reports/export/csv?status=APPROVED")
        assert csv_app.status_code == 200
        assert "APPROVED" in csv_app.text
        assert "REJECTED" not in csv_app.text


def test_inventory_expiry_filters_and_benchmark_endpoint(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch)
    expired_exp = (date.today().replace(day=1) - timedelta(days=35)).strftime("%m/%Y")
    pdf_bytes = _make_invoice_pdf("EXP-001", expired_exp)

    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        up = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("exp.pdf", pdf_bytes, "application/pdf")}).json()
        app_res = client.post(f"/api/invoices/{up['id']}/approve")
        assert app_res.status_code == 200

        exp_only = client.get("/api/inventory?expiry_status=expired").json()
        assert len(exp_only) == 1

        soon_only = client.get("/api/inventory?expiry_status=expiring_soon").json()
        assert len(soon_only) == 1

        bench = client.get("/api/benchmark")
        assert bench.status_code == 200
        assert "field_accuracy" in bench.json()
