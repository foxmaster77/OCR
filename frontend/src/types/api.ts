export type InvoiceStatus = "DRAFT" | "NEEDS_REVIEW" | "APPROVED" | "REJECTED";

export interface ValidationWarning {
  code: string;
  severity: "error" | "warning" | "info";
  field: string | null;
  row_index: number | null;
  message: string;
}

export interface AuditLogEntry {
  id: number;
  action: string;
  field_path: string | null;
  old_value: string | null;
  new_value: string | null;
  actor: string;
  created_at: string;
}

export interface InvoiceItem {
  id: number;
  row_index: number;
  product_name: string | null;
  manufacturer: string | null;
  hsn_code: string | null;
  batch_number: string | null;
  mfg_date: string | null;
  expiry_date: string | null;
  expiry_precision: string | null;
  pack_size: string | null;
  quantity: string | null;
  free_quantity: string | null;
  mrp: string | null;
  purchase_rate: string | null;
  discount_percent: string | null;
  tax_percent: string | null;
  line_amount: string | null;
  confidence: number | null;
  needs_review: boolean;
  raw_row_text: string | null;
  evidence_json: string | null;
}

export interface InvoiceItemDraft {
  id?: number;
  row_index: number;
  product_name: string | null;
  manufacturer: string | null;
  hsn_code: string | null;
  batch_number: string | null;
  mfg_date: string | null;
  expiry_date: string | null;
  expiry_precision: string | null;
  pack_size: string | null;
  quantity: string | null;
  free_quantity: string | null;
  mrp: string | null;
  purchase_rate: string | null;
  discount_percent: string | null;
  tax_percent: string | null;
  line_amount: string | null;
  needs_review: boolean;
}

export interface InvoiceSummary {
  id: number;
  original_filename: string;
  status: InvoiceStatus;
  page_count: number;
  processing_method: string | null;
  processing_duration_ms: number | null;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name_raw: string | null;
  grand_total: string | null;
  created_at: string;
}

export interface InvoiceDetail extends InvoiceSummary {
  file_hash: string;
  mime_type: string;
  po_number: string | null;
  supplier_id: number | null;
  supplier_gstin_raw: string | null;
  supplier_address_raw: string | null;
  payment_details: string | null;
  taxable_amount: string | null;
  cgst_amount: string | null;
  sgst_amount: string | null;
  igst_amount: string | null;
  discount_amount: string | null;
  round_off: string | null;
  raw_ocr_json: string | null;
  validation_warnings_json: string | null;
  header_evidence_json: string | null;
  rejection_reason: string | null;
  updated_at: string;
  approved_at: string | null;
  items: InvoiceItem[];
  audit_logs: AuditLogEntry[];
  transactions_count: number;
}

export interface InvoiceDraftPayload {
  invoice_number: string | null;
  invoice_date: string | null;
  po_number: string | null;
  supplier_name_raw: string | null;
  supplier_gstin_raw: string | null;
  supplier_address_raw: string | null;
  payment_details: string | null;
  taxable_amount: string | null;
  cgst_amount: string | null;
  sgst_amount: string | null;
  igst_amount: string | null;
  discount_amount: string | null;
  round_off: string | null;
  grand_total: string | null;
  items: InvoiceItemDraft[];
  actor?: string;
}

export interface DashboardStats {
  invoices_processed: number;
  inventory_records: number;
  pending_review: number;
  expiry_alerts: number;
  recent_invoices: InvoiceSummary[];
  status_breakdown: Record<string, number>;
  monthly_spend: Array<{ month: string; amount: number }>;
}

export interface HealthStatus {
  status: string;
  app_name: string;
  version: string;
  database_connected: boolean;
  ocr_backend: string;
  ocr_warmed: boolean;
}

export interface InventoryItemRecord {
  id: number;
  product_name: string;
  manufacturer: string | null;
  hsn_code: string | null;
  batch_number: string;
  expiry_date: string | null;
  expiry_precision: string | null;
  pack_size: string;
  quantity_on_hand: string;
  free_quantity_on_hand: string;
  mrp: string | null;
  last_purchase_rate: string | null;
  supplier_id: number | null;
  updated_at: string;
}

export interface SupplierRecord {
  id: number;
  name: string;
  gstin: string | null;
  address: string | null;
  phone: string | null;
  invoice_count: number;
  total_spend: string;
}

export interface BenchmarkReport {
  status?: string;
  message?: string;
  layouts_evaluated?: number;
  field_accuracy?: Record<string, { matched: number; total: number; accuracy_pct: number }>;
  per_layout?: Array<{
    layout_id: string;
    description: string;
    method: string;
    duration_ms: number;
    invoice_number_ok: boolean;
    grand_total_ok: boolean;
    rows_extracted: number;
    rows_expected: number;
    failures: string[];
  }>;
}
