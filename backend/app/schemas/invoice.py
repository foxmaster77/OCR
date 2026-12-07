from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    database_connected: bool
    storage_writable: bool = True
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
    learn_template: bool = False
    column_overrides: dict[str, str] | None = None


class DashboardStats(BaseModel):
    invoices_processed: int
    inventory_records: int
    pending_review: int
    expiry_alerts: int
    expiry_days: int = 90
    expiry_breakdown: dict[str, int] = Field(default_factory=dict)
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
    days_until_expiry: int | None = None
    expiry_alert_tier: str | None = None


class SupplierRead(BaseModel):
    id: int
    name: str
    gstin: str | None = None
    address: str | None = None
    phone: str | None = None
    invoice_count: int
    total_spend: Decimal


class SupplierTemplateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    supplier_id: int | None = None
    supplier_name: str
    gstin: str | None = None
    version: int
    is_active: bool
    date_order: str
    default_rate_type: str
    tax_inclusive_line_amount: bool
    column_overrides: dict[str, str] = Field(default_factory=dict)
    notes: str | None = None
    learned_from_invoice_id: int | None = None
    created_at: datetime
    updated_at: datetime


class LearnTemplateRequest(BaseModel):
    actor: str = "department_staff"
    date_order: str | None = None
    default_rate_type: str | None = None
    tax_inclusive_line_amount: bool | None = None
    column_overrides: dict[str, str] | None = None
    notes: str | None = None


class SupplierTemplateUpdate(BaseModel):
    date_order: str | None = None
    default_rate_type: str | None = None
    tax_inclusive_line_amount: bool | None = None
    column_overrides: dict[str, str] | None = None
    notes: str | None = None
    is_active: bool | None = None
    actor: str = "department_staff"


class ProductMasterCreate(BaseModel):
    canonical_name: str = Field(min_length=2, max_length=255)
    manufacturer: str | None = None
    hsn_code: str | None = None
    default_pack_size: str = ""
    strength: str | None = None
    dosage_form: str | None = None
    default_gst_percent: Decimal | None = None
    notes: str | None = None


class ProductMasterUpdate(BaseModel):
    canonical_name: str | None = None
    manufacturer: str | None = None
    hsn_code: str | None = None
    default_pack_size: str | None = None
    strength: str | None = None
    dosage_form: str | None = None
    default_gst_percent: Decimal | None = None
    notes: str | None = None


class ProductMasterRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    canonical_name: str
    manufacturer: str | None = None
    hsn_code: str | None = None
    default_pack_size: str
    strength: str | None = None
    dosage_form: str | None = None
    default_gst_percent: Decimal | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class ProductSuggestion(BaseModel):
    product: ProductMasterRead
    similarity: float
    match_reason: str


class BulkJobItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    status: str
    invoice_id: int | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class BulkJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    total_files: int
    processed_files: int
    failed_files: int
    cancel_requested: bool
    created_by: str
    created_at: datetime
    completed_at: datetime | None = None
    items: list[BulkJobItemRead] = Field(default_factory=list)


class RecoveryCandidate(BaseModel):
    target: str  # "header" | "item"
    row_index: int | None = None
    field: str
    page_number: int
    original_value: str | None = None
    original_confidence: float | None = None
    profile: str
    recovered_text: str | None = None
    recovered_confidence: float | None = None
    disagreement: bool = False


class SelectiveRecoveryResponse(BaseModel):
    invoice_id: int
    regions_inspected: int
    disagreements_found: int
    candidates: list[RecoveryCandidate] = Field(default_factory=list)


class SystemSafetyStatus(BaseModel):
    database_path: str
    database_size_bytes: int
    wal_mode: bool
    backup_count: int
    latest_backup_filename: str | None = None
    audit_log_count: int
    local_only_enforced: bool = True
    cors_origins: list[str]
    security_checklist: list[str]


class RestoreResponse(BaseModel):
    status: str
    pre_restore_backup: str | None = None
    invoices_count: int
    inventory_count: int
    audit_logs_count: int


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class AuthStatusResponse(BaseModel):
    setup_required: bool
    authenticated: bool
    user: UserRead | None = None


class SetupAdminRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    full_name: str = Field(min_length=2, max_length=128)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class AuthTokenResponse(BaseModel):
    user: UserRead
    access_token: str
    expires_at: datetime


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    full_name: str = Field(min_length=2, max_length=128)
    role: str
    password: str = Field(min_length=8, max_length=128)


class UserUpdateRequest(BaseModel):
    full_name: str | None = None
    role: str | None = None
    is_active: bool | None = None
    password: str | None = None


class SecurityEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    username: str | None = None
    role: str | None = None
    client_ip: str | None = None
    detail: str | None = None
    created_at: datetime
