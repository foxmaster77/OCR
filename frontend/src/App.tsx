import { useEffect, useState } from "react";
import { Activity, AlertTriangle, CheckCircle2, FileSpreadsheet, FileText, Package, UploadCloud } from "lucide-react";
import { api } from "./api/client";
import type { DashboardStats, HealthStatus } from "./types/api";

export function App() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  const loadData = async () => {
    try {
      setError(null);
      const [h, s] = await Promise.all([api.health(), api.dashboardStats()]);
      setHealth(h);
      setStats(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      await api.uploadInvoice(file);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  return (
    <div className="min-h-screen bg-clinical-50 text-slate-900">
      <header className="border-b border-slate-200 bg-navy-900 text-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500 font-bold text-navy-950">
              P
            </div>
            <div>
              <h1 className="text-lg font-semibold tracking-tight">PHARMA OCR</h1>
              <p className="text-xs text-slate-300">Invoice Intelligence System</p>
            </div>
          </div>
          <div className="flex items-center gap-3 text-xs">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-navy-800 px-3 py-1 text-emerald-300">
              <Activity className="h-3.5 w-3.5" />
              {health ? `${health.status.toUpperCase()} · ${health.ocr_backend}` : "Connecting..."}
            </span>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-6 py-8">
        <div>
          <h2 className="text-2xl font-semibold text-navy-900">Store intelligence.</h2>
          <p className="text-sm text-slate-600">
            Manage, digitize and verify your pharmacy purchase invoices locally.
          </p>
        </div>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}

        <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard
            label="Invoices processed"
            value={stats?.invoices_processed ?? 0}
            icon={<FileText className="h-5 w-5 text-navy-700" />}
          />
          <StatCard
            label="Inventory records"
            value={stats?.inventory_records ?? 0}
            icon={<Package className="h-5 w-5 text-emerald-600" />}
          />
          <StatCard
            label="Pending review"
            value={stats?.pending_review ?? 0}
            icon={<CheckCircle2 className="h-5 w-5 text-amber-600" />}
          />
          <StatCard
            label="Expiry alerts"
            value={stats?.expiry_alerts ?? 0}
            icon={<AlertTriangle className="h-5 w-5 text-rose-600" />}
          />
        </section>

        <section className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center shadow-sm">
            <UploadCloud className="mx-auto h-10 w-10 text-emerald-600" />
            <h3 className="mt-3 text-base font-semibold text-navy-900">Drop your invoice here</h3>
            <p className="mt-1 text-xs text-slate-500">PDF · JPG · PNG (Local CPU Processing)</p>
            <label className="mt-4 inline-flex cursor-pointer items-center gap-2 rounded-lg bg-navy-900 px-4 py-2 text-sm font-medium text-white hover:bg-navy-800">
              <span>{uploading ? "Processing..." : "Select invoice"}</span>
              <input
                type="file"
                accept=".pdf,.jpg,.jpeg,.png"
                onChange={handleFileChange}
                disabled={uploading}
                className="hidden"
              />
            </label>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-2">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-navy-900">Recent invoices</h3>
              <a
                href="/api/reports/export/excel"
                className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700 hover:underline"
              >
                <FileSpreadsheet className="h-4 w-4" />
                Export Excel
              </a>
            </div>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                    <th className="py-2">Invoice</th>
                    <th className="py-2">File</th>
                    <th className="py-2">Amount</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {stats && stats.recent_invoices.length > 0 ? (
                    stats.recent_invoices.map((inv) => (
                      <tr key={inv.id} className="border-b border-slate-100">
                        <td className="py-2.5 font-medium text-navy-900">
                          {inv.invoice_number ?? `DOC-${inv.id}`}
                        </td>
                        <td className="py-2.5 text-slate-600">{inv.original_filename}</td>
                        <td className="py-2.5">
                          {inv.grand_total ? `₹${inv.grand_total}` : "—"}
                        </td>
                        <td className="py-2.5">
                          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                            {inv.status}
                          </span>
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={4} className="py-8 text-center text-sm text-slate-400">
                        No invoices ingested yet. Upload a synthetic PDF or image invoice to begin.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}

function StatCard({ label, value, icon }: { label: string; value: number; icon: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</span>
        {icon}
      </div>
      <div className="mt-3 text-3xl font-semibold text-navy-900">{value}</div>
    </div>
  );
}

export default App;
