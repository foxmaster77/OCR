from datetime import datetime, timezone
from decimal import Decimal
import json
import threading

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.entities import (
    AuditLog,
    InventoryItem,
    InventoryTransaction,
    Invoice,
    InvoiceItem,
    InvoiceStatus,
    Supplier,
)
from app.schemas.invoice import InvoiceDraftUpdate
from app.services.supplier_memory import learn_template_from_invoice
from app.services.validator import validate_invoice

_APPROVAL_LOCK = threading.Lock()


class ApprovalError(ValueError):
    """Raised when an invoice cannot be approved or rejected."""


def _record_audit(
    db: Session,
    invoice_id: int,
    action: str,
    field_path: str | None = None,
    old_value: object = None,
    new_value: object = None,
    actor: str = "department_staff",
) -> None:
    db.add(
        AuditLog(
            invoice_id=invoice_id,
            action=action,
            field_path=field_path,
            old_value=None if old_value is None else str(old_value),
            new_value=None if new_value is None else str(new_value),
            actor=actor,
        )
    )


def save_invoice_draft(db: Session, invoice: Invoice, payload: InvoiceDraftUpdate) -> Invoice:
    if invoice.status == InvoiceStatus.APPROVED.value:
        raise ApprovalError("Approved invoices are locked and cannot be edited as drafts.")

    header_fields = [
        "invoice_number",
        "invoice_date",
        "po_number",
        "supplier_name_raw",
        "supplier_gstin_raw",
        "supplier_address_raw",
        "payment_details",
        "taxable_amount",
        "cgst_amount",
        "sgst_amount",
        "igst_amount",
        "discount_amount",
        "round_off",
        "grand_total",
    ]
    for field in header_fields:
        new_val = getattr(payload, field)
        old_val = getattr(invoice, field)
        if old_val != new_val:
            _record_audit(db, invoice.id, "EDIT_HEADER", field, old_val, new_val, payload.actor)
            setattr(invoice, field, new_val)

    # Replace items cleanly while preserving order
    invoice.items.clear()
    db.flush()
    for idx, item_in in enumerate(payload.items, start=1):
        invoice.items.append(
            InvoiceItem(
                invoice_id=invoice.id,
                row_index=item_in.row_index or idx,
                product_name=item_in.product_name,
                manufacturer=item_in.manufacturer,
                hsn_code=item_in.hsn_code,
                batch_number=item_in.batch_number,
                mfg_date=item_in.mfg_date,
                expiry_date=item_in.expiry_date,
                expiry_precision=item_in.expiry_precision,
                pack_size=item_in.pack_size,
                quantity=item_in.quantity,
                free_quantity=item_in.free_quantity,
                mrp=item_in.mrp,
                purchase_rate=item_in.purchase_rate,
                discount_percent=item_in.discount_percent,
                tax_percent=item_in.tax_percent,
                line_amount=item_in.line_amount,
                needs_review=item_in.needs_review,
            )
        )

    _record_audit(db, invoice.id, "SAVE_DRAFT", "items", None, f"{len(payload.items)} line items", payload.actor)
    if invoice.status == InvoiceStatus.REJECTED.value:
        invoice.status = InvoiceStatus.DRAFT.value

    db.flush()
    warnings = validate_invoice(db, invoice)
    invoice.validation_warnings_json = json.dumps([w.model_dump() for w in warnings])
    db.commit()
    db.refresh(invoice)
    return invoice


def _get_or_create_supplier(db: Session, invoice: Invoice) -> Supplier | None:
    if not invoice.supplier_name_raw:
        return None
    stmt = select(Supplier)
    if invoice.supplier_gstin_raw:
        supplier = db.scalar(stmt.where(Supplier.gstin == invoice.supplier_gstin_raw))
        if supplier:
            return supplier
    supplier = db.scalar(stmt.where(Supplier.name == invoice.supplier_name_raw))
    if supplier:
        return supplier
    supplier = Supplier(
        name=invoice.supplier_name_raw,
        gstin=invoice.supplier_gstin_raw,
        address=invoice.supplier_address_raw,
    )
    db.add(supplier)
    db.flush()
    return supplier


