"""
Phase 3 — Measured Cold/Warm OCR Latency, Peak RSS RAM & Bulk Queue Throughput Benchmark.
Run on CPU inside an isolated temporary database directory. Saves backend/tests/artifacts/perf_benchmark.json.
"""

import ctypes
from ctypes import wintypes
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import time

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.main import app
from app.services.ocr_engine import ocr_engine


def _get_peak_rss_mb() -> float:
    """Measure process PeakWorkingSetSize on Windows via psapi.GetProcessMemoryInfo (stdlib ctypes)."""
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        hproc = k32.GetCurrentProcess()
        fn = getattr(k32, "K32GetProcessMemoryInfo", None) or ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
        fn.restype = wintypes.BOOL
        if fn(hproc, ctypes.byref(counters), counters.cb):
            return round(counters.PeakWorkingSetSize / (1024 * 1024), 2)
    except Exception:
        pass
    return 0.0


def _make_native_pdf() -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(45, 790, "PERF NAT PHARMA")
    c.drawString(360, 790, "Invoice No: PERF-NAT-01")
    c.drawString(360, 772, "Date: 04/12/2026")
    for x, h in zip([45, 210, 295, 375, 435, 500], ["Product", "Batch", "Expiry", "Qty", "Rate", "Amount"]):
        c.drawString(x, 725, h)
    for x, v in zip([45, 210, 295, 375, 435, 500], ["Metformin 500mg", "MET500", "11/2027", "10", "40.00", "400.00"]):
        c.drawString(x, 700, v)
    c.drawString(360, 640, "Grand Total: 448.00")
    c.save()
    return buf.getvalue()


def _make_raster_png(inv_no: str = "PERF-IMG-01") -> bytes:
    img = Image.new("RGB", (1300, 800), "white")
    d = ImageDraw.Draw(img)
    fp = r"C:\Windows\Fonts\arial.ttf"
    f_md = ImageFont.truetype(fp, 22) if Path(fp).exists() else ImageFont.load_default()
    f_sm = ImageFont.truetype(fp, 19) if Path(fp).exists() else ImageFont.load_default()
    d.text((55, 45), "PERF SCAN PHARMA", fill="black", font=f_md)
    d.text((55, 80), "GSTIN: 27AAACA8821K1Z4", fill="black", font=f_sm)
    d.text((860, 45), f"Invoice No: {inv_no}", fill="black", font=f_md)
    d.text((860, 80), "Date: 04/12/2026", fill="black", font=f_sm)
    cols = [(55, "Product"), (430, "Batch"), (610, "Expiry"), (760, "Qty"), (890, "Rate"), (1050, "Amount")]
    for x, h in cols:
        d.text((x, 190), h, fill="black", font=f_sm)
    for (x, _), val in zip(cols, ["Cefixime 200mg Tab", "B0I8S5", "10/2027", "10", "110.00", "1100.00"]):
        d.text((x, 250), val, fill="black", font=f_sm)
    d.text((860, 360), "Grand Total: 1232.00", fill="black", font=f_md)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_scanned_pdf(png_bytes: bytes) -> bytes:
    with Image.open(BytesIO(png_bytes)) as im:
        w, h = im.size
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.drawImage(ImageReader(BytesIO(png_bytes)), 0, 0, width=w, height=h)
    c.save()
    return buf.getvalue()


def run_perf_benchmark() -> dict:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp_path = Path(td)
        config.settings.database_url = f"sqlite:///{(tmp_path / 'perf.db').as_posix()}"
        config.settings.upload_dir = tmp_path / "uploads"
        config.settings.processed_dir = tmp_path / "processed"
        config.settings.backup_dir = tmp_path / "backups"
        config.settings.enable_ppstructure = False
        config.settings.ensure_directories()

        eng = database._create_engine(config.settings.database_url)
        database.engine = eng
        database.SessionLocal.configure(bind=eng)
        database.init_db()

        native_pdf = _make_native_pdf()
        raster_1 = _make_raster_png("PERF-COLD-01")
        raster_2 = _make_raster_png("PERF-WARM-02")
        scanned_pdf = _make_scanned_pdf(_make_raster_png("PERF-SCAN-03"))

        # Cold-start PaddleOCR load latency
        t0 = time.perf_counter()
        ocr_engine.get_ocr()
        cold_init_ms = int((time.perf_counter() - t0) * 1000)

        with TestClient(app) as client:
            assert client.post(
                "/api/auth/setup",
                json={"username": "perf_admin", "full_name": "Perf Admin", "password": "Password123"},
            ).status_code == 200

            t1 = time.perf_counter()
            r_nat = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("nat.pdf", native_pdf, "application/pdf")})
            assert r_nat.status_code == 200
            native_ms = int((time.perf_counter() - t1) * 1000)

            t2 = time.perf_counter()
            r_img1 = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("img1.png", raster_1, "image/png")})
            assert r_img1.status_code == 200
            raster_1_ms = int((time.perf_counter() - t2) * 1000)

            t3 = time.perf_counter()
            r_img2 = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("img2.png", raster_2, "image/png")})
            assert r_img2.status_code == 200
            raster_2_ms = int((time.perf_counter() - t3) * 1000)

            t4 = time.perf_counter()
            r_scan = client.post("/api/invoices/upload?run_ocr=true", files={"file": ("scan.pdf", scanned_pdf, "application/pdf")})
            assert r_scan.status_code == 200
            scanned_pdf_ms = int((time.perf_counter() - t4) * 1000)

            t5 = time.perf_counter()
            r_rec = client.post(f"/api/invoices/{r_img2.json()['id']}/recover?conf_threshold=0.99")
            assert r_rec.status_code == 200
            recovery_ms = int((time.perf_counter() - t5) * 1000)

            # Bulk queue throughput on 2 native PDFs (unique bytes)
            nat_2 = native_pdf.replace(b"PERF-NAT-01", b"PERF-BLK-02")
            t6 = time.perf_counter()
            bjob = client.post(
                "/api/invoices/bulk-upload",
                files=[
                    ("files", ("b1.pdf", native_pdf.replace(b"PERF-NAT-01", b"PERF-BLK-01"), "application/pdf")),
                    ("files", ("b2.pdf", nat_2, "application/pdf")),
                ],
            ).json()
            while True:
                st = client.get(f"/api/bulk-jobs/{bjob['id']}").json()
                if st["status"] in ("COMPLETED", "FAILED", "CANCELLED"):
                    break
                time.sleep(0.1)
            bulk_2_native_ms = int((time.perf_counter() - t6) * 1000)

        eng.dispose()

    report = {
        "cold_model_init_ms": cold_init_ms,
        "native_pdf_ms": native_ms,
        "warm_raster_ocr_1_ms": raster_1_ms,
        "warm_raster_ocr_2_ms": raster_2_ms,
        "scanned_pdf_ocr_ms": scanned_pdf_ms,
        "selective_recovery_ms": recovery_ms,
        "bulk_queue_2_native_ms": bulk_2_native_ms,
        "peak_rss_ram_mb": _get_peak_rss_mb(),
    }
    artifacts_dir = BACKEND_DIR / "tests" / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    (artifacts_dir / "perf_benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(run_perf_benchmark(), indent=2))
