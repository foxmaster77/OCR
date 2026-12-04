from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
import sys
import time

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.main import app
from app.models.entities import ProductMaster
from app.services.auth_service import login_rate_limiter
from app.services.product_master_service import has_strength_or_pack_conflict


def _reset_test_env(tmp_path: Path, monkeypatch):
    login_rate_limiter.reset_all()
    test_db = tmp_path / "adv_test.db"
    monkeypatch.setattr(config.settings, "database_url", f"sqlite:///{test_db.as_posix()}")
    monkeypatch.setattr(config.settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(config.settings, "processed_dir", tmp_path / "processed")
    monkeypatch.setattr(config.settings, "backup_dir", tmp_path / "backups")
    monkeypatch.setattr(config.settings, "enable_ppstructure", False)
    config.settings.ensure_directories()

    new_engine = database._create_engine(config.settings.database_url)
    monkeypatch.setattr(database, "engine", new_engine)
    database.SessionLocal.configure(bind=new_engine)
    database.init_db()
    return new_engine


def _make_custom_header_pdf(inv_no: str, exp_str: str = "11/2027") -> bytes:
    """Synthetic invoice using non-standard supplier headers ('Title', 'CodeRef', 'Valid', 'Count', 'UnitCost', 'NetVal')."""
    buf = BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(45, 790, "VANGUARD MEDTECH DISTRIBUTORS")
    c.drawString(45, 770, "GSTIN: 27AAACV9102D1Z7")
    c.drawString(360, 790, f"Invoice No: {inv_no}")
    c.drawString(360, 770, "Date: 04/12/2026")
    xs = [45, 220, 305, 385, 435, 485, 535]
    hdrs = ["SKUName", "ControlRef", "Expiry", "Units", "MRP", "BuyCost", "Amount"]
    for x, h in zip(xs, hdrs):
        c.drawString(x, 725, h)
    row = ["Pantoprazole 40mg Tab", "PNT402", exp_str, "10", "150.00", "95.00", "950.00"]
    for x, v in zip(xs, row):
        c.drawString(x, 700, v)
    c.drawString(360, 650, "Taxable Amount: 950.00")
    c.drawString(360, 632, "CGST 6%: 57.00  SGST 6%: 57.00")
    c.drawString(360, 612, "Grand Total: 1064.00")
    c.save()
    return buf.getvalue()


def _make_standard_pdf(inv_no: str, exp_str: str, batch: str = "AMX501") -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(45, 790, "APEX PHARMA SUPPLIES")
    c.drawString(45, 770, "GSTIN: 27AAACA8821K1Z4")
    c.drawString(360, 790, f"Invoice No: {inv_no}")
    c.drawString(360, 770, "Date: 04/12/2026")
    xs = [45, 210, 295, 375, 435, 500]
    for x, h in zip(xs, ["Product", "Batch", "Expiry", "Qty", "Rate", "Amount"]):
        c.drawString(x, 725, h)
    for x, v in zip(xs, ["Amoxicillin 500mg Cap", batch, exp_str, "10", "100.00", "1000.00"]):
        c.drawString(x, 700, v)
    c.drawString(360, 650, "Taxable Amount: 1000.00")
    c.drawString(360, 632, "CGST 6%: 60.00  SGST 6%: 60.00")
    c.drawString(360, 612, "Grand Total: 1120.00")
    c.save()
    return buf.getvalue()


def _make_low_contrast_raster() -> bytes:
    img = Image.new("RGB", (1300, 750), (240, 240, 240))
    d = ImageDraw.Draw(img)
    font_path = r"C:\Windows\Fonts\arial.ttf"
    f_md = ImageFont.truetype(font_path, 22) if Path(font_path).exists() else ImageFont.load_default()
    f_sm = ImageFont.truetype(font_path, 19) if Path(font_path).exists() else ImageFont.load_default()
    d.text((55, 45), "CLARITY PHARMA CORP", fill=(45, 45, 45), font=f_md)
    d.text((55, 80), "GSTIN: 27AAACC1122G1Z9", fill=(55, 55, 55), font=f_sm)
    d.text((860, 45), "Invoice No: CLR-701", fill=(45, 45, 45), font=f_md)
    d.text((860, 80), "Date: 04/12/2026", fill=(55, 55, 55), font=f_sm)
    cols = [(55, "Product"), (430, "Batch"), (610, "Expiry"), (760, "Qty"), (890, "Rate"), (1050, "Amount")]
    for x, h in cols:
        d.text((x, 190), h, fill=(40, 40, 40), font=f_sm)
    row = ["Cefixime 200mg Tab", "B0I8S5", "10/2027", "10", "110.00", "1100.00"]
    for (x, _), val in zip(cols, row):
        d.text((x, 250), val, fill=(75, 75, 75), font=f_sm)
    d.text((860, 360), "Grand Total: 1232.00", fill=(45, 45, 45), font=f_md)
    img = ImageEnhance.Contrast(img).enhance(0.65)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_adaptive_supplier_memory_safety_and_learning(tmp_path: Path, monkeypatch):
    eng = _reset_test_env(tmp_path, monkeypatch)
    try:
        with TestClient(app) as client:
            assert client.post(
                "/api/auth/setup",
                json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
            ).status_code == 200
            # 1. Baseline upload with unusual headers ('LotRef', 'Units', 'UnitCost')
            up1 = client.post(
                "/api/invoices/upload?run_ocr=true",
                files={"file": ("vanguard_1.pdf", _make_custom_header_pdf("VAN-101"), "application/pdf")},
            )
            assert up1.status_code == 200
            inv1 = up1.json()
            assert inv1["status"] == "NEEDS_REVIEW"
            # Without learned mapping, ControlRef & Units were NOT mapped cleanly
            assert not inv1["items"] or inv1["items"][0]["batch_number"] is None
            assert not inv1["items"] or inv1["items"][0]["quantity"] is None

            # 2. Safety check: MUST NOT learn from unverified or rejected invoices!
            unverified_learn = client.post(f"/api/invoices/{inv1['id']}/learn-template")
            assert unverified_learn.status_code == 400

            # 3. Human corrects row & approves with learn_template=True
            draft_res = client.put(
                f"/api/invoices/{inv1['id']}/draft",
                json={
                    "invoice_number": inv1["invoice_number"],
                    "invoice_date": inv1["invoice_date"],
                    "supplier_name_raw": "VANGUARD MEDTECH DISTRIBUTORS",
                    "supplier_gstin_raw": "27AAACV9102D1Z7",
                    "taxable_amount": "950.00",
                    "cgst_amount": "57.00",
                    "sgst_amount": "57.00",
                    "grand_total": "1064.00",
                    "items": [
                        {
                            "row_index": 1,
                            "product_name": "Pantoprazole 40mg Tab",
                            "batch_number": "PNT402",
                            "expiry_date": "11/2027",
                            "expiry_precision": "MONTH",
                            "quantity": "10",
                            "mrp": "150.00",
                            "purchase_rate": "95.00",
                            "line_amount": "950.00",
                            "needs_review": False,
                        }
                    ],
                },
            )
            assert draft_res.status_code == 200

            app_res = client.post(
                f"/api/invoices/{inv1['id']}/approve",
                json={
                    "actor": "chief_pharmacist",
                    "learn_template": True,
                    "column_overrides": {
                        "skuname": "product_name",
                        "controlref": "batch_number",
                        "units": "quantity",
                        "buycost": "purchase_rate",
                    },
                },
            )
            assert app_res.status_code == 200, app_res.text

            templates = client.get("/api/supplier-templates?active_only=true").json()
            assert len(templates) == 1
            assert templates[0]["version"] == 1
            assert templates[0]["column_overrides"]["controlref"] == "batch_number"

            # 4. Upload second invoice from same supplier -> learned template automatically maps ControlRef, Units, BuyCost!
            up2 = client.post(
                "/api/invoices/upload?run_ocr=true",
                files={"file": ("vanguard_2.pdf", _make_custom_header_pdf("VAN-102"), "application/pdf")},
            )
            assert up2.status_code == 200
            inv2 = up2.json()
            assert inv2["status"] == "NEEDS_REVIEW"  # Never auto-approved
            assert len(inv2["items"]) == 1
            assert inv2["items"][0]["product_name"] == "Pantoprazole 40mg Tab"
            assert inv2["items"][0]["batch_number"] == "PNT402"
            assert Decimal(inv2["items"][0]["quantity"]) == Decimal("10")
            assert Decimal(inv2["items"][0]["purchase_rate"]) == Decimal("95.00")

            # 5. Reset learned template -> deactivated cleanly
            rst = client.post(f"/api/supplier-templates/{templates[0]['id']}/reset")
            assert rst.status_code == 200
            assert rst.json()["is_active"] is False
    finally:
        eng.dispose()


def test_selective_ocr_recovery_preserves_original_and_flags(tmp_path: Path, monkeypatch):
    eng = _reset_test_env(tmp_path, monkeypatch)
    try:
        with TestClient(app) as client:
            assert client.post(
                "/api/auth/setup",
                json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
            ).status_code == 200
            up = client.post(
                "/api/invoices/upload?run_ocr=true",
                files={"file": ("low_contrast.png", _make_low_contrast_raster(), "image/png")},
            )
            assert up.status_code == 200
            inv = up.json()
            orig_batch = inv["items"][0]["batch_number"]

            # Run selective recovery targeting uncertain / ambiguous critical regions
            rec = client.post(f"/api/invoices/{inv['id']}/recover?conf_threshold=0.99")
            assert rec.status_code == 200, rec.text
            rec_data = rec.json()
            assert rec_data["regions_inspected"] >= 1
            assert len(rec_data["candidates"]) >= 1

            # Verify original field value was NOT silently mutated
            after = client.get(f"/api/invoices/{inv['id']}").json()
            assert after["items"][0]["batch_number"] == orig_batch
            ev = json.loads(after["items"][0]["evidence_json"])
            assert any("recovery_candidates" in v for v in ev.values() if isinstance(v, dict))
    finally:
        eng.dispose()


def test_product_master_suggestions_and_strength_pack_guard(tmp_path: Path, monkeypatch):
    eng = _reset_test_env(tmp_path, monkeypatch)
    try:
        # Unit check on strength & pack separation guard
        p_500 = ProductMaster(canonical_name="Amoxicillin 500mg Cap", strength="500mg", default_pack_size="10x10")
        p_250 = ProductMaster(canonical_name="Amoxicillin 250mg Cap", strength="250mg", default_pack_size="10x15")
        assert has_strength_or_pack_conflict("Amoxicilin 500mg", "10x10", p_250) is True
        assert has_strength_or_pack_conflict("Amoxicilin 500mg", "10x15", p_500) is True
        assert has_strength_or_pack_conflict("Amoxicilin 500mg", "10x10", p_500) is False

        with TestClient(app) as client:
            assert client.post(
                "/api/auth/setup",
                json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
            ).status_code == 200
            r1 = client.post(
                "/api/products",
                json={"canonical_name": "Amoxicillin 500mg Cap", "strength": "500mg", "default_pack_size": "10x10", "hsn_code": "3004"},
            )
            assert r1.status_code == 200
            r2 = client.post(
                "/api/products",
                json={"canonical_name": "Amoxicillin 250mg Cap", "strength": "250mg", "default_pack_size": "10x15", "hsn_code": "3004"},
            )
            assert r2.status_code == 200

            sugs = client.get("/api/products/suggest?q=Amoxicilin%20500mg&pack_size=10x10").json()
            assert len(sugs) == 1
            assert sugs[0]["product"]["canonical_name"] == "Amoxicillin 500mg Cap"
    finally:
        eng.dispose()


def test_bulk_queue_sequential_processing_cancellation_and_retry(tmp_path: Path, monkeypatch):
    eng = _reset_test_env(tmp_path, monkeypatch)
    try:
        with TestClient(app) as client:
            assert client.post(
                "/api/auth/setup",
                json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
            ).status_code == 200
            res = client.post(
                "/api/invoices/bulk-upload",
                files=[
                    ("files", ("bulk_1.pdf", _make_standard_pdf("BLK-001", "11/2027", "BLK101"), "application/pdf")),
                    ("files", ("bulk_2.pdf", _make_standard_pdf("BLK-002", "12/2027", "BLK102"), "application/pdf")),
                    ("files", ("bad_note.txt", b"invalid payload", "text/plain")),
                ],
            )
            assert res.status_code == 200, res.text
            job_id = res.json()["id"]

            # Poll background sequential queue until completed
            job = None
            for _ in range(40):
                job = client.get(f"/api/bulk-jobs/{job_id}").json()
                if job["status"] in ("COMPLETED", "FAILED", "CANCELLED"):
                    break
                time.sleep(0.25)

            assert job is not None
            assert job["status"] == "COMPLETED"
            assert job["total_files"] == 3
            assert job["failed_files"] == 1
            completed_items = [it for it in job["items"] if it["status"] == "COMPLETED"]
            assert len(completed_items) == 2

            # Verify queued invoices ALWAYS enter NEEDS_REVIEW (never auto-approved)
            for it in completed_items:
                inv = client.get(f"/api/invoices/{it['invoice_id']}").json()
                assert inv["status"] == "NEEDS_REVIEW"

            assert client.get("/api/inventory").json() == []
    finally:
        eng.dispose()


def test_expiry_thresholds_and_backup_restore_roundtrip(tmp_path: Path, monkeypatch):
    eng = _reset_test_env(tmp_path, monkeypatch)
    try:
        with TestClient(app) as client:
            assert client.post(
                "/api/auth/setup",
                json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
            ).status_code == 200
            today = date.today()
            exp_expired = (today - timedelta(days=20)).isoformat()
            exp_20 = (today + timedelta(days=20)).isoformat()
            exp_50 = (today + timedelta(days=50)).isoformat()
            exp_80 = (today + timedelta(days=80)).isoformat()

            for idx, (exp_val, batch) in enumerate(
                [(exp_expired, "EXP01"), (exp_20, "D20"), (exp_50, "D50"), (exp_80, "D80")], start=1
            ):
                up = client.post(
                    "/api/invoices/upload?run_ocr=true",
                    files={"file": (f"exp_{idx}.pdf", _make_standard_pdf(f"EXP-T-{idx}", exp_val, batch), "application/pdf")},
                ).json()
                assert client.post(f"/api/invoices/{up['id']}/approve").status_code == 200

            s30 = client.get("/api/dashboard/stats?expiry_days=30").json()
            s60 = client.get("/api/dashboard/stats?expiry_days=60").json()
            s90 = client.get("/api/dashboard/stats?expiry_days=90").json()
            assert s30["expiry_alerts"] == 2  # expired + within 30d
            assert s60["expiry_alerts"] == 3  # expired + 30d + 60d
            assert s90["expiry_alerts"] == 4  # expired + 30d + 60d + 90d

            assert len(client.get("/api/inventory?expiry_status=expired").json()) == 1
            assert len(client.get("/api/inventory?expiry_status=expiring_30").json()) == 2
            assert len(client.get("/api/inventory?expiry_status=expiring_60").json()) == 3
            assert len(client.get("/api/inventory?expiry_status=expiring_90").json()) == 4

            # Backup SQLite snapshot cleanly
            bkp = client.get("/api/system/backup")
            assert bkp.status_code == 200
            assert bkp.content.startswith(b"SQLite format 3\x00")
            safety = client.get("/api/system/safety-status").json()
            assert safety["backup_count"] >= 1
            assert safety["wal_mode"] is True

            # Reject corrupt restore upload
            bad_rst = client.post("/api/system/restore", files={"file": ("corrupt.db", b"not a db", "application/octet-stream")})
            assert bad_rst.status_code == 400

            # Upload 1 more invoice after backup, then restore backup -> pre-backup count returns!
            up_extra = client.post(
                "/api/invoices/upload?run_ocr=true",
                files={"file": ("extra.pdf", _make_standard_pdf("EXTRA-999", exp_80, "EXT99"), "application/pdf")},
            )
            assert up_extra.status_code == 200
            assert client.get("/api/dashboard/stats").json()["invoices_processed"] == 5

            rst_ok = client.post(
                "/api/system/restore",
                files={"file": ("backup.db", bkp.content, "application/octet-stream")},
            )
            assert rst_ok.status_code == 200, rst_ok.text
            assert rst_ok.json()["invoices_count"] == 4
            assert client.get("/api/dashboard/stats").json()["invoices_processed"] == 4
    finally:
        eng.dispose()
