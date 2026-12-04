import type {
  BenchmarkReport,
  DashboardStats,
  HealthStatus,
  InventoryItemRecord,
  InvoiceDetail,
  InvoiceDraftPayload,
  InvoiceSummary,
  SupplierRecord,
} from "../types/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

function qs(params: Record<string, string | undefined>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v && v.trim()) sp.set(k, v.trim());
  });
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const api = {
  health: () => request<HealthStatus>("/api/health"),
  dashboardStats: () => request<DashboardStats>("/api/dashboard/stats"),
  listInvoices: (filters?: { status?: string; search?: string; date_from?: string; date_to?: string }) =>
    request<InvoiceSummary[]>(`/api/invoices${qs(filters || {})}`),
  getInvoice: (id: number) => request<InvoiceDetail>(`/api/invoices/${id}`),
  uploadInvoice: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<InvoiceDetail>("/api/invoices/upload", { method: "POST", body: form });
  },
  saveDraft: (id: number, payload: InvoiceDraftPayload) =>
    request<InvoiceDetail>(`/api/invoices/${id}/draft`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  approveInvoice: (id: number, actor = "department_staff") =>
    request<InvoiceDetail>(`/api/invoices/${id}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor }),
    }),
  rejectInvoice: (id: number, reason: string, actor = "department_staff") =>
    request<InvoiceDetail>(`/api/invoices/${id}/reject`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason, actor }),
    }),
  listInventory: (filters?: { search?: string; expiry_status?: string }) =>
    request<InventoryItemRecord[]>(`/api/inventory${qs(filters || {})}`),
  listSuppliers: (search?: string) => request<SupplierRecord[]>(`/api/suppliers${qs({ search })}`),
  getBenchmark: () => request<BenchmarkReport>("/api/benchmark"),
  exportExcelUrl: (filters?: { status?: string; search?: string; date_from?: string; date_to?: string }) =>
    `/api/reports/export/excel${qs(filters || {})}`,
  exportCsvUrl: (filters?: { status?: string; search?: string; date_from?: string; date_to?: string }) =>
    `/api/reports/export/csv${qs(filters || {})}`,
};
