from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Invoice
from app.schemas.invoice import ValidationWarning


TWO_PLACES = Decimal("0.01")


def _q(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES)


def validate_invoice(db: Session, invoice: Invoice) -> list[ValidationWarning]:
    """Validate mandatory header/line fields, duplicates, and Decimal financial reconciliation."""
    warnings: list[ValidationWarning] = []

    # Duplicate file hash check (excluding current invoice)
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

    # Duplicate supplier + invoice number check
    if invoice.invoice_number and invoice.supplier_name_raw:
        dup_inv = db.scalar(
            select(Invoice.id).where(
                Invoice.invoice_number == invoice.invoice_number,
                Invoice.supplier_name_raw == invoice.supplier_name_raw,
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

    line_sum = Decimal("0.00")
    for item in invoice.items:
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
        if item.quantity is None or item.quantity <= Decimal("0"):
            warnings.append(
                ValidationWarning(
                    code="INVALID_QUANTITY",
                    severity="error",
                    field="quantity",
                    row_index=item.row_index,
                    message=f"Row {item.row_index}: Quantity must be greater than zero.",
                )
            )
        if item.line_amount is not None:
            line_sum += Decimal(item.line_amount)

    # Check total reconciliation if taxable + taxes + grand_total exist
    if invoice.taxable_amount is not None and invoice.grand_total is not None:
        cgst = Decimal(invoice.cgst_amount or 0)
        sgst = Decimal(invoice.sgst_amount or 0)
        igst = Decimal(invoice.igst_amount or 0)
        disc = Decimal(invoice.discount_amount or 0)
        rnd = Decimal(invoice.round_off or 0)
        computed_total = _q(Decimal(invoice.taxable_amount) + cgst + sgst + igst - disc + rnd)
        if abs(computed_total - _q(Decimal(invoice.grand_total))) > Decimal("1.00"):
            warnings.append(
                ValidationWarning(
                    code="GRAND_TOTAL_MISMATCH",
                    severity="warning",
                    field="grand_total",
                    message=f"Computed total ({computed_total}) differs from grand total ({invoice.grand_total}).",
                )
            )

    return warnings
