from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from app.services.ocr_engine import DocumentOcrOutput


@dataclass
class ParsedInvoiceItem:
    row_index: int
    product_name: str | None = None
    manufacturer: str | None = None
    hsn_code: str | None = None
    batch_number: str | None = None
    mfg_date: str | None = None
    expiry_date: str | None = None
    expiry_precision: str | None = None
    pack_size: str | None = None
    quantity: Decimal | None = None
    free_quantity: Decimal | None = None
    mrp: Decimal | None = None
    purchase_rate: Decimal | None = None
    discount_percent: Decimal | None = None
    tax_percent: Decimal | None = None
    line_amount: Decimal | None = None
    confidence: float | None = None
    raw_row_text: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedInvoiceData:
    invoice_number: str | None = None
    invoice_date: date | None = None
    po_number: str | None = None
    supplier_name: str | None = None
    supplier_gstin: str | None = None
    supplier_address: str | None = None
    payment_details: str | None = None
    taxable_amount: Decimal | None = None
    cgst_amount: Decimal | None = None
    sgst_amount: Decimal | None = None
    igst_amount: Decimal | None = None
    discount_amount: Decimal | None = None
    round_off: Decimal | None = None
    grand_total: Decimal | None = None
    items: list[ParsedInvoiceItem] = field(default_factory=list)
    header_evidence: dict[str, Any] = field(default_factory=dict)


def parse_pharmacy_invoice(ocr_output: DocumentOcrOutput) -> ParsedInvoiceData:
    """
    Foundation parser interface.
    Returns empty/null structured fields with preserved raw OCR output until
    the full domain parser (Milestone 3) extracts verified header/table fields.
    Never fabricates missing fields.
    """
    return ParsedInvoiceData(items=[])
