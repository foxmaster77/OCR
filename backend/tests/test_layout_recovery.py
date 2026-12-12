from decimal import Decimal
from app.services.invoice_parser import parse_pharmacy_invoice
from app.services.ocr_engine import DocumentOcrOutput, PageOcrResult, OcrBlock


def parse(*lines):
    blocks = [OcrBlock(text, [x, y*25, x+len(text)*6, y*25+14], .97)
              for y, line in enumerate(lines) for x, text in line if text]
    return parse_pharmacy_invoice(DocumentOcrOutput([PageOcrResult(1, 1000, 1500, "", blocks)], "fixture", 0))


def test_seller_and_payable():
    result = parse([(10, "Sold By"), (550, "Patient Name: Example")],
                   [(10, "Example Healthcare Limited")], [(20, "PAYABLE AMOUNT:"), (700, "4,387.00")],
                   [(20, "Net Amt. 20.00")])
    assert result.supplier_name == "Example Healthcare Limited"
    assert result.grand_total == 4387
    assert result.invoice_number is None and result.invoice_date is None


def test_distributor():
    result = parse([(10, "GST-10ABCDE1234Z1Z2"), (400, "GST INVOICE")],
                   [(400, "Example Medicos")], [(750, "Inv.No"), (850, "4034")],
                   [(750, "Date: 17/11/26")], [(30, "NET AMT."), (800, "12266.00")])
    assert result.invoice_number == "4034"
    assert result.invoice_date.isoformat() == "2026-11-17"
    assert result.supplier_name == "Example Medicos"
    assert result.grand_total == 12266


def test_split_header_and_adjacent_cells():
    result = parse([(10, "Example Pharmacy")],
        [(10, "Product"), (200, "Batch"), (300, "Exp."), (340, "Qty"), (470, "GST"), (570, "Total")],
        [(200, "No."), (300, "Date"), (470, "Rate"), (570, "Amt.")],
        [(10, "Sample"), (200, "PO1180"), (300, "02/27"), (335, "3"), (470, "5"), (570, "31.50")],
        [(10, "Billing notes")])
    assert result.po_number is None
    row, = result.items
    assert row.product_name == "Sample" and row.batch_number == "PO1180"
    assert row.expiry_date == "02/2027" and row.quantity == 3
    assert row.tax_percent == 5 and row.purchase_rate is None
    assert row.line_amount == Decimal("31.50")


def test_net_taxable_line():
    result = parse([(10, "Product"), (200, "Batch"), (300, "Expiry"), (450, "Qty"), (600, "Taxable")],
                   [(10, "Sample"), (200, "AB8"), (300, "02 / 27"), (450, "1"), (600, "12.50")])
    assert result.items[0].line_amount == Decimal("12.50")
    assert result.items[0].expiry_date == "02/2027"
    assert result.items[0].tax_percent is None


def test_private_read_only_replay(tmp_path):
    import json
    import sqlite3
    from replay_ocr import compare
    path = tmp_path / "fixture.db"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE invoices(id,raw_ocr_json,invoice_number,invoice_date,grand_total,supplier_name_raw);
        CREATE TABLE invoice_items(invoice_id,expiry_date,batch_number);
    """)
    page = dict(page_number=1, width=800, height=900,
                blocks=[dict(text="Inv.No PRIVATE42", bbox=[10, 10, 200, 30], confidence=.99)])
    db.execute("INSERT INTO invoices VALUES(2,?,NULL,NULL,NULL,NULL)", (json.dumps({"pages":[page]}),))
    db.commit()
    db.close()
    before = path.read_bytes()
    result = compare(path, 2)
    assert result["stored"][0] == 0 and result["replay"][0] == 1
    assert "PRIVATE42" not in str(result)
    assert path.read_bytes() == before
