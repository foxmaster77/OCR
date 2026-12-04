from decimal import Decimal
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import httpx
from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent


def _load_font(size: int):
    for p in (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\calibri.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def make_native_pdf(inv_no: str = "E2E-NAT-01", missing_batch: bool = False) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(45, 790, "APEX PHARMA SUPPLIES")
    c.setFont("Helvetica", 10)
    c.drawString(45, 772, "GSTIN: 27AAACA8821K1Z4")
    c.drawString(360, 790, f"Invoice No: {inv_no}")
    c.drawString(360, 772, "Date: 04/12/2026")
    xs = [45, 210, 295, 375, 435, 500]
    for x, h in zip(xs, ["Product", "Batch", "Expiry", "Qty", "Rate", "Amount"]):
        c.drawString(x, 725, h)
    if missing_batch:
        for x, v in zip([45, 295, 375, 435, 500], ["Paracetamol 650mg", "11/2027", "10", "30.00", "300.00"]):
            c.drawString(x, 700, v)
    else:
        for x, v in zip(xs, ["Amoxicillin 500mg", "AMX701", "11/2027", "10", "120.00", "1200.00"]):
            c.drawString(x, 700, v)
    c.drawString(360, 645, "Taxable Amount: 1200.00" if not missing_batch else "Taxable Amount: 300.00")
    c.drawString(360, 625, "Grand Total: 1344.00" if not missing_batch else "Grand Total: 336.00")
    c.save()
    return buf.getvalue()


def make_raster_invoice(rotated_deg: int = 0) -> bytes:
    img = Image.new("RGB", (1400, 900), "white")
    d = ImageDraw.Draw(img)
    f_lg = _load_font(28)
    f_md = _load_font(22)
    f_sm = _load_font(19)
    d.text((60, 45), "MEDLIFE DISTRIBUTORS", fill="black", font=f_lg)
    d.text((60, 82), "GSTIN: 27AADCM4120F1Z5", fill="black", font=f_sm)
    d.text((920, 45), "Invoice No: E2E-IMG-02", fill="black", font=f_md)
    d.text((920, 80), "Date: 04/12/2026", fill="black", font=f_md)
    cols = [(60, "Product"), (430, "HSN"), (540, "Batch"), (700, "Expiry"), (840, "Qty"), (960, "Rate"), (1140, "Amount")]
    for x, lbl in cols:
        d.text((x, 195), lbl, fill="black", font=f_sm)
    row = ["Azithromycin 500mg", "3004", "AZM309", "10/2027", "15", "80.00", "1200.00"]
    for x, val in zip([c[0] for c in cols], row):
        d.text((x, 260), val, fill="black", font=f_sm)
    d.text((920, 390), "Grand Total: Rs 1344.00", fill="black", font=f_lg)
    if rotated_deg:
        img = img.rotate(rotated_deg, expand=True)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_scanned_pdf() -> bytes:
    png_bytes = make_raster_invoice(rotated_deg=0)
    with Image.open(BytesIO(png_bytes)) as im:
        w, h = im.size
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.drawImage(ImageReader(BytesIO(png_bytes)), 0, 0, width=w, height=h)
    c.save()
    return buf.getvalue()


def _start_server(db_path: Path, upload_dir: Path, proc_dir: Path, port: int):
    env = os.environ.copy()
    env["PHARMA_OCR_DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    env["PHARMA_OCR_UPLOAD_DIR"] = str(upload_dir)
    env["PHARMA_OCR_PROCESSED_DIR"] = str(proc_dir)
    env["PHARMA_OCR_ENABLE_PPSTRUCTURE"] = "false"
    env["PHARMA_OCR_WARMUP_ON_STARTUP"] = "false"
    env["HF_HUB_DISABLE_XET"] = "1"
    env["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    env["FLAGS_use_mkldnn"] = "0"
    env["PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT"] = "0"

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    client = httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=120.0)
    for _ in range(30):
        try:
            r = client.get("/api/health")
            if r.status_code == 200:
                return proc, client
        except Exception:
            pass
        time.sleep(0.5)
    proc.terminate()
    raise RuntimeError("Server failed to become healthy on port " + str(port))


def test_live_e2e_workflow_and_restart_persistence(tmp_path: Path):
    db_path = tmp_path / "e2e.db"
    up_dir = tmp_path / "uploads"
    pr_dir = tmp_path / "processed"
    port = 8019

    proc, client = _start_server(db_path, up_dir, pr_dir, port)
    try:
        # 0. Setup administrator session on fresh server
        setup = client.post(
            "/api/auth/setup",
            json={"username": "e2e_admin", "full_name": "E2E Admin", "password": "Password123"},
        )
        assert setup.status_code == 200, setup.text

        # 1. Native PDF upload
        r_nat = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("native.pdf", make_native_pdf(), "application/pdf")})
        assert r_nat.status_code == 200, r_nat.text
        nat_inv = r_nat.json()
        assert nat_inv["invoice_number"] == "E2E-NAT-01"
        assert nat_inv["status"] == "NEEDS_REVIEW"

        # 2. Scanned PDF upload
        r_scan = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("scanned.pdf", make_scanned_pdf(), "application/pdf")})
        assert r_scan.status_code == 200, r_scan.text
        scan_inv = r_scan.json()
        assert "paddleocr" in (scan_inv["processing_method"] or "")
        assert scan_inv["items"][0]["batch_number"] == "AZM309"

        # 3. Rotated PNG upload
        r_rot = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("rot90.png", make_raster_invoice(90), "image/png")})
        assert r_rot.status_code == 200, r_rot.text
        assert r_rot.json()["items"][0]["batch_number"] == "AZM309"

        # 4 & 6. Missing critical info detection
        r_miss = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("missing.pdf", make_native_pdf("E2E-MISS-03", missing_batch=True), "application/pdf")})
        assert r_miss.status_code == 200
        miss_inv = r_miss.json()
        assert miss_inv["items"][0]["batch_number"] is None
        assert any(w["code"] == "MISSING_BATCH_NUMBER" for w in json.loads(miss_inv["validation_warnings_json"]))

        # Approval must be blocked while batch is missing
        bad_app = client.post(f"/api/invoices/{miss_inv['id']}/approve")
        assert bad_app.status_code == 400

        # 5. Correct extracted fields on native invoice and save draft
        nat_inv["items"][0]["quantity"] = "12"
        nat_inv["items"][0]["line_amount"] = "1440.00"
        draft_res = client.put(
            f"/api/invoices/{nat_inv['id']}/draft",
            json={
                "invoice_number": nat_inv["invoice_number"],
                "invoice_date": nat_inv["invoice_date"],
                "supplier_name_raw": nat_inv["supplier_name_raw"],
                "supplier_gstin_raw": nat_inv["supplier_gstin_raw"],
                "taxable_amount": "1440.00",
                "cgst_amount": "86.40",
                "sgst_amount": "86.40",
                "grand_total": "1612.80",
                "items": [
                    {
                        "row_index": 1,
                        "product_name": "Amoxicillin 500mg",
                        "batch_number": "AMX701",
                        "expiry_date": "11/2027",
                        "expiry_precision": "MONTH",
                        "pack_size": "10x10",
                        "quantity": "12",
                        "free_quantity": "0",
                        "purchase_rate": "120.00",
                        "line_amount": "1440.00",
                        "needs_review": False,
                    }
                ],
            },
        )
        assert draft_res.status_code == 200

        # 7 & 8. Approve + prevent duplicate approval; Reject missing-batch invoice
        app1 = client.post(f"/api/invoices/{nat_inv['id']}/approve")
        assert app1.status_code == 200
        assert app1.json()["status"] == "APPROVED"
        app2 = client.post(f"/api/invoices/{nat_inv['id']}/approve")
        assert app2.status_code == 200

        rej = client.post(f"/api/invoices/{miss_inv['id']}/reject", json={"reason": "Missing batch verified"})
        assert rej.status_code == 200
        assert rej.json()["status"] == "REJECTED"

        # 9. Verify inventory records (only 12 qty, not 24!)
        inv_items = client.get("/api/inventory").json()
        assert len(inv_items) == 1
        assert Decimal(inv_items[0]["quantity_on_hand"]) == Decimal("12.000")

        # 10. Export Excel and verify workbook contents via OpenPyXL
        xlsx_res = client.get("/api/reports/export/excel")
        assert xlsx_res.status_code == 200
        wb = load_workbook(BytesIO(xlsx_res.content))
        assert "Invoices" in wb.sheetnames and "Inventory" in wb.sheetnames
        assert wb["Inventory"].max_row == 2  # header + 1 item

        # 12. Invalid & corrupted files + path traversal filename check
        bad1 = client.post("/api/invoices/upload", files={"file": ("../../evil.txt", b"hello", "text/plain")})
        assert bad1.status_code == 400
        bad2 = client.post("/api/invoices/upload", files={"file": ("bad.pdf", b"%PDF-1.4 corrupted garbage", "application/pdf")})
        assert bad2.status_code == 400
        bad3 = client.post("/api/invoices/upload", files={"file": ("empty.png", b"", "image/png")})
        assert bad3.status_code == 400
    finally:
        client.close()
        proc.terminate()
        proc.wait(timeout=10)

    # 11. Restart server on same SQLite DB and verify persistence + login!
    proc2, client2 = _start_server(db_path, up_dir, pr_dir, port + 1)
    try:
        login = client2.post("/api/auth/login", json={"username": "e2e_admin", "password": "Password123"})
        assert login.status_code == 200, login.text
        stats = client2.get("/api/dashboard/stats").json()
        assert stats["invoices_processed"] == 4
        assert stats["inventory_records"] == 1
        stock = client2.get("/api/inventory").json()
        assert Decimal(stock[0]["quantity_on_hand"]) == Decimal("12.000")
        assert len(client2.get("/api/suppliers").json()) == 1
    finally:
        client2.close()
        proc2.terminate()
        proc2.wait(timeout=10)
