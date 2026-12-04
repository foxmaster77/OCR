from decimal import Decimal
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import AuditLog, Invoice, InvoiceStatus, SupplierTemplateModel
from app.services.invoice_parser import SupplierTemplate, _classify_header_column


class SupplierMemoryError(ValueError):
    """Raised when attempting an invalid supplier template learning or edit operation."""


def _parse_overrides(raw_json: str | None) -> dict[str, str]:
    if not raw_json:
        return {}
    try:
        data = json.loads(raw_json)
        if isinstance(data, dict):
            return {str(k).strip().lower(): str(v).strip() for k, v in data.items() if str(k).strip() and str(v).strip()}
    except Exception:
        pass
    return {}


def get_active_supplier_templates(db: Session) -> list[SupplierTemplate]:
    """Load active learned supplier templates ordered most-recent-first for invoice parsing."""
    rows = db.scalars(
        select(SupplierTemplateModel)
        .where(SupplierTemplateModel.is_active.is_(True))
        .order_by(SupplierTemplateModel.version.desc(), SupplierTemplateModel.id.desc())
    ).all()

    out: list[SupplierTemplate] = []
    for row in rows:
        out.append(
            SupplierTemplate(
                template_id=f"learned_v{row.version}_s{row.id}",
                name_keywords=(row.supplier_name,) if row.supplier_name else (),
                gstin_prefixes=(row.gstin,) if row.gstin else (),
                date_order=row.date_order or "DMY",
                tax_inclusive_line_amount=bool(row.tax_inclusive_line_amount),
                default_rate_type=row.default_rate_type or "RATE",
                column_overrides=_parse_overrides(row.column_overrides_json),
            )
        )
    return out


def _norm_compare(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, Decimal):
        return f"{val.normalize():f}".lower()
    return " ".join(str(val).strip().lower().split())


def infer_column_overrides_from_approved_invoice(invoice: Invoice) -> dict[str, str]:
    """
    Compare raw OCR table headers against human-approved invoice items to infer
    supplier-specific column aliases for non-standard headers (e.g. 'SKU Title' -> 'product_name').
    """
    if not invoice.raw_ocr_json or not invoice.items:
        return {}
    try:
        ocr_payload = json.loads(invoice.raw_ocr_json)
    except Exception:
        return {}

    pages = ocr_payload.get("pages") or []
    candidate_fields = (
        "product_name",
        "batch_number",
        "expiry_date",
        "hsn_code",
        "manufacturer",
        "pack_size",
        "quantity",
        "free_quantity",
        "mrp",
        "purchase_rate",
        "discount_percent",
        "tax_percent",
        "line_amount",
    )

    inferred: dict[str, str] = {}
    for page in pages:
        for table in page.get("tables") or []:
            if not table or len(table) < 2:
                continue
            headers = [str(h or "").strip() for h in table[0]]
            body_rows = table[1:]
            for col_idx, raw_hdr in enumerate(headers):
                if not raw_hdr:
                    continue
                canonical, _ = _classify_header_column(raw_hdr, None)
                if canonical is not None:
                    continue  # Already covered by standard pharmacy aliases

                col_vals = [
                    _norm_compare(r[col_idx]) for r in body_rows if col_idx < len(r) and _norm_compare(r[col_idx])
                ]
                if not col_vals:
                    continue

                # Score how well this unmapped column matches verified approved item fields
                best_field: str | None = None
                best_hits = 0
                for fname in candidate_fields:
                    approved_vals = {
                        _norm_compare(getattr(it, fname, None))
                        for it in invoice.items
                        if getattr(it, fname, None) is not None
                    }
                    if not approved_vals:
                        continue
                    hits = sum(1 for cv in col_vals if cv in approved_vals)
                    if hits > best_hits:
                        best_hits = hits
                        best_field = fname

                if best_field and best_hits >= 1:
                    inferred[raw_hdr.lower()] = best_field

    return inferred


def learn_template_from_invoice(
    db: Session,
    invoice: Invoice,
    actor: str = "department_staff",
    explicit_overrides: dict[str, str] | None = None,
    date_order: str | None = None,
    default_rate_type: str | None = None,
    tax_inclusive_line_amount: bool | None = None,
    notes: str | None = None,
) -> SupplierTemplateModel:
    """
    Create a new versioned SupplierTemplateModel strictly from an explicitly APPROVED invoice.
    Never learns from unverified, draft, or rejected invoices.
    """
    if invoice.status != InvoiceStatus.APPROVED.value:
        raise SupplierMemoryError("Supplier memory can only learn from explicitly APPROVED invoices.")
    if not invoice.supplier_name_raw and not invoice.supplier_gstin_raw:
        raise SupplierMemoryError("Cannot create supplier template without supplier name or GSTIN.")

    supplier_name = (invoice.supplier_name_raw or invoice.supplier_gstin_raw or "").strip()
    gstin = invoice.supplier_gstin_raw.strip().upper() if invoice.supplier_gstin_raw else None

    existing_stmt = select(SupplierTemplateModel)
    if gstin:
        existing_rows = db.scalars(existing_stmt.where(SupplierTemplateModel.gstin == gstin)).all()
    else:
        existing_rows = db.scalars(existing_stmt.where(SupplierTemplateModel.supplier_name == supplier_name)).all()

    prev_active = next((r for r in existing_rows if r.is_active), None)
    next_version = max((r.version for r in existing_rows), default=0) + 1

    merged_overrides = _parse_overrides(prev_active.column_overrides_json if prev_active else "{}")
    merged_overrides.update(infer_column_overrides_from_approved_invoice(invoice))
    if explicit_overrides:
        for k, v in explicit_overrides.items():
            if str(k).strip() and str(v).strip():
                merged_overrides[str(k).strip().lower()] = str(v).strip()

    for old_row in existing_rows:
        old_row.is_active = False

    new_tpl = SupplierTemplateModel(
        supplier_id=invoice.supplier_id,
        supplier_name=supplier_name,
        gstin=gstin,
        version=next_version,
        is_active=True,
        date_order=(date_order or (prev_active.date_order if prev_active else "DMY")).upper(),
        default_rate_type=(default_rate_type or (prev_active.default_rate_type if prev_active else "RATE")).upper(),
        tax_inclusive_line_amount=(
            tax_inclusive_line_amount
            if tax_inclusive_line_amount is not None
            else (prev_active.tax_inclusive_line_amount if prev_active else False)
        ),
        column_overrides_json=json.dumps(merged_overrides, sort_keys=True),
        notes=notes or (prev_active.notes if prev_active else f"Learned from approved invoice #{invoice.id}"),
        learned_from_invoice_id=invoice.id,
    )
    db.add(new_tpl)
    db.flush()

    db.add(
        AuditLog(
            invoice_id=invoice.id,
            action="LEARN_SUPPLIER_TEMPLATE",
            field_path="supplier_template",
            old_value=f"v{prev_active.version}" if prev_active else None,
            new_value=f"v{new_tpl.version} ({len(merged_overrides)} overrides)",
            actor=actor,
        )
    )
    db.commit()
    db.refresh(new_tpl)
    return new_tpl


def reset_supplier_template(db: Session, template_id: int) -> SupplierTemplateModel:
    """Deactivate a learned supplier template so future invoices revert to default heuristics."""
    tpl = db.get(SupplierTemplateModel, template_id)
    if tpl is None:
        raise SupplierMemoryError("Supplier template not found.")
    tpl.is_active = False
    db.commit()
    db.refresh(tpl)
    return tpl
