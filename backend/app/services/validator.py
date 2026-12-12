import calendar
from datetime import date, datetime
from decimal import Decimal
import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Invoice, InvoiceStatus
from app.schemas.invoice import ValidationWarning


TWO_PLACES = Decimal("0.01")
HUNDRED = Decimal("100")


def _q(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES)


def _safe_json(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def parse_expiry_to_date(expiry_str: str | None, precision: str | None = None) -> date | None:
    """Resolve expiry string to concrete comparison date using exact month-end for MONTH precision."""
    if not expiry_str:
        return None
    s = expiry_str.strip()
    try:
        if precision == "MONTH" or (len(s) == 7 and "/" in s):
            mm, yyyy = s.split("/")
            month = int(mm)
            year = int(yyyy)
            if not (1 <= month <= 12):
                return None
            last_day = calendar.monthrange(year, month)[1]
            return date(year, month, last_day)
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None


def classify_expiry(
    expiry_str: str | None,
    precision: str | None = None,
    today: date | None = None,
) -> tuple[date | None, int | None, str | None]:
    """Classify inventory/item expiry into tiered alerts (EXPIRED, CRITICAL_30, WARNING_60, WATCH_90, OK)."""
    exp_dt = parse_expiry_to_date(expiry_str, precision)
    if exp_dt is None:
        return None, None, None
    ref = today or date.today()
    days_left = (exp_dt - ref).days
    if days_left < 0:
        tier = "EXPIRED"
    elif days_left <= 30:
        tier = "CRITICAL_30"
    elif days_left <= 60:
        tier = "WARNING_60"
    elif days_left <= 90:
        tier = "WATCH_90"
    else:
        tier = "OK"
    return exp_dt, days_left, tier


def _parse_expiry_to_date(expiry_str: str | None, precision: str | None) -> date | None:
    return parse_expiry_to_date(expiry_str, precision)


def validate_invoice(db: Session, invoice: Invoice) -> list[ValidationWarning]:
    """
    Validate mandatory fields, duplicate invoices, batch character ambiguity,
    expiry safety, and Decimal financial reconciliation without altering source values.
    """
    warnings: list[ValidationWarning] = []
    header_ev = _safe_json(invoice.header_evidence_json)

    # 1. Duplicate file hash check
    dup_hash = db.scalar(
        select(Invoice.id).where(Invoice.file_hash == invoice.file_hash, Invoice.id != invoice.id)
    )
    if dup_hash is not None:
        warnings.append(
            ValidationWarning(
                code="DUPLICATE_FILE_HASH",
                severity="warning",
                message=f"Identical file hash already exists in invoice #{dup_hash}.",
            )
        )

    # 2. Duplicate supplier + invoice number check (ignore REJECTED invoices)
    if invoice.invoice_number and invoice.supplier_name_raw:
        dup_inv = db.scalar(
            select(Invoice.id).where(
                Invoice.invoice_number == invoice.invoice_number,
                Invoice.supplier_name_raw == invoice.supplier_name_raw,
                Invoice.status != InvoiceStatus.REJECTED.value,
                Invoice.id != invoice.id,
            )
        )
        if dup_inv is not None:
            warnings.append(
                ValidationWarning(
                    code="DUPLICATE_INVOICE_NUMBER",
                    severity="error",
                    field="invoice_number",
                    message=f"Invoice '{invoice.invoice_number}' for this supplier already exists (#{dup_inv}).",
                )
            )

    # 3. Header mandatory fields
    if not invoice.invoice_number:
        warnings.append(
            ValidationWarning(
                code="MISSING_INVOICE_NUMBER",
                severity="error",
                field="invoice_number",
                message="Invoice number is missing and requires manual verification.",
            )
        )

    if not invoice.invoice_date:
        warnings.append(
            ValidationWarning(
                code="MISSING_INVOICE_DATE",
                severity="warning",
                field="invoice_date",
                message="Invoice date is missing.",
            )
        )
    elif header_ev.get("invoice_date", {}).get("ambiguous_date"):
        warnings.append(
            ValidationWarning(
                code="AMBIGUOUS_INVOICE_DATE",
                severity="info",
                field="invoice_date",
                message="Invoice date format could match DD/MM or MM/DD; verify against original.",
            )
        )

    if not invoice.supplier_name_raw:
        warnings.append(
            ValidationWarning(
                code="MISSING_SUPPLIER_NAME",
                severity="error",
                field="supplier_name_raw",
                message="Supplier name is missing.",
            )
        )

    if invoice.grand_total is None:
        warnings.append(
            ValidationWarning(
                code="MISSING_GRAND_TOTAL",
                severity="error",
                field="grand_total",
                message="Grand total is missing.",
            )
        )

    if not invoice.items:
        warnings.append(
            ValidationWarning(
                code="NO_LINE_ITEMS",
                severity="warning",
                message="No product line items extracted yet; add or verify items before approval.",
            )
        )

    # 4. Per-row validation, batch ambiguity, expiry, and Decimal line math
    today = date.today()
    line_sum = Decimal("0.00")
    any_line_amount = False

    for item in invoice.items:
        ev = _safe_json(item.evidence_json)
        conf_info = ev.get("confidence_breakdown", {})

        if not item.product_name:
            warnings.append(
                ValidationWarning(
                    code="MISSING_PRODUCT_NAME",
                    severity="error",
                    field="product_name",
                    row_index=item.row_index,
                    message=f"Row {item.row_index}: Product name is missing.",
                )
            )

        if not item.batch_number:
            warnings.append(
                ValidationWarning(
                    code="MISSING_BATCH_NUMBER",
                    severity="error",
                    field="batch_number",
                    row_index=item.row_index,
                    message=f"Row {item.row_index}: Batch number is missing.",
                )
            )
        else:
            ambig_chars = conf_info.get("ambiguous_batch_chars") or []
            ocr_conf = conf_info.get("ocr_confidence")
            if ambig_chars and (ocr_conf is None or ocr_conf < 0.96):
                warnings.append(
                    ValidationWarning(
                        code="AMBIGUOUS_BATCH_CHARS",
                        severity="warning",
                        field="batch_number",
                        row_index=item.row_index,
                        message=(
                            f"Row {item.row_index}: Batch '{item.batch_number}' contains lookalike characters "
                            f"({', '.join(ambig_chars)}); confirm visually against original."
                        ),
                    )
                )

        if not item.expiry_date:
            warnings.append(
                ValidationWarning(
                    code="MISSING_EXPIRY_DATE",
                    severity="warning",
                    field="expiry_date",
                    row_index=item.row_index,
                    message=f"Row {item.row_index}: Expiry date is missing.",
                )
            )
        else:
            exp_dt = _parse_expiry_to_date(item.expiry_date, item.expiry_precision)
            if exp_dt is None:
                warnings.append(
                    ValidationWarning(
                        code="INVALID_EXPIRY_DATE",
                        severity="warning",
                        field="expiry_date",
                        row_index=item.row_index,
                        message=f"Row {item.row_index}: Expiry '{item.expiry_date}' could not be validated.",
                    )
                )
            elif exp_dt < today:
                warnings.append(
                    ValidationWarning(
                        code="EXPIRED_STOCK",
                        severity="warning",
                        field="expiry_date",
                        row_index=item.row_index,
                        message=f"Row {item.row_index}: Product batch '{item.batch_number or ''}' appears expired ({item.expiry_date}).",
                    )
                )
            elif (exp_dt - today).days <= 90:
                warnings.append(
                    ValidationWarning(
                        code="NEAR_EXPIRY",
                        severity="info",
                        field="expiry_date",
                        row_index=item.row_index,
                        message=f"Row {item.row_index}: Product expires within 90 days ({item.expiry_date}).",
                    )
                )

        if item.quantity is None or Decimal(item.quantity) <= Decimal("0"):
            warnings.append(
                ValidationWarning(
                    code="INVALID_QUANTITY",
                    severity="error",
                    field="quantity",
                    row_index=item.row_index,
                    message=f"Row {item.row_index}: Quantity must be greater than zero.",
                )
            )

        if item.mrp is not None and item.purchase_rate is not None and Decimal(item.purchase_rate) > Decimal(item.mrp):
            warnings.append(
                ValidationWarning(
                    code="RATE_EXCEEDS_MRP",
                    severity="warning",
                    field="purchase_rate",
                    row_index=item.row_index,
                    message=f"Row {item.row_index}: Purchase rate ({item.purchase_rate}) exceeds MRP ({item.mrp}).",
                )
            )

        if item.quantity is not None and item.purchase_rate is not None and item.line_amount is not None:
            qty = Decimal(item.quantity)
            rate = Decimal(item.purchase_rate)
            disc_pct = Decimal(item.discount_percent or 0)
            tax_pct = Decimal(item.tax_percent or 0)
            gross = qty * rate
            after_disc = _q(gross * (Decimal("1") - disc_pct / HUNDRED))
            with_tax = _q(after_disc * (Decimal("1") + tax_pct / HUNDRED))
            actual_line = _q(Decimal(item.line_amount))
            if abs(actual_line - after_disc) > Decimal("1.00") and abs(actual_line - with_tax) > Decimal("1.00"):
                warnings.append(
                    ValidationWarning(
                        code="LINE_AMOUNT_MISMATCH",
                        severity="warning",
                        field="line_amount",
                        row_index=item.row_index,
                        message=(
                            f"Row {item.row_index}: Line amount ({actual_line}) does not reconcile with "
                            f"qty*rate ({after_disc} pre-tax / {with_tax} post-tax)."
                        ),
                    )
                )

        if item.line_amount is not None:
            any_line_amount = True
            line_sum += Decimal(item.line_amount)

    # 5. Invoice subtotal and grand-total Decimal reconciliation
    if any_line_amount and invoice.taxable_amount is not None:
        line_sum_q = _q(line_sum)
        taxable_q = _q(Decimal(invoice.taxable_amount))
        if abs(line_sum_q - taxable_q) > Decimal("2.00"):
            warnings.append(
                ValidationWarning(
                    code="SUBTOTAL_MISMATCH",
                    severity="warning",
                    field="taxable_amount",
                    message=f"Sum of line amounts ({line_sum_q}) differs from taxable amount ({taxable_q}).",
                )
            )

    if invoice.taxable_amount is not None and invoice.grand_total is not None:
        cgst = Decimal(invoice.cgst_amount or 0)
        sgst = Decimal(invoice.sgst_amount or 0)
        igst = Decimal(invoice.igst_amount or 0)
        disc = Decimal(invoice.discount_amount or 0)
        rnd = Decimal(invoice.round_off or 0)
        # An explicitly labelled taxable value is already net of discount.
        # Preserve the existing calculation for a generic subtotal.
        try:
            evidence = json.loads(invoice.header_evidence_json or "{}")
        except (ValueError, TypeError):
            evidence = {}
        taxable = evidence.get("taxable_amount") if isinstance(evidence, dict) else None
        if isinstance(taxable, dict) and re.search(r"\btaxable\s*(?:amount|value)\b", str(taxable.get("raw_value")), re.I):
            disc = Decimal(0)
        computed_total = _q(Decimal(invoice.taxable_amount) + cgst + sgst + igst - disc + rnd)
        grand_q = _q(Decimal(invoice.grand_total))
        if abs(computed_total - grand_q) > Decimal("1.00"):
            warnings.append(
                ValidationWarning(
                    code="GRAND_TOTAL_MISMATCH",
                    severity="warning",
                    field="grand_total",
                    message=f"Computed total ({computed_total}) differs from grand total ({grand_q}).",
                )
            )

    return warnings
