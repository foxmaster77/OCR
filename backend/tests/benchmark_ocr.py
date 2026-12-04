"""
Real OCR 7-case benchmark executed end-to-end through FastAPI /api/invoices/upload.
Measures actual CER, WER, per-page latency, row recognition, bounding-box validity,
singleton model reuse, and missing/misread tokens. Writes OCR_BENCHMARK.md.
"""

from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter, ImageFont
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


def _levenshtein(seq1, seq2) -> int:
    n, m = len(seq1), len(seq2)
    if n == 0:
        return m
    if m == 0:
        return n
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, m + 1):
            cur = dp[j]
            cost = 0 if seq1[i - 1] == seq2[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[m]


def compute_cer_wer(gt_text: str, pred_text: str) -> tuple[float, float]:
    gt_norm = " ".join(gt_text.split())
    pred_norm = " ".join(pred_text.split())
    cer = _levenshtein(gt_norm, pred_norm) / max(len(gt_norm), 1)
    gt_words = gt_norm.split()
    pred_words = pred_norm.split()
    wer = _levenshtein(gt_words, pred_words) / max(len(gt_words), 1)
    return round(cer * 100.0, 2), round(wer * 100.0, 2)


def _load_font(size: int):
    for p in (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\calibri.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


@dataclass
class BenchmarkSample:
    name: str
    filename: str
    mime_type: str
    content: bytes
    gt_text: str
    gt_rows: list[list[str]]
    critical_tokens: list[str]


def _render_pharma_image(rows: list[list[str]], title: str, inv_no: str, inv_date: str, gstin: str, total: str) -> tuple[Image.Image, str]:
    img = Image.new("RGB", (1450, 900 + len(rows) * 55), "white")
    d = ImageDraw.Draw(img)
    f_lg = _load_font(28)
    f_md = _load_font(22)
    f_sm = _load_font(19)

    gt_lines: list[str] = []
    d.text((60, 45), title, fill="black", font=f_lg)
    gt_lines.append(title)
    hdr_left = f"GSTIN: {gstin}"
    d.text((60, 82), hdr_left, fill="black", font=f_sm)
    gt_lines.append(hdr_left)

    hdr_right_1 = f"Invoice No: {inv_no}"
    hdr_right_2 = f"Date: {inv_date}"
    d.text((920, 45), hdr_right_1, fill="black", font=f_md)
    d.text((920, 80), hdr_right_2, fill="black", font=f_md)
    gt_lines.extend([hdr_right_1, hdr_right_2])

    cols = [(60, "Product"), (430, "HSN"), (540, "Batch"), (700, "Expiry"), (840, "Qty"), (950, "MRP"), (1080, "Rate"), (1230, "Amount")]
    top_y = 175
    bottom_y = top_y + 70 + len(rows) * 65
    d.rectangle([50, top_y, 1390, bottom_y], outline="black", width=2)
    d.line([50, top_y + 55, 1390, top_y + 55], fill="black", width=2)

    for x, label in cols:
        d.text((x, top_y + 16), label, fill="black", font=f_sm)
    gt_lines.append(" ".join(label for _, label in cols))

    for r_idx, row in enumerate(rows):
        y = top_y + 75 + r_idx * 65
        if r_idx > 0:
            d.line([50, y - 12, 1390, y - 12], fill="black", width=1)
        for c_idx, val in enumerate(row):
            d.text((cols[c_idx][0], y), val, fill="black", font=f_sm)
        gt_lines.append(" ".join(row))

    tot_line = f"Grand Total: Rs {total}"
    d.text((960, bottom_y + 45), tot_line, fill="black", font=f_lg)
    gt_lines.append(tot_line)
    return img, "\n".join(gt_lines)


def _make_native_pdf(rows_p1: list[list[str]], rows_p2: list[list[str]] | None = None) -> tuple[bytes, str, list[list[str]], list[str]]:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    gt_lines = [
        "VANGUARD PHARMA SUPPLIES",
        "Invoice No: VGP-2026-771 Date: 03-12-2026",
        "GSTIN: 27AAACV5512B1Z9",
        "Product HSN Batch Expiry Qty MRP Rate Amount",
    ]
    c.setFont("Helvetica-Bold", 13)
    c.drawString(45, 790, "VANGUARD PHARMA SUPPLIES")
    c.setFont("Helvetica", 10)
    c.drawString(45, 770, "Invoice No: VGP-2026-771   Date: 03-12-2026")
    c.drawString(45, 755, "GSTIN: 27AAACV5512B1Z9")

    xs = [45, 200, 250, 315, 375, 420, 465, 515]
    headers = ["Product", "HSN", "Batch", "Expiry", "Qty", "MRP", "Rate", "Amount"]
    for x, h in zip(xs, headers):
        c.drawString(x, 725, h)

    y = 705
    for r in rows_p1:
        for x, val in zip(xs, r):
            c.drawString(x, y, val)
        gt_lines.append(" ".join(r))
        y -= 20

    all_rows = list(rows_p1)
    if rows_p2:
        c.showPage()
        c.setFont("Helvetica-Bold", 12)
        c.drawString(45, 790, "VANGUARD PHARMA SUPPLIES - Page 2")
        gt_lines.append("VANGUARD PHARMA SUPPLIES - Page 2")
        c.setFont("Helvetica", 10)
        for x, h in zip(xs, headers):
            c.drawString(x, 760, h)
        gt_lines.append(" ".join(headers))
        y = 740
        for r in rows_p2:
            for x, val in zip(xs, r):
                c.drawString(x, y, val)
            gt_lines.append(" ".join(r))
            y -= 20
        all_rows.extend(rows_p2)

    c.drawString(400, y - 20, "Grand Total: Rs 6420.00")
    gt_lines.append("Grand Total: Rs 6420.00")
    c.save()
    tokens = ["VGP-2026-771", "27AAACV5512B1Z9", "6420.00"] + [r[2] for r in all_rows]
    return buf.getvalue(), "\n".join(gt_lines), all_rows, tokens


def run_benchmark() -> dict:
    rows_2 = [
        ["Amoxicillin 500mg Cap", "3004", "AMX884", "10/2027", "20", "180.00", "135.00", "2700.00"],
        ["Azithromycin 250mg Tab", "3004", "AZT219", "08/2027", "10", "140.00", "105.00", "1050.00"],
    ]
    rows_5 = [
        ["Amoxicillin 500mg Cap", "3004", "AMX884", "10/2027", "20", "180.00", "135.00", "2700.00"],
        ["Azithromycin 250mg Tab", "3004", "AZT219", "08/2027", "10", "140.00", "105.00", "1050.00"],
        ["Paracetamol 650mg Tab", "3004", "PCM410", "12/2027", "50", "32.00", "24.00", "1200.00"],
        ["Pantoprazole 40mg Tab", "3004", "PAN773", "09/2027", "15", "110.00", "80.00", "1200.00"],
        ["Metformin 500mg SR", "3004", "MET552", "06/2028", "30", "48.00", "35.00", "1050.00"],
    ]

    samples: list[BenchmarkSample] = []

    # 1. Clean image
    img1, gt1 = _render_pharma_image(rows_2, "MEDLIFE HEALTHCARE", "INV-2026-101", "04/12/2026", "27AADCM4120F1Z5", "3750.00")
    b1 = BytesIO()
    img1.save(b1, format="PNG")
    samples.append(BenchmarkSample("1. Clean pharmacy invoice image", "clean.png", "image/png", b1.getvalue(), gt1, rows_2, ["INV-2026-101", "27AADCM4120F1Z5", "AMX884", "AZT219", "3750.00"]))

    # 2. Rotated invoice (90 deg)
    rot_img = img1.rotate(90, expand=True)
    b2 = BytesIO()
    rot_img.save(b2, format="PNG")
    samples.append(BenchmarkSample("2. Rotated invoice (90 deg)", "rotated.png", "image/png", b2.getvalue(), gt1, rows_2, ["INV-2026-101", "27AADCM4120F1Z5", "AMX884", "AZT219", "3750.00"]))

    # 3. Blurry JPEG invoice
    blur_img = img1.filter(ImageFilter.GaussianBlur(radius=1.2))
    b3 = BytesIO()
    blur_img.save(b3, format="JPEG", quality=72)
    samples.append(BenchmarkSample("3. Blurry JPEG invoice", "blurry.jpg", "image/jpeg", b3.getvalue(), gt1, rows_2, ["INV-2026-101", "27AADCM4120F1Z5", "AMX884", "AZT219", "3750.00"]))

    # 4. Scanned PDF (raster wrapped in PDF)
    b4_img = BytesIO()
    img1.save(b4_img, format="PNG")
    b4_img.seek(0)
    b4_pdf = BytesIO()
    c4 = canvas.Canvas(b4_pdf, pagesize=(img1.width, img1.height))
    c4.drawImage(ImageReader(b4_img), 0, 0, width=img1.width, height=img1.height)
    c4.save()
    samples.append(BenchmarkSample("4. Scanned PDF", "scanned.pdf", "application/pdf", b4_pdf.getvalue(), gt1, rows_2, ["INV-2026-101", "27AADCM4120F1Z5", "AMX884", "AZT219", "3750.00"]))

    # 5. Native digital PDF
    p5_bytes, gt5, rows5, tok5 = _make_native_pdf(rows_2)
    samples.append(BenchmarkSample("5. Native digital PDF", "native.pdf", "application/pdf", p5_bytes, gt5, rows5, tok5))

    # 6. Multi-page invoice (2 pages native)
    p6_bytes, gt6, rows6, tok6 = _make_native_pdf(rows_2, rows_5[2:4])
    samples.append(BenchmarkSample("6. Multi-page invoice (2 pages)", "multipage.pdf", "application/pdf", p6_bytes, gt6, rows6, tok6))

    # 7. Multi-row invoice (5 product rows raster)
    img7, gt7 = _render_pharma_image(rows_5, "APEX BIO PHARMA", "INV-2026-505", "04/12/2026", "29AABCA9921M1Z1", "7200.00")
    b7 = BytesIO()
    img7.save(b7, format="PNG")
    samples.append(BenchmarkSample("7. Multi-row invoice (5 rows)", "multirow.png", "image/png", b7.getvalue(), gt7, rows_5, ["INV-2026-505", "29AABCA9921M1Z1", "AMX884", "AZT219", "PCM410", "PAN773", "MET552", "7200.00"]))

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp_path = Path(td)
        orig_db = config.settings.database_url
        orig_up = config.settings.upload_dir
        orig_pr = config.settings.processed_dir
        orig_pp = config.settings.enable_ppstructure

        config.settings.database_url = f"sqlite:///{(tmp_path / 'bench.db').as_posix()}"
        config.settings.upload_dir = tmp_path / "uploads"
        config.settings.processed_dir = tmp_path / "processed"
        config.settings.enable_ppstructure = False
        config.settings.ensure_directories()

        eng = database._create_engine(config.settings.database_url)
        database.engine = eng
        database.SessionLocal.configure(bind=eng)
        database.init_db()

        results = []
        model_ids = []
        with TestClient(app) as client:
            assert client.post(
                "/api/auth/setup",
                json={"username": "bench_ocr_admin", "full_name": "Bench Admin", "password": "Password123"},
            ).status_code == 200
            for s in samples:
                print(f"Benchmarking: {s.name}...", flush=True)
                res = client.post(
                    "/api/invoices/upload?run_ocr=true",
                    files={"file": (s.filename, s.content, s.mime_type)},
                )
                assert res.status_code == 200, f"{s.name} failed: {res.text}"
                body = res.json()
                ocr_json = json.loads(body["raw_ocr_json"])

                pred_text = "\n".join(p["raw_text"] for p in ocr_json["pages"])
                cer, wer = compute_cer_wer(s.gt_text, pred_text)
                page_count = max(1, body["page_count"])
                ms_per_page = round(body["processing_duration_ms"] / page_count, 1)

                # Bounding-box validity check
                total_boxes = 0
                valid_boxes = 0
                for p in ocr_json["pages"]:
                    pw, ph = p["width"], p["height"]
                    for blk in p["blocks"]:
                        total_boxes += 1
                        x0, y0, x1, y1 = blk["bbox"]
                        if 0 <= x0 < x1 <= pw + 2 and 0 <= y0 < y1 <= ph + 2:
                            valid_boxes += 1
                bbox_pct = round(100.0 * valid_boxes / max(total_boxes, 1), 1)

                # Row recognition check against extracted tables or reconstructed lines
                table_rows_flat: list[str] = []
                for p in ocr_json["pages"]:
                    for tbl in p.get("tables", []):
                        for row in tbl:
                            table_rows_flat.append(" ".join(str(c or "") for c in row).upper())
                fallback_lines = [ln.upper() for ln in pred_text.splitlines()]
                candidate_lines = table_rows_flat if table_rows_flat else fallback_lines

                matched_rows = 0
                for gt_row in s.gt_rows:
                    # Key identity tokens: product first word, batch, qty, amount
                    keys = [gt_row[0].split()[0].upper(), gt_row[2].upper(), gt_row[4].upper(), gt_row[7].upper()]
                    if any(all(k in cand for k in keys) for cand in candidate_lines):
                        matched_rows += 1

                missing_tokens = [tok for tok in s.critical_tokens if tok.upper() not in pred_text.upper()]
                model_ids.append(id(ocr_engine.get_ocr()))

                results.append(
                    {
                        "name": s.name,
                        "method": body["processing_method"],
                        "pages": page_count,
                        "duration_ms": body["processing_duration_ms"],
                        "ms_per_page": ms_per_page,
                        "cer_pct": cer,
                        "wer_pct": wer,
                        "rows_matched": f"{matched_rows}/{len(s.gt_rows)}",
                        "bbox_valid_pct": bbox_pct,
                        "valid_boxes": f"{valid_boxes}/{total_boxes}",
                        "missing_tokens": missing_tokens,
                    }
                )

        eng.dispose()
        config.settings.database_url = orig_db
        config.settings.upload_dir = orig_up
        config.settings.processed_dir = orig_pr
        config.settings.enable_ppstructure = orig_pp

    singleton_ok = len(set(model_ids)) == 1
    return {"singleton_reused": singleton_ok, "results": results}


def write_report(report: dict) -> Path:
    lines = [
        "# PHARMA OCR — 7-Case OCR Pipeline Benchmark",
        "",
        "Measured end-to-end through FastAPI `POST /api/invoices/upload?run_ocr=true`.",
        "",
        f"- **OCR Model Singleton Reused Across Requests:** `{report['singleton_reused']}`",
        "- **PP-StructureV3 Default:** `False` (positional table reconstruction + `pdfplumber` active)",
        "",
        "| Case | Method | Pages | ms / page | CER (%) | WER (%) | Rows Matched | BBox Valid | Missing Critical Tokens |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in report["results"]:
        missing = ", ".join(r["missing_tokens"]) if r["missing_tokens"] else "None"
        lines.append(
            f"| {r['name']} | `{r['method']}` | {r['pages']} | {r['ms_per_page']} | {r['cer_pct']} | {r['wer_pct']} | {r['rows_matched']} | {r['bbox_valid_pct']}% ({r['valid_boxes']}) | {missing} |"
        )
    out_path = REPO_ROOT / "OCR_BENCHMARK.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


if __name__ == "__main__":
    rep = run_benchmark()
    path = write_report(rep)
    print(f"Wrote {path}")
    print(json.dumps(rep, indent=2))
