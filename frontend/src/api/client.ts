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

const rawBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "";
export const API_BASE_URL = rawBaseUrl.trim().replace(/\/+$/, "");

const TOKEN_STORAGE_KEY = "pharma_ocr_access_token";

export function apiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return API_BASE_URL ? `${API_BASE_URL}${normalizedPath}` : normalizedPath;
}

export function getAccessToken(): string | null {
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setAccessToken(token: string | null): void {
  try {
    if (token) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage access errors in restricted contexts
  }
}

function buildAuthFetchInit(init?: RequestInit): RequestInit {
  const headers = new Headers(init?.headers);
  const token = getAccessToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return {
    credentials: API_BASE_URL ? "include" : "same-origin",
    ...init,
    headers,
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(path), buildAuthFetchInit(init));
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith("/api/auth/login") && !path.startsWith("/api/auth/setup")) {
      setAccessToken(null);
    }
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

function parseFilenameFromDisposition(disposition: string | null, fallback: string): string {
  if (!disposition) return fallback;
  const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim());
    } catch {
      return utf8Match[1].trim();
    }
  }
  const quotedMatch = disposition.match(/filename="([^"]+)"/i) || disposition.match(/filename=([^;]+)/i);
  if (quotedMatch?.[1]) {
    return quotedMatch[1].trim();
  }
  return fallback;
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
  authStatus: async () => {
    const res = await request<AuthStatusResponse>("/api/auth/status");
    if (!res.authenticated) {
      setAccessToken(null);
    }
    return res;
  },
  setupAdmin: async (payload: { username: string; full_name: string; password: string }) => {
    const res = await request<AuthTokenResponse>("/api/auth/setup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.access_token) {
      setAccessToken(res.access_token);
    }
    return res;
  },
  login: async (payload: { username: string; password: string }) => {
    const res = await request<AuthTokenResponse>("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.access_token) {
      setAccessToken(res.access_token);
    }
    return res;
  },
  logout: async () => {
    try {
      return await request<{ status: string }>("/api/auth/logout", { method: "POST" });
    } finally {
      setAccessToken(null);
    }
  },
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
  backupDatabaseUrl: () => apiUrl("/api/system/backup"),
  restoreDatabase: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<RestoreResponse>("/api/system/restore", { method: "POST", body: form });
  },
  exportExcelUrl: (filters?: { status?: string; search?: string; date_from?: string; date_to?: string }) =>
    apiUrl(`/api/reports/export/excel${qs(filters || {})}`),
  exportCsvUrl: (filters?: { status?: string; search?: string; date_from?: string; date_to?: string }) =>
    apiUrl(`/api/reports/export/csv${qs(filters || {})}`),
  fetchPageImageBlobUrl: async (invoiceId: number, pageNum: number, signal?: AbortSignal): Promise<string> => {
    const res = await fetch(
      apiUrl(`/api/invoices/${invoiceId}/pages/${pageNum}`),
      buildAuthFetchInit({ signal })
    );
    if (!res.ok) {
      if (res.status === 401) {
        setAccessToken(null);
      }
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || `Failed to load page preview (${res.status})`);
    }
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },
  downloadAuthorizedFile: async (pathOrUrl: string, fallbackFilename: string): Promise<void> => {
    const targetUrl = pathOrUrl.startsWith("http://") || pathOrUrl.startsWith("https://")
      ? pathOrUrl
      : apiUrl(pathOrUrl);
    const res = await fetch(targetUrl, buildAuthFetchInit());
    if (!res.ok) {
      if (res.status === 401) {
        setAccessToken(null);
      }
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || `Download failed (${res.status})`);
    }
    const blob = await res.blob();
    const filename = parseFilenameFromDisposition(res.headers.get("Content-Disposition"), fallbackFilename);
    const objectUrl = URL.createObjectURL(blob);
    try {
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = filename;
      link.style.display = "none";
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    } finally {
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
    }
  },
};
