from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.models.entities import Invoice, InvoiceItem, InvoiceStatus
from app.services.validator import validate_invoice


def _setup_db(tmp_path: Path, monkeypatch):
    test_db = tmp_path / "test_val.db"
    monkeypatch.setattr(config.settings, "database_url", f"sqlite:///{test_db.as_posix()}")
    new_engine = database._create_engine(config.settings.database_url)
    monkeypatch.setattr(database, "engine", new_engine)
    database.SessionLocal.configure(bind=new_engine)
    database.init_db()
    return database.SessionLocal()


def test_decimal_reconciliation_and_expiry_warnings(tmp_path: Path, monkeypatch):
    db = _setup_db(tmp_path, monkeypatch)
    try:
        last_month = (date.today().replace(day=1) - timedelta(days=5)).strftime("%m/%Y")
        inv = Invoice(
            file_hash="abc123",
            original_filename="mismatch.pdf",
            file_path="mismatch.pdf",
            mime_type="application/pdf",
            status=InvoiceStatus.NEEDS_REVIEW.value,
            invoice_number="INV-FIN-01",
            invoice_date=date.today(),
            supplier_name_raw="Test Pharma",
            taxable_amount=Decimal("1000.00"),
            cgst_amount=Decimal("60.00"),
            sgst_amount=Decimal("60.00"),
            grand_total=Decimal("1500.00"),  # Intentional mismatch (1120 vs 1500)
        )
        inv.items.append(
            InvoiceItem(
                row_index=1,
                product_name="Expired Drug",
                batch_number="B1",
                expiry_date=last_month,
                expiry_precision="MONTH",
                quantity=Decimal("10"),
                mrp=Decimal("80.00"),
                purchase_rate=Decimal("100.00"),  # Exceeds MRP
                discount_percent=Decimal("0"),
                tax_percent=Decimal("12"),
                line_amount=Decimal("500.00"),  # Does not match 10*100=1000 or 1120
            )
        )
        db.add(inv)
        db.commit()

        warnings = validate_invoice(db, inv)
        codes = {w.code for w in warnings}
        assert "EXPIRED_STOCK" in codes
        assert "RATE_EXCEEDS_MRP" in codes
        assert "LINE_AMOUNT_MISMATCH" in codes
        assert "SUBTOTAL_MISMATCH" in codes
        assert "GRAND_TOTAL_MISMATCH" in codes
        # Source values must never be mutated
        assert inv.grand_total == Decimal("1500.00")
        assert inv.items[0].line_amount == Decimal("500.00")
    finally:
        db.close()
        database.engine.dispose()


def test_duplicate_invoice_detection(tmp_path: Path, monkeypatch):
    db = _setup_db(tmp_path, monkeypatch)
    try:
        inv1 = Invoice(
            file_hash="same_hash",
            original_filename="inv1.pdf",
            file_path="inv1.pdf",
            mime_type="application/pdf",
            invoice_number="DUP-001",
            supplier_name_raw="Apex Pharma",
            grand_total=Decimal("500.00"),
        )
        inv2 = Invoice(
            file_hash="same_hash",
            original_filename="inv2.pdf",
            file_path="inv2.pdf",
            mime_type="application/pdf",
            invoice_number="DUP-001",
            supplier_name_raw="Apex Pharma",
            grand_total=Decimal("500.00"),
        )
        db.add_all([inv1, inv2])
        db.commit()

        warnings = validate_invoice(db, inv2)
        codes = {w.code for w in warnings}
        assert "DUPLICATE_FILE_HASH" in codes
        assert "DUPLICATE_INVOICE_NUMBER" in codes
    finally:
        db.close()
        database.engine.dispose()


def test_discount_already_deducted(tmp_path, monkeypatch):
    db = _setup_db(tmp_path, monkeypatch)
    try:
        inv = Invoice(file_hash="fixture", original_filename="f.pdf", file_path="f.pdf",
                      mime_type="application/pdf", taxable_amount=Decimal("2802.55"),
                      cgst_amount=Decimal("124.73"), sgst_amount=Decimal("124.73"),
                      discount_amount=Decimal("224.75"), round_off=Decimal("-0.01"),
                      grand_total=Decimal("3052.00"))
        inv.header_evidence_json = json.dumps({"taxable_amount": {"raw_value": "Taxable value 2802.55"}})
        assert "GRAND_TOTAL_MISMATCH" not in {w.code for w in validate_invoice(db, inv)}
        inv.grand_total = Decimal("2827.25")
        assert "GRAND_TOTAL_MISMATCH" in {w.code for w in validate_invoice(db, inv)}
    finally:
        db.close()
        database.engine.dispose()
