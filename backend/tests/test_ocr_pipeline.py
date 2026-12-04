from io import BytesIO
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.main import app
from app.services.auth_service import login_rate_limiter


def _reset_test_env(tmp_path: Path, monkeypatch, enable_ppstructure: bool = False):
    login_rate_limiter.reset_all()
    test_db = tmp_path / "test_ocr.db"
    monkeypatch.setattr(config.settings, "database_url", f"sqlite:///{test_db.as_posix()}")
    monkeypatch.setattr(config.settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(config.settings, "processed_dir", tmp_path / "processed")
    monkeypatch.setattr(config.settings, "enable_ppstructure", enable_ppstructure)
    config.settings.ensure_directories()

    new_engine = database._create_engine(config.settings.database_url)
    monkeypatch.setattr(database, "engine", new_engine)
    database.SessionLocal.configure(bind=new_engine)
    database.init_db()


def _load_font(size: int):
    for font_path in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ):
        if Path(font_path).exists():
            return ImageFont.truetype(font_path, size=size)
    return ImageFont.load_default()


def make_synthetic_invoice_image() -> Image.Image:
    img = Image.new("RGB", (1400, 1000), "white")
    d = ImageDraw.Draw(img)
    font_lg = _load_font(28)
    font_md = _load_font(22)
    font_sm = _load_font(19)

    d.text((60, 45), "MEDLIFE HEALTHCARE DISTRIBUTORS", fill="black", font=font_lg)
    d.text((60, 82), "GSTIN: 27AADCM4120F1Z5  |  PO Ref: PO-9981", fill="black", font=font_sm)
    d.text((920, 45), "TAX INVOICE", fill="black", font=font_lg)
    d.text((920, 82), "Invoice No: INV-2026-042", fill="black", font=font_md)
    d.text((920, 112), "Date: 04/12/2026", fill="black", font=font_md)

    # Table grid
    d.rectangle([50, 190, 1340, 460], outline="black", width=2)
    d.line([50, 245, 1340, 245], fill="black", width=2)
    d.line([50, 345, 1340, 345], fill="black", width=1)

    headers = [
        (65, "Product Name"),
        (390, "HSN"),
        (510, "Batch"),
        (660, "Expiry"),
        (800, "Qty"),
        (900, "MRP"),
        (1030, "Rate"),
        (1175, "Amount"),
    ]
    for x, label in headers:
        d.text((x, 208), label, fill="black", font=font_sm)

    row1 = [
        (65, "Amoxicillin 500mg Cap"),
        (390, "3004"),
        (510, "AMX884"),
        (660, "10/2027"),
        (800, "20"),
        (900, "180.00"),
        (1030, "135.00"),
        (1175, "2700.00"),
    ]
    for x, val in row1:
        d.text((x, 275), val, fill="black", font=font_sm)

    row2 = [
        (65, "Azithromycin 250mg Tab"),
        (390, "3004"),
        (510, "AZT219"),
        (660, "08/2027"),
        (800, "10"),
        (900, "140.00"),
        (1030, "105.00"),
        (1175, "1050.00"),
    ]
    for x, val in row2:
        d.text((x, 375), val, fill="black", font=font_sm)

    d.text((880, 520), "Taxable Amount: 3750.00", fill="black", font=font_md)
    d.text((880, 555), "CGST 6%: 225.00  SGST 6%: 225.00", fill="black", font=font_md)
    d.text((880, 595), "Grand Total: Rs 4200.00", fill="black", font=font_lg)
    return img


def make_multipage_native_pdf() -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, 790, "SUNRISE PHARMA WHOLESALERS")
    c.setFont("Helvetica", 10)
    c.drawString(50, 770, "Invoice No: SUN-2026-109   Date: 01-12-2026   GSTIN: 29AABCS1234D1Z2")
    c.drawString(50, 730, "Product   Batch   Expiry   Qty   Rate   Amount")
    c.drawString(50, 710, "Paracetamol 650mg   PCM101   09/2027   50   22.00   1100.00")
    c.showPage()
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, 790, "SUNRISE PHARMA WHOLESALERS - Page 2")
    c.setFont("Helvetica", 10)
    c.drawString(50, 750, "Metformin 500mg   MET442   12/2027   30   45.00   1350.00")
    c.drawString(50, 710, "Grand Total: 2744.00")
    c.save()
    return buf.getvalue()