def approve_invoice(
    db: Session,
    invoice: Invoice,
    actor: str = "department_staff",
    learn_template: bool = False,
    column_overrides: dict[str, str] | None = None,
) -> Invoice:
    """Explicit, serialized, transactional, and idempotent invoice approval."""
    with _APPROVAL_LOCK:
        # Refresh latest committed state inside lock to defeat concurrent race conditions
        db.expire(invoice)
        invoice = db.get(Invoice, invoice.id) or invoice
        if invoice.status == InvoiceStatus.APPROVED.value:
            if learn_template:
                learn_template_from_invoice(db, invoice, actor=actor, explicit_overrides=column_overrides)
            return invoice
        if invoice.status == InvoiceStatus.REJECTED.value:
            raise ApprovalError("Rejected invoice must be moved back to draft before approval.")
        if not invoice.items:
            raise ApprovalError("Cannot approve an invoice without at least one verified line item.")

        warnings = validate_invoice(db, invoice)
        errors = [w for w in warnings if w.severity == "error"]
        if errors:
            raise ApprovalError(f"Cannot approve invoice with unresolved errors: {errors[0].message}")

        supplier = _get_or_create_supplier(db, invoice)
        if supplier:
            invoice.supplier_id = supplier.id

        for item in invoice.items:
            existing_tx = db.scalar(
                select(InventoryTransaction).where(
                    InventoryTransaction.invoice_id == invoice.id,
                    InventoryTransaction.invoice_item_id == item.id,
                )
            )
            if existing_tx is not None:
                continue

            pack_key = (item.pack_size or "").strip()
            inv_item = db.scalar(
                select(InventoryItem).where(
                    InventoryItem.product_name == item.product_name,
                    InventoryItem.batch_number == item.batch_number,
                    InventoryItem.pack_size == pack_key,
                )
            )
            qty_delta = Decimal(item.quantity or 0)
            free_delta = Decimal(item.free_quantity or 0)

            if inv_item is None:
                inv_item = InventoryItem(
                    product_name=item.product_name or "",
                    manufacturer=item.manufacturer,
                    hsn_code=item.hsn_code,
                    batch_number=item.batch_number or "",
                    expiry_date=item.expiry_date,
                    expiry_precision=item.expiry_precision,
                    pack_size=pack_key,
                    quantity_on_hand=qty_delta,
                    free_quantity_on_hand=free_delta,
                    mrp=item.mrp,
                    last_purchase_rate=item.purchase_rate,
                    supplier_id=invoice.supplier_id,
                )
                db.add(inv_item)
                db.flush()
            else:
                inv_item.quantity_on_hand = Decimal(inv_item.quantity_on_hand) + qty_delta
                inv_item.free_quantity_on_hand = Decimal(inv_item.free_quantity_on_hand) + free_delta
                if item.mrp is not None:
                    inv_item.mrp = item.mrp
                if item.purchase_rate is not None:
                    inv_item.last_purchase_rate = item.purchase_rate
                if invoice.supplier_id is not None:
                    inv_item.supplier_id = invoice.supplier_id

            db.add(
                InventoryTransaction(
                    invoice_id=invoice.id,
                    invoice_item_id=item.id,
                    inventory_item_id=inv_item.id,
                    transaction_type="PURCHASE_IN",
                    quantity_delta=qty_delta,
                    free_quantity_delta=free_delta,
                    unit_rate=item.purchase_rate,
                )
            )
            item.needs_review = False

        old_status = invoice.status
        invoice.status = InvoiceStatus.APPROVED.value
        invoice.approved_at = datetime.now(timezone.utc)
        invoice.validation_warnings_json = json.dumps([w.model_dump() for w in warnings])
        _record_audit(db, invoice.id, "APPROVE_INVOICE", "status", old_status, invoice.status, actor)

        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ApprovalError("Concurrent inventory transaction conflict; changes rolled back safely.") from exc
        db.refresh(invoice)
        if learn_template:
            learn_template_from_invoice(db, invoice, actor=actor, explicit_overrides=column_overrides)
            db.refresh(invoice)
        return invoice


def reject_invoice(db: Session, invoice: Invoice, reason: str, actor: str = "department_staff") -> Invoice:
    if invoice.status == InvoiceStatus.APPROVED.value:
        raise ApprovalError("Cannot reject an already approved invoice.")
    old_status = invoice.status
    invoice.status = InvoiceStatus.REJECTED.value
    invoice.rejection_reason = reason
    _record_audit(db, invoice.id, "REJECT_INVOICE", "status", old_status, f"REJECTED: {reason}", actor)
    db.commit()
    db.refresh(invoice)
    return invoice
