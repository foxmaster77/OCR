import type {
  AuthStatusResponse,
  AuthTokenResponse,
  BenchmarkReport,
  BulkJobRecord,
  DashboardStats,
  HealthStatus,
  InventoryItemRecord,
  InvoiceDetail,
  InvoiceDraftPayload,
  InvoiceSummary,
  OcrMode,
  ProductMasterRecord,
  ProductSuggestion,
  RealWorldEvalReport,
  RestoreResponse,
  SecurityEventRecord,
  SelectiveRecoveryResponse,
  SupplierRecord,
  SupplierTemplateRecord,
  SystemSafetyStatus,
  UserRecord,
  UserRole,
} from "../types/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { credentials: "same-origin", ...init });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    const detail = err?.detail;
    if (typeof detail === "string" && detail) throw new Error(detail);
    if (Array.isArray(detail)) {
      const messages = detail.flatMap(issue => {
        if (typeof issue?.msg !== "string") return [];
        const field = Array.isArray(issue.loc) ? issue.loc.filter((part: unknown) => part !== "body").join(".") : "";
        return [field ? `${field}: ${issue.msg}` : issue.msg];
      });
      if (messages.length) throw new Error(messages.join("; "));
    }
    throw new Error(`Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

function qs(params: Record<string, string | number | undefined>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && String(v).trim() !== "") {
      sp.set(k, String(v).trim());
    }
  });
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const api = {
  health: () => request<HealthStatus>("/api/health"),
  authStatus: () => request<AuthStatusResponse>("/api/auth/status"),
  setupAdmin: (payload: { username: string; full_name: string; password: string }) =>
    request<AuthTokenResponse>("/api/auth/setup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  login: (payload: { username: string; password: string }) =>
    request<AuthTokenResponse>("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  logout: () => request<{ status: string }>("/api/auth/logout", { method: "POST" }),
  listUsers: () => request<UserRecord[]>("/api/users"),
  createUser: (payload: { username: string; full_name: string; role: UserRole; password: string }) =>
    request<UserRecord>("/api/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateUser: (id: number, payload: { full_name?: string; role?: UserRole; is_active?: boolean; password?: string }) =>
    request<UserRecord>(`/api/users/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listSecurityEvents: (limit = 100) => request<SecurityEventRecord[]>(`/api/security/events${qs({ limit })}`),
  getRealWorldEvaluation: () => request<RealWorldEvalReport>("/api/evaluation/real-world"),
  dashboardStats: (expiryDays = 90) =>
    request<DashboardStats>(`/api/dashboard/stats${qs({ expiry_days: expiryDays })}`),
  listInvoices: (filters?: { status?: string; search?: string; date_from?: string; date_to?: string }) =>
    request<InvoiceSummary[]>(`/api/invoices${qs(filters || {})}`),
  getInvoice: (id: number) => request<InvoiceDetail>(`/api/invoices/${id}`),
  uploadInvoice: async (file: File, ocrMode: OcrMode = "adaptive") => {
    const form = new FormData();
    form.append("file", file);
    return request<InvoiceDetail>(`/api/invoices/upload${qs({ ocr_mode: ocrMode })}`, {
      method: "POST",
      body: form,
    });
  },
  bulkUploadInvoices: async (files: File[], ocrMode: OcrMode = "adaptive") => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return request<BulkJobRecord>(`/api/invoices/bulk-upload${qs({ ocr_mode: ocrMode })}`, {
      method: "POST",
      body: form,
    });
  },
  listBulkJobs: () => request<BulkJobRecord[]>("/api/bulk-jobs"),
  getBulkJob: (jobId: number) => request<BulkJobRecord>(`/api/bulk-jobs/${jobId}`),
  cancelBulkJob: (jobId: number) => request<BulkJobRecord>(`/api/bulk-jobs/${jobId}/cancel`, { method: "POST" }),
  retryBulkJob: (jobId: number) =>
    request<BulkJobRecord>(`/api/bulk-jobs/${jobId}/retry-failed`, { method: "POST" }),
  recoverInvoiceFields: (id: number, confThreshold = 0.85) =>
    request<SelectiveRecoveryResponse>(`/api/invoices/${id}/recover${qs({ conf_threshold: confThreshold })}`, {
      method: "POST",
    }),
  saveDraft: (id: number, payload: InvoiceDraftPayload) =>
    request<InvoiceDetail>(`/api/invoices/${id}/draft`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  approveInvoice: (
    id: number,
    options?: { actor?: string; learn_template?: boolean; column_overrides?: Record<string, string> }
  ) =>
    request<InvoiceDetail>(`/api/invoices/${id}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        actor: options?.actor || "department_staff",
        learn_template: options?.learn_template || false,
        column_overrides: options?.column_overrides,
      }),
    }),
  learnSupplierTemplate: (
    id: number,
    payload?: {
      actor?: string;
      date_order?: string;
      default_rate_type?: string;
      column_overrides?: Record<string, string>;
      notes?: string;
    }
  ) =>
    request<SupplierTemplateRecord>(`/api/invoices/${id}/learn-template`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),
  listSupplierTemplates: (activeOnly = false) =>
    request<SupplierTemplateRecord[]>(`/api/supplier-templates${qs({ active_only: activeOnly ? "true" : undefined })}`),
  resetSupplierTemplate: (templateId: number) =>
    request<SupplierTemplateRecord>(`/api/supplier-templates/${templateId}/reset`, { method: "POST" }),
  rejectInvoice: (id: number, reason: string, actor = "department_staff") =>
    request<InvoiceDetail>(`/api/invoices/${id}/reject`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason, actor }),
    }),
  listInventory: (filters?: { search?: string; expiry_status?: string; expiry_days?: number }) =>
    request<InventoryItemRecord[]>(`/api/inventory${qs(filters || {})}`),
  listProducts: (search?: string) => request<ProductMasterRecord[]>(`/api/products${qs({ search })}`),
  createProduct: (payload: {
    canonical_name: string;
    manufacturer?: string | null;
    hsn_code?: string | null;
    default_pack_size?: string;
    strength?: string | null;
    dosage_form?: string | null;
    default_gst_percent?: string | null;
    notes?: string | null;
  }) =>
    request<ProductMasterRecord>("/api/products", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  deleteProduct: (id: number) =>
    request<{ status: string }>(`/api/products/${id}`, { method: "DELETE" }),
  suggestProducts: (q: string, packSize?: string | null) =>
    request<ProductSuggestion[]>(`/api/products/suggest${qs({ q, pack_size: packSize || undefined })}`),
  listSuppliers: (search?: string) => request<SupplierRecord[]>(`/api/suppliers${qs({ search })}`),
  getBenchmark: () => request<BenchmarkReport>("/api/benchmark"),
  getSafetyStatus: () => request<SystemSafetyStatus>("/api/system/safety-status"),
  backupDatabaseUrl: () => "/api/system/backup",
  restoreDatabase: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<RestoreResponse>("/api/system/restore", { method: "POST", body: form });
  },
  exportExcelUrl: (filters?: { status?: string; search?: string; date_from?: string; date_to?: string }) =>
    `/api/reports/export/excel${qs(filters || {})}`,
  exportCsvUrl: (filters?: { status?: string; search?: string; date_from?: string; date_to?: string }) =>
    `/api/reports/export/csv${qs(filters || {})}`,
};