def make_scanned_pdf_from_image(img: Image.Image) -> bytes:
    buf = BytesIO()
    img_buf = BytesIO()
    img.save(img_buf, format="PNG")
    img_buf.seek(0)

    c = canvas.Canvas(buf, pagesize=(img.width, img.height))
    c.drawImage(ImageReader(img_buf), 0, 0, width=img.width, height=img.height)
    c.save()
    return buf.getvalue()


def test_real_ocr_on_raster_and_rotated_invoice(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch, enable_ppstructure=False)
    img = make_synthetic_invoice_image()
    rotated = img.rotate(90, expand=True)
    rot_buf = BytesIO()
    rotated.save(rot_buf, format="PNG")

    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        res = client.post(
            "/api/invoices/upload?run_ocr=true",
            files={"file": ("rotated_scan.png", rot_buf.getvalue(), "image/png")},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert "paddleocr" in (data["processing_method"] or "")
        assert data["processing_duration_ms"] > 0

        ocr_payload = json.loads(data["raw_ocr_json"])
        page = ocr_payload["pages"][0]
        raw_text_upper = page["raw_text"].upper()
        assert "MEDLIFE" in raw_text_upper
        assert "INV-2026-042" in raw_text_upper
        assert "AMX884" in raw_text_upper
        assert "AZT219" in raw_text_upper
        assert page["mean_confidence"] is not None and page["mean_confidence"] > 0.75
        assert len(page["blocks"]) >= 10
        assert len(page["tables"]) >= 1

        # Save actual OCR output snapshot for inspection
        artifacts_dir = BACKEND_DIR / "tests" / "artifacts"
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        (artifacts_dir / "last_raster_ocr_output.json").write_text(
            json.dumps(ocr_payload, indent=2), encoding="utf-8"
        )


def test_real_ocr_on_scanned_and_multipage_native_pdf(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch, enable_ppstructure=False)

    native_pdf = make_multipage_native_pdf()
    scanned_pdf = make_scanned_pdf_from_image(make_synthetic_invoice_image())

    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        r_native = client.post(
            "/api/invoices/upload?run_ocr=true",
            files={"file": ("multipage_native.pdf", native_pdf, "application/pdf")},
        )
        assert r_native.status_code == 200, r_native.text
        d_native = r_native.json()
        assert d_native["page_count"] == 2
        assert "pdfplumber_native" in d_native["processing_method"]
        ocr_native = json.loads(d_native["raw_ocr_json"])
        assert len(ocr_native["pages"]) == 2
        assert "SUN-2026-109" in ocr_native["pages"][0]["raw_text"]
        assert "MET442" in ocr_native["pages"][1]["raw_text"]

        r_scan = client.post(
            "/api/invoices/upload?run_ocr=true",
            files={"file": ("scanned_invoice.pdf", scanned_pdf, "application/pdf")},
        )
        assert r_scan.status_code == 200, r_scan.text
        d_scan = r_scan.json()
        assert d_scan["page_count"] == 1
        assert "paddleocr" in d_scan["processing_method"]
        ocr_scan = json.loads(d_scan["raw_ocr_json"])
        assert "MEDLIFE" in ocr_scan["pages"][0]["raw_text"].upper()
        assert "27AADCM4120F1Z5" in ocr_scan["pages"][0]["raw_text"].upper()


def test_real_ocr_on_skewed_low_contrast_jpeg(tmp_path: Path, monkeypatch):
    import numpy as np
    from PIL import ImageEnhance

    _reset_test_env(tmp_path, monkeypatch, enable_ppstructure=False)
    img = make_synthetic_invoice_image()
    # Add 3.2 deg skew and reduce contrast slightly to exercise OpenCV deskewing
    skewed = img.rotate(3.2, resample=Image.BICUBIC, expand=True, fillcolor="white")
    low_contrast = ImageEnhance.Contrast(skewed).enhance(0.55)
    jpg_buf = BytesIO()
    low_contrast.save(jpg_buf, format="JPEG", quality=80)

    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        res = client.post(
            "/api/invoices/upload?run_ocr=true",
            files={"file": ("skewed_low_contrast.jpg", jpg_buf.getvalue(), "image/jpeg")},
        )
        assert res.status_code == 200, res.text
        ocr_payload = json.loads(res.json()["raw_ocr_json"])
        page = ocr_payload["pages"][0]
        assert "INV-2026-042" in page["raw_text"].upper()
        assert "AMX884" in page["raw_text"].upper()
        assert abs(page["skew_angle_deg"]) > 0.5
        assert page["mean_confidence"] is not None and page["mean_confidence"] > 0.70
