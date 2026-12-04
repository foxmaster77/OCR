import type { DashboardStats, HealthStatus, InvoiceDetail, InvoiceSummary } from "../types/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthStatus>("/api/health"),
  dashboardStats: () => request<DashboardStats>("/api/dashboard/stats"),
  listInvoices: (status?: string) =>
    request<InvoiceSummary[]>(status ? `/api/invoices?status=${encodeURIComponent(status)}` : "/api/invoices"),
  getInvoice: (id: number) => request<InvoiceDetail>(`/api/invoices/${id}`),
  uploadInvoice: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<InvoiceDetail>("/api/invoices/upload", { method: "POST", body: form });
  },
};
