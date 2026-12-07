export type InvoiceStatus = "DRAFT" | "NEEDS_REVIEW" | "APPROVED" | "REJECTED";
export type OcrMode = "rapid" | "adaptive" | "precision";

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
  expiry_days?: number;
  expiry_breakdown?: Record<string, number>;
  recent_invoices: InvoiceSummary[];
  status_breakdown: Record<string, number>;
  monthly_spend: Array<{ month: string; amount: number }>;
}

export interface HealthStatus {
  status: string;
  app_name: string;
  version: string;
  database_connected: boolean;
  storage_writable?: boolean;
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
  days_until_expiry?: number | null;
  expiry_alert_tier?: string | null;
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

export interface SupplierTemplateRecord {
  id: number;
  supplier_id: number | null;
  supplier_name: string;
  gstin: string | null;
  version: number;
  is_active: boolean;
  date_order: string;
  default_rate_type: string;
  tax_inclusive_line_amount: boolean;
  column_overrides: Record<string, string>;
  notes: string | null;
  learned_from_invoice_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface ProductMasterRecord {
  id: number;
  canonical_name: string;
  manufacturer: string | null;
  hsn_code: string | null;
  default_pack_size: string;
  strength: string | null;
  dosage_form: string | null;
  default_gst_percent: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProductSuggestion {
  product: ProductMasterRecord;
  similarity: number;
  match_reason: string;
}

export interface BulkJobItemRecord {
  id: number;
  filename: string;
  status: string;
  invoice_id: number | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface BulkJobRecord {
  id: number;
  status: string;
  total_files: number;
  processed_files: number;
  failed_files: number;
  cancel_requested: boolean;
  created_by: string;
  created_at: string;
  completed_at: string | null;
  items: BulkJobItemRecord[];
}

export interface RecoveryCandidate {
  target: "header" | "item";
  row_index: number | null;
  field: string;
  page_number: number;
  original_value: string | null;
  original_confidence: number | null;
  profile: string;
  recovered_text: string | null;
  recovered_confidence: number | null;
  disagreement: boolean;
}

export interface SelectiveRecoveryResponse {
  invoice_id: number;
  regions_inspected: number;
  disagreements_found: number;
  candidates: RecoveryCandidate[];
}

export interface SystemSafetyStatus {
  database_path: string;
  database_size_bytes: number;
  wal_mode: boolean;
  backup_count: number;
  latest_backup_filename: string | null;
  audit_log_count: number;
  local_only_enforced: boolean;
  cors_origins: string[];
  security_checklist: string[];
}

export interface RestoreResponse {
  status: string;
  pre_restore_backup: string | null;
  invoices_count: number;
  inventory_count: number;
  audit_logs_count: number;
}

export type UserRole = "ADMIN" | "OPERATOR" | "AUDITOR";

export interface UserRecord {
  id: number;
  username: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AuthStatusResponse {
  setup_required: boolean;
  authenticated: boolean;
  user: UserRecord | null;
}

export interface AuthTokenResponse {
  user: UserRecord;
  access_token: string;
  expires_at: string;
}

export interface SecurityEventRecord {
  id: number;
  event_type: string;
  username: string | null;
  role: string | null;
  client_ip: string | null;
  detail: string | null;
  created_at: string;
}

export interface RealWorldEvalReport {
  real_world_status: "PENDING_REAL_INVOICES" | "EVALUATED";
  dataset_dir: string;
  message?: string;
  held_out_samples: number;
  train_samples_skipped: number;
  avg_cer?: number | null;
  avg_wer?: number | null;
  field_exact_match_pct?: number;
  critical_field_accuracy_pct?: number;
  complete_row_accuracy_pct?: number;
  missing_field_rate_pct?: number;
  incorrect_field_rate_pct?: number;
  avg_duration_ms?: number;
}

export interface BenchmarkReport {
  status?: string;
  message?: string;
  layouts_evaluated?: number;
  pilot_performance?: {
    hardware: string;
    workload_note: string;
    rows: Array<{
      document: string;
      mode: string;
      samples: number;
      median_ms: number;
      fields_matched: number;
      fields_checked: number;
      rows_matched: number;
    }>;
  };
  before_after?: {
    baseline_accuracy_pct: number;
    adaptive_recovery_accuracy_pct: number;
    baseline_avg_ms: number;
    adaptive_avg_ms: number;
    cases_evaluated: number;
  };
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
