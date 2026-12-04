from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    database_connected: bool
    ocr_backend: str
    ocr_warmed: bool = False


class ValidationWarning(BaseModel):
    code: str
    severity: str  # "error" | "warning" | "info"
    field: str | None = None
    row_index: int | None = None
    message: str


class InvoiceItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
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
    needs_review: bool = True
    raw_row_text: str | None = None
    evidence_json: str | None = None


class InvoiceItemUpdate(BaseModel):
    id: int | None = None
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
    needs_review: bool = False


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    field_path: str | None = None
    old_value: str | None = None
    new_value: str | None = None
    actor: str
    created_at: datetime


class InvoiceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    original_filename: str
    status: str
    page_count: int
    processing_method: str | None = None
    processing_duration_ms: int | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name_raw: str | None = None
    grand_total: Decimal | None = None
    created_at: datetime


class InvoiceDetail(InvoiceSummary):
    file_hash: str
    mime_type: str
    po_number: str | None = None
    supplier_id: int | None = None
    supplier_gstin_raw: str | None = None
    supplier_address_raw: str | None = None
    payment_details: str | None = None
    taxable_amount: Decimal | None = None
    cgst_amount: Decimal | None = None
    sgst_amount: Decimal | None = None
    igst_amount: Decimal | None = None
    discount_amount: Decimal | None = None
    round_off: Decimal | None = None
    raw_ocr_json: str | None = None
    validation_warnings_json: str | None = None
    header_evidence_json: str | None = None
    rejection_reason: str | None = None
    updated_at: datetime
    approved_at: datetime | None = None
    items: list[InvoiceItemRead] = Field(default_factory=list)
    audit_logs: list[AuditLogRead] = Field(default_factory=list)
    transactions_count: int = 0


class InvoiceDraftUpdate(BaseModel):
    invoice_number: str | None = None
    invoice_date: date | None = None
    po_number: str | None = None
    supplier_name_raw: str | None = None
    supplier_gstin_raw: str | None = None
    supplier_address_raw: str | None = None
    payment_details: str | None = None
    taxable_amount: Decimal | None = None
    cgst_amount: Decimal | None = None
    sgst_amount: Decimal | None = None
    igst_amount: Decimal | None = None
    discount_amount: Decimal | None = None
    round_off: Decimal | None = None
    grand_total: Decimal | None = None
    items: list[InvoiceItemUpdate] = Field(default_factory=list)
    actor: str = "department_staff"


class RejectRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    actor: str = "department_staff"


class ApproveRequest(BaseModel):
    actor: str = "department_staff"


class DashboardStats(BaseModel):
    invoices_processed: int
    inventory_records: int
    pending_review: int
    expiry_alerts: int
    recent_invoices: list[InvoiceSummary]
    status_breakdown: dict[str, int]
    monthly_spend: list[dict[str, Any]]


class InventoryItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_name: str
    manufacturer: str | None = None
    hsn_code: str | None = None
    batch_number: str
    expiry_date: str | None = None
    expiry_precision: str | None = None
    pack_size: str
    quantity_on_hand: Decimal
    free_quantity_on_hand: Decimal
    mrp: Decimal | None = None
    last_purchase_rate: Decimal | None = None
    supplier_id: int | None = None
    updated_at: datetime


class SupplierRead(BaseModel):
    id: int
    name: str
    gstin: str | None = None
    address: str | None = None
    phone: str | None = None
    invoice_count: int
    total_spend: Decimal
