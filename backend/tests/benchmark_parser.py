"""
Phase E — 11-Layout Pharmacy Invoice Intelligence Evaluation Benchmark.
Separate from development OCR benchmark samples.
Measures exact-match accuracy across:
- Invoice numbers
- Product names
- Batch numbers
- Expiry dates
- Quantities
- Prices (purchase_rate, mrp, line_amount, grand_total)
- Complete product rows
Saves measured results to backend/tests/artifacts/parser_benchmark.json and PARSER_BENCHMARK.md.
"""

from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.main import app


@dataclass
class ExpectedRow:
    product_name: str | None
    batch_number: str | None
    expiry_date: str | None
    quantity: Decimal | None
    purchase_rate: Decimal | None
    line_amount: Decimal | None


@dataclass
class EvalLayout:
    layout_id: str
    description: str
    filename: str
    mime_type: str
    content: bytes
    expected_invoice_number: str | None
    expected_grand_total: Decimal | None
    expected_rows: list[ExpectedRow]


def _load_font(size: int):
    for p in (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\calibri.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def _pdf_from_draw(draw_fn) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    draw_fn(c)
    c.save()
    return buf.getvalue()


def _build_eval_layouts() -> list[EvalLayout]:
    layouts: list[EvalLayout] = []

    # 1. Bordered CGST/SGST Invoice
    def draw_l1(c):
        c.setFont("Helvetica-Bold", 13)
        c.drawString(45, 790, "APOLLO MEDICORP PVT LTD")
        c.setFont("Helvetica", 10)
        c.drawString(45, 772, "42 Pharma Park, Andheri East, Mumbai 400069")
        c.drawString(45, 756, "GSTIN: 27AAACA8821K1Z4")
        c.drawString(370, 790, "Invoice No: AMC-26-901")
        c.drawString(370, 772, "Invoice Date: 02/12/2026")
        c.drawString(370, 756, "PO Ref: PO-5501")
        xs = [45, 200, 250, 315, 375, 420, 465, 515]
        hdrs = ["Product", "HSN", "Batch", "Exp", "Qty", "MRP", "Rate", "Amount"]
        c.rect(40, 645, 520, 80)
        c.line(40, 705, 560, 705)
        for x, h in zip(xs, hdrs):
            c.drawString(x, 712, h)
        r1 = ["Cefixime 200mg Tab", "3004", "CFX401", "09/2027", "10", "165.00", "120.00", "1200.00"]
        r2 = ["Montelukast 10mg", "3004", "MNT772", "11/2027", "20", "190.00", "140.00", "2800.00"]
        for x, v in zip(xs, r1):
            c.drawString(x, 685, v)
        for x, v in zip(xs, r2):
            c.drawString(x, 660, v)
        c.drawString(380, 615, "Taxable Amount: 4000.00")
        c.drawString(380, 598, "CGST 6%: 240.00")
        c.drawString(380, 581, "SGST 6%: 240.00")
        c.drawString(380, 560, "Grand Total: Rs 4480.00")

    layouts.append(
        EvalLayout(
            "L01_bordered_cgst",
            "Bordered CGST+SGST invoice",
            "l01.pdf",
            "application/pdf",
            _pdf_from_draw(draw_l1),
            "AMC-26-901",
            Decimal("4480.00"),
            [
                ExpectedRow("Cefixime 200mg Tab", "CFX401", "09/2027", Decimal("10"), Decimal("120.00"), Decimal("1200.00")),
                ExpectedRow("Montelukast 10mg", "MNT772", "11/2027", Decimal("20"), Decimal("140.00"), Decimal("2800.00")),
            ],
        )
    )

    # 2. Borderless Wholesale Invoice with Particulars, B.No, Exp.Date, PTR, Net Amount
    def draw_l2(c):
        c.setFont("Helvetica-Bold", 13)
        c.drawString(45, 790, "ZENITH PHARMA AGENCIES")
        c.setFont("Helvetica", 10)
        c.drawString(45, 772, "GSTIN: 29AAACZ1190F1Z1")
        c.drawString(370, 790, "Bill No: ZPA-8812")
        c.drawString(370, 772, "Date: 04-12-2026")
        xs = [45, 220, 305, 385, 435, 495]
        hdrs = ["Particulars", "B.No", "Exp.Date", "QTY", "PTR", "Net Amount"]
        for x, h in zip(xs, hdrs):
            c.drawString(x, 720, h)
        r1 = ["Telmisartan 40mg Tab", "TLM309", "07/2028", "30", "65.00", "1950.00"]
        r2 = ["Atorvastatin 10mg Tab", "ATR612", "05/2028", "25", "42.00", "1050.00"]
        for x, v in zip(xs, r1):
            c.drawString(x, 695, v)
        for x, v in zip(xs, r2):
            c.drawString(x, 675, v)
        c.drawString(380, 635, "Taxable Value: 3000.00")
        c.drawString(380, 615, "Grand Total: 3360.00")

    layouts.append(
        EvalLayout(
            "L02_borderless_ptr",
            "Borderless invoice (Particulars, B.No, PTR, Net Amount)",
            "l02.pdf",
            "application/pdf",
            _pdf_from_draw(draw_l2),
            "ZPA-8812",
            Decimal("3360.00"),
            [
                ExpectedRow("Telmisartan 40mg Tab", "TLM309", "07/2028", Decimal("30"), Decimal("65.00"), Decimal("1950.00")),
                ExpectedRow("Atorvastatin 10mg Tab", "ATR612", "05/2028", Decimal("25"), Decimal("42.00"), Decimal("1050.00")),
            ],
        )
    )

    # 3. Interstate IGST + Scheme/Free Qty + Disc%
    def draw_l3(c):
        c.setFont("Helvetica-Bold", 13)
        c.drawString(45, 790, "BHARAT LIFE SCIENCES")
        c.setFont("Helvetica", 10)
        c.drawString(45, 772, "GSTIN: 24AAACB3310P1Z8")
        c.drawString(370, 790, "Invoice No: BLS-409")
        c.drawString(370, 772, "Date: 01/12/2026")
        xs = [45, 190, 260, 325, 365, 405, 450, 505]
        hdrs = ["Item", "Batch No", "Expiry", "Qty", "Scheme", "Rate", "Disc%", "Value"]
        for x, h in zip(xs, hdrs):
            c.drawString(x, 720, h)
        r1 = ["Dolo 650mg Strip", "DLO992", "10/2027", "40", "4", "25.00", "10", "900.00"]
        for x, v in zip(xs, r1):
            c.drawString(x, 695, v)
        c.drawString(380, 640, "Taxable Amount: 900.00")
        c.drawString(380, 622, "IGST 12%: 108.00")
        c.drawString(380, 602, "Grand Total: 1008.00")

    layouts.append(
        EvalLayout(
            "L03_igst_scheme_disc",
            "Interstate IGST with Free/Scheme qty and Disc%",
            "l03.pdf",
            "application/pdf",
            _pdf_from_draw(draw_l3),
            "BLS-409",
            Decimal("1008.00"),
            [
                ExpectedRow("Dolo 650mg Strip", "DLO992", "10/2027", Decimal("40"), Decimal("25.00"), Decimal("900.00")),
            ],
        )
    )

    # 4. Multi-line product names + Mfg sublines
    def draw_l4(c):
        c.setFont("Helvetica-Bold", 13)
        c.drawString(45, 790, "NOVACARE PHARMA DIST")
        c.setFont("Helvetica", 10)
        c.drawString(45, 772, "GSTIN: 33AAACN7741E1Z2")
        c.drawString(370, 790, "Invoice No: NVC-711")
        c.drawString(370, 772, "Date: 03/12/2026")
        xs = [45, 225, 305, 385, 445, 510]
        hdrs = ["Description", "Batch", "Exp", "Quantity", "Rate", "Amount"]
        for x, h in zip(xs, hdrs):
            c.drawString(x, 720, h)
        r1 = ["Amoxicillin & Clavulanate", "CLV501", "08/2027", "15", "180.00", "2700.00"]
        for x, v in zip(xs, r1):
            c.drawString(x, 698, v)
        c.drawString(45, 682, "Potassium IP 625mg")
        c.drawString(45, 666, "Mfg: Cipla Ltd")
        c.drawString(380, 620, "Grand Total: 3024.00")

    layouts.append(
        EvalLayout(
            "L04_multiline_product",
            "Multi-line wrapped product name + Mfg subline",
            "l04.pdf",
            "application/pdf",
            _pdf_from_draw(draw_l4),
            "NVC-711",
            Decimal("3024.00"),
            [
                ExpectedRow("Amoxicillin & Clavulanate Potassium IP 625mg", "CLV501", "08/2027", Decimal("15"), Decimal("180.00"), Decimal("2700.00")),
            ],
        )
    )

    # 5. Multi-page invoice with repeated table header
    def draw_l5(c):
        c.setFont("Helvetica-Bold", 13)
        c.drawString(45, 790, "SUNRISE PHARMA DISTRIBUTORS")
        c.setFont("Helvetica", 10)
        c.drawString(45, 772, "GSTIN: 27AAACS6620L1Z3")
        c.drawString(370, 790, "Invoice No: SR-2026-301")
        c.drawString(370, 772, "Date: 04/12/2026")
        xs = [45, 220, 300, 380, 440, 505]
        hdrs = ["Product Name", "Batch No", "Expiry", "Qty", "Rate", "Amount"]
        for x, h in zip(xs, hdrs):
            c.drawString(x, 720, h)
        for x, v in zip(xs, ["Insulin Glargine Pen", "INS102", "03/2027", "5", "620.00", "3100.00"]):
            c.drawString(x, 695, v)
        c.showPage()
        c.setFont("Helvetica", 10)
        for x, h in zip(xs, hdrs):
            c.drawString(x, 770, h)
        for x, v in zip(xs, ["Metformin 850mg SR", "MET808", "12/2027", "20", "40.00", "800.00"]):
            c.drawString(x, 745, v)
        c.drawString(380, 700, "Grand Total: 4368.00")

    layouts.append(
        EvalLayout(
            "L05_multipage_repeated_header",
            "2-page invoice with repeated table header",
            "l05.pdf",
            "application/pdf",
            _pdf_from_draw(draw_l5),
            "SR-2026-301",
            Decimal("4368.00"),
            [
                ExpectedRow("Insulin Glargine Pen", "INS102", "03/2027", Decimal("5"), Decimal("620.00"), Decimal("3100.00")),
                ExpectedRow("Metformin 850mg SR", "MET808", "12/2027", Decimal("20"), Decimal("40.00"), Decimal("800.00")),
            ],
        )
    )

    # 6. Missing fields layout (missing batch on row 2 -> must remain None!)
    def draw_l6(c):
        c.setFont("Helvetica-Bold", 13)
        c.drawString(45, 790, "DELTA MEDICO WHOLESALE")
        c.setFont("Helvetica", 10)
        c.drawString(370, 790, "Invoice No: DMW-512")
        c.drawString(370, 772, "Date: 04/12/2026")
        xs = [45, 220, 300, 380, 440, 505]
        hdrs = ["Product", "Batch", "Exp", "Qty", "Rate", "Amount"]
        for x, h in zip(xs, hdrs):
            c.drawString(x, 720, h)
        for x, v in zip(xs, ["Omeprazole 20mg Cap", "OMP221", "09/2027", "10", "55.00", "550.00"]):
            c.drawString(x, 695, v)
        # Row 2 intentionally has NO batch cell
        for x, v in zip([45, 300, 380, 440, 505], ["Cetirizine 10mg Tab", "10/2027", "12", "20.00", "240.00"]):
            c.drawString(x, 675, v)
        c.drawString(380, 630, "Grand Total: 790.00")

    layouts.append(
        EvalLayout(
            "L06_missing_fields",
            "Intentionally missing batch & GSTIN (must remain null)",
            "l06.pdf",
            "application/pdf",
            _pdf_from_draw(draw_l6),
            "DMW-512",
            Decimal("790.00"),
            [
                ExpectedRow("Omeprazole 20mg Cap", "OMP221", "09/2027", Decimal("10"), Decimal("55.00"), Decimal("550.00")),
                ExpectedRow("Cetirizine 10mg Tab", None, "10/2027", Decimal("12"), Decimal("20.00"), Decimal("240.00")),
            ],
        )
    )

    # 7. Similar / ambiguous lookalike batch identifiers (O/0, I/1, S/5, B/8)
    def draw_l7(c):
        c.setFont("Helvetica-Bold", 13)
        c.drawString(45, 790, "PRECISION PHARMA CORP")
        c.setFont("Helvetica", 10)
        c.drawString(45, 772, "GSTIN: 07AAACP9012M1Z7")
        c.drawString(370, 790, "Invoice No: PPC-108")
        c.drawString(370, 772, "Date: 04/12/2026")
        xs = [45, 220, 315, 385, 445, 505]
        hdrs = ["Product", "Lot No", "Exp", "Qty", "Rate", "Amount"]
        for x, h in zip(xs, hdrs):
            c.drawString(x, 720, h)
        for x, v in zip(xs, ["Clopidogrel 75mg", "B0O1I5S8", "04/2028", "10", "90.00", "900.00"]):
            c.drawString(x, 695, v)
        for x, v in zip(xs, ["Rosuvastatin 20mg", "O10I2S5B8", "06/2028", "10", "110.00", "1100.00"]):
            c.drawString(x, 675, v)
        c.drawString(380, 630, "Grand Total: 2240.00")

    layouts.append(
        EvalLayout(
            "L07_ambiguous_batches",
            "Lookalike batch IDs (B0O1I5S8, O10I2S5B8) preserved verbatim",
            "l07.pdf",
            "application/pdf",
            _pdf_from_draw(draw_l7),
            "PPC-108",
            Decimal("2240.00"),
            [
                ExpectedRow("Clopidogrel 75mg", "B0O1I5S8", "04/2028", Decimal("10"), Decimal("90.00"), Decimal("900.00")),
                ExpectedRow("Rosuvastatin 20mg", "O10I2S5B8", "06/2028", Decimal("10"), Decimal("110.00"), Decimal("1100.00")),
            ],
        )
    )

    # 8. Diverse date & expiry formats
    def draw_l8(c):
        c.setFont("Helvetica-Bold", 13)
        c.drawString(45, 790, "ORBIT HEALTHCARE")
        c.setFont("Helvetica", 10)
        c.drawString(45, 772, "GSTIN: 36AAACO5521Q1Z9")
        c.drawString(370, 790, "Inv No: ORB-2026-19")
        c.drawString(370, 772, "Invoice Date: 04-Dec-2026")
        xs = [45, 220, 300, 385, 445, 505]
        hdrs = ["Product", "Batch", "Expiry", "Qty", "Rate", "Amount"]
        for x, h in zip(xs, hdrs):
            c.drawString(x, 720, h)
        for x, v in zip(xs, ["Rabeprazole 20mg", "RAB11", "08/27", "10", "45.00", "450.00"]):
            c.drawString(x, 695, v)
        for x, v in zip(xs, ["Domperidone 10mg", "DOM22", "Sep-2028", "10", "30.00", "300.00"]):
            c.drawString(x, 675, v)
        for x, v in zip(xs, ["Levocetirizine 5mg", "LVC33", "15/11/2027", "10", "25.00", "250.00"]):
            c.drawString(x, 655, v)
        c.drawString(380, 610, "Grand Total: 1120.00")

    layouts.append(
        EvalLayout(
            "L08_diverse_dates",
            "Mixed date & expiry precision (MM/YY, MMM-YYYY, DD/MM/YYYY)",
            "l08.pdf",
            "application/pdf",
            _pdf_from_draw(draw_l8),
            "ORB-2026-19",
            Decimal("1120.00"),
            [
                ExpectedRow("Rabeprazole 20mg", "RAB11", "08/2027", Decimal("10"), Decimal("45.00"), Decimal("450.00")),
                ExpectedRow("Domperidone 10mg", "DOM22", "09/2028", Decimal("10"), Decimal("30.00"), Decimal("300.00")),
                ExpectedRow("Levocetirizine 5mg", "LVC33", "2027-11-15", Decimal("10"), Decimal("25.00"), Decimal("250.00")),
            ],
        )
    )

    # 9. Indian comma-grouped currency & negative round-off
    def draw_l9(c):
        c.setFont("Helvetica-Bold", 13)
        c.drawString(45, 790, "METRO SURGICAL & PHARMA")
        c.setFont("Helvetica", 10)
        c.drawString(45, 772, "GSTIN: 27AAACM9801R1Z5")
        c.drawString(360, 790, "Invoice No: MSP-9001")
        c.drawString(360, 772, "Date: 2026-12-04")
        xs = [45, 220, 300, 380, 435, 500]
        hdrs = ["Product", "Batch", "Exp", "Qty", "Rate", "Amount"]
        for x, h in zip(xs, hdrs):
            c.drawString(x, 720, h)
        for x, v in zip(xs, ["Albumin Human 20%", "ALB904", "05/2027", "50", "2,490.00", "1,24,500.00"]):
            c.drawString(x, 695, v)
        c.drawString(350, 645, "Taxable Amount: 1,24,500.00")
        c.drawString(350, 628, "CGST 6%: 7,470.00")
        c.drawString(350, 611, "SGST 6%: 7,470.00")
        c.drawString(350, 594, "Round Off: -0.42")
        c.drawString(350, 574, "Grand Total: Rs. 1,39,439.58")

    layouts.append(
        EvalLayout(
            "L09_indian_currency_roundoff",
            "Indian lakh-grouped commas + negative round-off",
            "l09.pdf",
            "application/pdf",
            _pdf_from_draw(draw_l9),
            "MSP-9001",
            Decimal("139439.58"),
            [
                ExpectedRow("Albumin Human 20%", "ALB904", "05/2027", Decimal("50"), Decimal("2490.00"), Decimal("124500.00")),
            ],
        )
    )

    # 10. Low-quality / skewed JPEG scan processed through real PaddleOCR
    img10 = Image.new("RGB", (1450, 950), "white")
    d10 = ImageDraw.Draw(img10)
    f_lg = _load_font(28)
    f_md = _load_font(22)
    f_sm = _load_font(19)
    d10.text((60, 45), "CAREWELL REMEDIES", fill="black", font=f_lg)
    d10.text((60, 82), "GSTIN: 27AAACC4120N1Z8", fill="black", font=f_sm)
    d10.text((920, 45), "Invoice No: CWR-2026-88", fill="black", font=f_md)
    d10.text((920, 80), "Date: 04/12/2026", fill="black", font=f_md)
    cols10 = [(60, "Product"), (430, "HSN"), (540, "Batch"), (700, "Expiry"), (840, "Qty"), (960, "Rate"), (1140, "Amount")]
    for x, lbl in cols10:
        d10.text((x, 195), lbl, fill="black", font=f_sm)
    r10_1 = ["Glimepiride 2mg Tab", "3004", "GLM701", "11/2027", "20", "62.50", "1250.00"]
    r10_2 = ["Losartan 50mg Tab", "3004", "LOS304", "09/2027", "10", "55.00", "550.00"]
    for x, v in zip([c[0] for c in cols10], r10_1):
        d10.text((x, 260), v, fill="black", font=f_sm)
    for x, v in zip([c[0] for c in cols10], r10_2):
        d10.text((x, 325), v, fill="black", font=f_sm)
    d10.text((920, 430), "Grand Total: Rs 2016.00", fill="black", font=f_lg)
    skew10 = img10.rotate(1.8, resample=Image.BICUBIC, expand=True, fillcolor="white")
    low10 = ImageEnhance.Contrast(skew10).enhance(0.65)
    buf10 = BytesIO()
    low10.save(buf10, format="JPEG", quality=75)

    layouts.append(
        EvalLayout(
            "L10_low_quality_skewed_ocr",
            "1.8 deg skewed low-contrast JPEG via real PaddleOCR",
            "l10.jpg",
            "image/jpeg",
            buf10.getvalue(),
            "CWR-2026-88",
            Decimal("2016.00"),
            [
                ExpectedRow("Glimepiride 2mg Tab", "GLM701", "11/2027", Decimal("20"), Decimal("62.50"), Decimal("1250.00")),
                ExpectedRow("Losartan 50mg Tab", "LOS304", "09/2027", Decimal("10"), Decimal("55.00"), Decimal("550.00")),
            ],
        )
    )

    # 11. Headerless Page 2 continuation + PTS column
    def draw_l11(c):
        c.setFont("Helvetica-Bold", 13)
        c.drawString(45, 790, "lifeline pharma distributors".upper())
        c.setFont("Helvetica", 10)
        c.drawString(45, 772, "GSTIN: 27AAACL1092B1Z2")
        c.drawString(370, 790, "Invoice No: LLP-410")
        c.drawString(370, 772, "Date: 04/12/2026")
        xs = [45, 220, 300, 380, 440, 505]
        hdrs = ["Product", "Batch", "Exp", "Qty", "PTS", "Amount"]
        for x, h in zip(xs, hdrs):
            c.drawString(x, 720, h)
        for x, v in zip(xs, ["Pregabalin 75mg Cap", "PRG110", "01/2028", "10", "110.00", "1100.00"]):
            c.drawString(x, 695, v)
        c.showPage()
        c.setFont("Helvetica", 10)
        # No repeated header on page 2 -> spatial continuation!
        for x, v in zip(xs, ["Gabapentin 300mg Tab", "GAB220", "02/2028", "10", "95.00", "950.00"]):
            c.drawString(x, 770, v)
        c.drawString(380, 720, "Grand Total: 2296.00")

    layouts.append(
        EvalLayout(
            "L11_headerless_cont_pts",
            "Headerless page-2 continuation + PTS rate column",
            "l11.pdf",
            "application/pdf",
            _pdf_from_draw(draw_l11),
            "LLP-410",
            Decimal("2296.00"),
            [
                ExpectedRow("Pregabalin 75mg Cap", "PRG110", "01/2028", Decimal("10"), Decimal("110.00"), Decimal("1100.00")),
                ExpectedRow("Gabapentin 300mg Tab", "GAB220", "02/2028", Decimal("10"), Decimal("95.00"), Decimal("950.00")),
            ],
        )
    )

    return layouts


def _dec_eq(a: str | None, b: Decimal | None) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return Decimal(str(a)).quantize(Decimal("0.01")) == b.quantize(Decimal("0.01"))


def _str_eq(a: str | None, b: str | None) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return " ".join(a.split()).strip().lower() == " ".join(b.split()).strip().lower()


def run_parser_benchmark() -> dict:
    layouts = _build_eval_layouts()
    metrics = {
        "invoice_number": {"matched": 0, "total": 0},
        "grand_total": {"matched": 0, "total": 0},
        "product_name": {"matched": 0, "total": 0},
        "batch_number": {"matched": 0, "total": 0},
        "expiry_date": {"matched": 0, "total": 0},
        "quantity": {"matched": 0, "total": 0},
        "prices": {"matched": 0, "total": 0},
        "complete_rows": {"matched": 0, "total": 0},
    }
    per_layout = []

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp_path = Path(td)
        orig_db = config.settings.database_url
        orig_up = config.settings.upload_dir
        orig_pr = config.settings.processed_dir
        orig_pp = config.settings.enable_ppstructure

        config.settings.database_url = f"sqlite:///{(tmp_path / 'eval.db').as_posix()}"
        config.settings.upload_dir = tmp_path / "uploads"
        config.settings.processed_dir = tmp_path / "processed"
        config.settings.enable_ppstructure = False
        config.settings.ensure_directories()

        eng = database._create_engine(config.settings.database_url)
        database.engine = eng
        database.SessionLocal.configure(bind=eng)
        database.init_db()

        with TestClient(app) as client:
            assert client.post(
                "/api/auth/setup",
                json={"username": "bench_admin", "full_name": "Bench Admin", "password": "Password123"},
            ).status_code == 200
            for lay in layouts:
                print(f"Evaluating {lay.layout_id}...", flush=True)
                res = client.post(
                    "/api/invoices/upload?run_ocr=true",
                    files={"file": (lay.filename, lay.content, lay.mime_type)},
                )
                assert res.status_code == 200, f"{lay.layout_id}: {res.text}"
                inv = res.json()

                inv_no_ok = _str_eq(inv["invoice_number"], lay.expected_invoice_number)
                gt_ok = _dec_eq(inv["grand_total"], lay.expected_grand_total)
                metrics["invoice_number"]["total"] += 1
                metrics["invoice_number"]["matched"] += int(inv_no_ok)
                metrics["grand_total"]["total"] += 1
                metrics["grand_total"]["matched"] += int(gt_ok)

                got_items = inv["items"]
                row_failures: list[str] = []
                if not inv_no_ok:
                    row_failures.append(f"invoice_number got={inv['invoice_number']} exp={lay.expected_invoice_number}")
                if not gt_ok:
                    row_failures.append(f"grand_total got={inv['grand_total']} exp={lay.expected_grand_total}")

                for idx, exp in enumerate(lay.expected_rows):
                    got = got_items[idx] if idx < len(got_items) else {}
                    p_ok = _str_eq(got.get("product_name"), exp.product_name)
                    b_ok = (got.get("batch_number") == exp.batch_number)
                    e_ok = (got.get("expiry_date") == exp.expiry_date)
                    q_ok = _dec_eq(got.get("quantity"), exp.quantity)
                    r_ok = _dec_eq(got.get("purchase_rate"), exp.purchase_rate)
                    a_ok = _dec_eq(got.get("line_amount"), exp.line_amount)
                    price_ok = r_ok and a_ok
                    full_ok = p_ok and b_ok and e_ok and q_ok and price_ok

                    for key, flag in (
                        ("product_name", p_ok),
                        ("batch_number", b_ok),
                        ("expiry_date", e_ok),
                        ("quantity", q_ok),
                        ("prices", price_ok),
                        ("complete_rows", full_ok),
                    ):
                        metrics[key]["total"] += 1
                        metrics[key]["matched"] += int(flag)

                    if not full_ok:
                        row_failures.append(
                            f"row[{idx+1}] p={p_ok}({got.get('product_name')}) "
                            f"b={b_ok}({got.get('batch_number')}) e={e_ok}({got.get('expiry_date')}) "
                            f"q={q_ok}({got.get('quantity')}) price={price_ok}({got.get('purchase_rate')}/{got.get('line_amount')})"
                        )

                per_layout.append(
                    {
                        "layout_id": lay.layout_id,
                        "description": lay.description,
                        "method": inv["processing_method"],
                        "duration_ms": inv["processing_duration_ms"],
                        "invoice_number_ok": inv_no_ok,
                        "grand_total_ok": gt_ok,
                        "rows_extracted": len(got_items),
                        "rows_expected": len(lay.expected_rows),
                        "failures": row_failures,
                    }
                )

        eng.dispose()
        config.settings.database_url = orig_db
        config.settings.upload_dir = orig_up
        config.settings.processed_dir = orig_pr
        config.settings.enable_ppstructure = orig_pp

    # Measure Prompt 8 Before vs After on custom-header supplier + selective recovery challenge cases
    before_after = _run_before_after_challenge()

    summary = {}
    for field_name, counts in metrics.items():
        pct = round(100.0 * counts["matched"] / max(counts["total"], 1), 2)
        summary[field_name] = {
            "matched": counts["matched"],
            "total": counts["total"],
            "accuracy_pct": pct,
        }

    report = {
        "layouts_evaluated": len(layouts),
        "before_after": before_after,
        "field_accuracy": summary,
        "per_layout": per_layout,
    }

    artifacts_dir = BACKEND_DIR / "tests" / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    (artifacts_dir / "parser_benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        "# PHARMA OCR — Pharmacy Invoice Intelligence Benchmark (11 Evaluation Layouts + Prompt 8 Before/After)",
        "",
        "Measured end-to-end through FastAPI `POST /api/invoices/upload?run_ocr=true` on 11 unseen synthetic layouts.",
        "",
        "## Prompt 8 Before vs. After (Adaptive Supplier Memory Challenge Suite)",
        "",
        f"- **Baseline (No Learned Supplier Template):** {before_after['baseline_accuracy_pct']}% field accuracy ({before_after['baseline_avg_ms']} ms avg)",
        f"- **After Adaptive Supplier Memory:** {before_after['adaptive_recovery_accuracy_pct']}% field accuracy ({before_after['adaptive_avg_ms']} ms avg)",
        f"- **Cases Evaluated:** {before_after['cases_evaluated']}",
        "",
        "## Field-Level Exact-Match Accuracy",
        "",
        "| Field | Matched / Total | Accuracy (%) |",
        "|---|---:|---:|",
    ]
    for k, v in summary.items():
        md_lines.append(f"| `{k}` | {v['matched']} / {v['total']} | {v['accuracy_pct']}% |")

    md_lines.extend(["", "## Per-Layout Results", "", "| Layout | Method | Rows | Header OK | Failures |", "|---|---|---:|---:|---|"])
    for item in per_layout:
        hdr_ok = "Yes" if (item["invoice_number_ok"] and item["grand_total_ok"]) else "No"
        fails = "; ".join(item["failures"]) if item["failures"] else "None"
        md_lines.append(
            f"| `{item['layout_id']}` ({item['description']}) | `{item['method']}` | {item['rows_extracted']}/{item['rows_expected']} | {hdr_ok} | {fails} |"
        )

    (REPO_ROOT / "PARSER_BENCHMARK.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report


def _run_before_after_challenge() -> dict:
    """Measure field accuracy before vs after adaptive supplier memory on custom-header invoices."""
    challenge_cases = [
        ("ZEN-CH-01", "OMEGA CARE LOGISTICS", "27AAACO9911K1Z3", "Rabeprazole 20mg Tab", "RBP202", "09/2027", "20", "45.00", "900.00", "1008.00"),
        ("ZEN-CH-02", "OMEGA CARE LOGISTICS", "27AAACO9911K1Z3", "Telmisartan 40mg Tab", "TLM404", "11/2027", "15", "60.00", "900.00", "1008.00"),
    ]

    def build_custom_pdf(inv_no, sup, gstin, prod, batch, exp, qty, rate, amt, total):
        def _draw(c):
            c.drawString(45, 790, sup)
            c.drawString(45, 772, f"GSTIN: {gstin}")
            c.drawString(370, 790, f"Invoice No: {inv_no}")
            c.drawString(370, 772, "Date: 04/12/2026")
            xs = [45, 220, 305, 385, 435, 485, 535]
            for x, h in zip(xs, ["SKUName", "ControlRef", "Expiry", "Units", "MRP", "BuyCost", "Amount"]):
                c.drawString(x, 725, h)
            for x, v in zip(xs, [prod, batch, exp, qty, "120.00", rate, amt]):
                c.drawString(x, 700, v)
            c.drawString(370, 645, f"Taxable Amount: {amt}")
            c.drawString(370, 625, f"Grand Total: {total}")
        return _pdf_from_draw(_draw)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp_path = Path(td)
        orig_db = config.settings.database_url
        orig_up = config.settings.upload_dir
        orig_pr = config.settings.processed_dir
        config.settings.database_url = f"sqlite:///{(tmp_path / 'challenge.db').as_posix()}"
        config.settings.upload_dir = tmp_path / "uploads"
        config.settings.processed_dir = tmp_path / "processed"
        config.settings.ensure_directories()
        eng = database._create_engine(config.settings.database_url)
        database.engine = eng
        database.SessionLocal.configure(bind=eng)
        database.init_db()

        base_hits = 0
        base_total = 0
        base_ms: list[int] = []
        adapt_hits = 0
        adapt_total = 0
        adapt_ms: list[int] = []

        try:
            with TestClient(app) as client:
                assert client.post(
                    "/api/auth/setup",
                    json={"username": "bench_admin2", "full_name": "Bench Admin", "password": "Password123"},
                ).status_code == 200
                # Before: upload without learned supplier template
                uploaded_before = []
                for idx, cc in enumerate(challenge_cases):
                    pdf_bytes = build_custom_pdf(*cc)
                    res = client.post("/api/invoices/upload?run_ocr=true", files={"file": (f"ch_{idx}.pdf", pdf_bytes, "application/pdf")}).json()
                    base_ms.append(int(res.get("processing_duration_ms") or 0))
                    it = res["items"][0] if res["items"] else {}
                    checks = [
                        _str_eq(it.get("product_name"), cc[3]),
                        it.get("batch_number") == cc[4],
                        it.get("expiry_date") == cc[5],
                        _dec_eq(it.get("quantity"), Decimal(cc[6])),
                        _dec_eq(it.get("purchase_rate"), Decimal(cc[7])),
                        _dec_eq(it.get("line_amount"), Decimal(cc[8])),
                    ]
                    base_hits += sum(int(x) for x in checks)
                    base_total += len(checks)
                    uploaded_before.append((res, cc))

                # Teach supplier memory explicitly on approved first invoice
                first_inv, first_cc = uploaded_before[0]
                client.put(
                    f"/api/invoices/{first_inv['id']}/draft",
                    json={
                        "invoice_number": first_cc[0],
                        "invoice_date": "2026-12-04",
                        "supplier_name_raw": first_cc[1],
                        "supplier_gstin_raw": first_cc[2],
                        "taxable_amount": first_cc[8],
                        "grand_total": first_cc[9],
                        "items": [
                            {
                                "row_index": 1,
                                "product_name": first_cc[3],
                                "batch_number": first_cc[4],
                                "expiry_date": first_cc[5],
                                "expiry_precision": "MONTH",
                                "quantity": first_cc[6],
                                "purchase_rate": first_cc[7],
                                "line_amount": first_cc[8],
                                "needs_review": False,
                            }
                        ],
                    },
                )
                client.post(
                    f"/api/invoices/{first_inv['id']}/approve",
                    json={
                        "learn_template": True,
                        "column_overrides": {
                            "skuname": "product_name",
                            "controlref": "batch_number",
                            "units": "quantity",
                            "buycost": "purchase_rate",
                        },
                    },
                )

                # After: re-upload unseen invoices from the learned supplier
                for idx, cc in enumerate(challenge_cases):
                    pdf_bytes = build_custom_pdf(f"AFTER-{idx}-{cc[0]}", *cc[1:])
                    res = client.post("/api/invoices/upload?run_ocr=true", files={"file": (f"af_{idx}.pdf", pdf_bytes, "application/pdf")}).json()
                    adapt_ms.append(int(res.get("processing_duration_ms") or 0))
                    it = res["items"][0] if res["items"] else {}
                    checks = [
                        _str_eq(it.get("product_name"), cc[3]),
                        it.get("batch_number") == cc[4],
                        it.get("expiry_date") == cc[5],
                        _dec_eq(it.get("quantity"), Decimal(cc[6])),
                        _dec_eq(it.get("purchase_rate"), Decimal(cc[7])),
                        _dec_eq(it.get("line_amount"), Decimal(cc[8])),
                    ]
                    adapt_hits += sum(int(x) for x in checks)
                    adapt_total += len(checks)
        finally:
            eng.dispose()
            config.settings.database_url = orig_db
            config.settings.upload_dir = orig_up
            config.settings.processed_dir = orig_pr

    return {
        "baseline_accuracy_pct": round(100.0 * base_hits / max(base_total, 1), 2),
        "adaptive_recovery_accuracy_pct": round(100.0 * adapt_hits / max(adapt_total, 1), 2),
        "baseline_avg_ms": int(round(sum(base_ms) / max(len(base_ms), 1))),
        "adaptive_avg_ms": int(round(sum(adapt_ms) / max(len(adapt_ms), 1))),
        "cases_evaluated": len(challenge_cases),
    }


if __name__ == "__main__":
    rep = run_parser_benchmark()
    print(json.dumps(rep["field_accuracy"], indent=2))
