import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FileSpreadsheet,
  FileText,
  Package,
  UploadCloud,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import { formatINR, StatusBadge } from "../components/StatusBadge";
import type { DashboardStats } from "../types/api";

export function DashboardPage() {
  const navigate = useNavigate();
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [expiryDays, setExpiryDays] = useState<number>(90);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async (days = expiryDays) => {
    setLoading(true);
    setError(null);
    try {
      setStats(await api.dashboardStats(days));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(expiryDays);
  }, [expiryDays]);

  const handleFile = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      const uploaded = await api.uploadInvoice(file);
      navigate(`/review/${uploaded.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
            Department Overview
          </p>
          <h1 className="mt-1 font-serif text-3xl font-semibold tracking-tight text-navy-900 dark:text-white">
            Store intelligence.
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Manage, digitize, and verify your pharmacy purchase invoices locally.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            href={api.exportExcelUrl()}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 shadow-xs hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
          >
            <FileSpreadsheet className="h-4 w-4 text-emerald-600" />
            Export Excel
          </a>
          <button
            type="button"
            onClick={() => navigate("/upload")}
            className="inline-flex items-center gap-2 rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-navy-800 dark:bg-emerald-600 dark:hover:bg-emerald-500"
          >
            Scan new invoice
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
          {error}
        </div>
      )}

      {/* KPI Cards (live from SQLite) */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Invoices processed"
          value={loading ? "—" : String(stats?.invoices_processed ?? 0)}
          sub="Stored in local SQLite"
          icon={<FileText className="h-5 w-5 text-navy-700 dark:text-sky-300" />}
        />
        <KpiCard
          label="Inventory records"
          value={loading ? "—" : String(stats?.inventory_records ?? 0)}
          sub="Approved batches only"
          icon={<Package className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />}
        />
        <KpiCard
          label="Pending review"
          value={loading ? "—" : String(stats?.pending_review ?? 0)}
          sub="Awaiting human verification"
          icon={<CheckCircle2 className="h-5 w-5 text-amber-600 dark:text-amber-400" />}
        />
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Expiry alerts
            </span>
            <div className="flex items-center gap-1">
              {[30, 60, 90].map((days) => (
                <button
                  key={days}
                  type="button"
                  onClick={() => setExpiryDays(days)}
                  className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                    expiryDays === days
                      ? "bg-rose-600 text-white"
                      : "bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300"
                  }`}
                >
                  {days}d
                </button>
              ))}
              <AlertTriangle className="ml-1 h-4 w-4 text-rose-600 dark:text-rose-400" />
            </div>
          </div>
          <div className="mt-3 text-3xl font-semibold tracking-tight text-navy-900 dark:text-white">
            {loading ? "—" : String(stats?.expiry_alerts ?? 0)}
          </div>
          <div className="mt-1 text-xs text-slate-400">
            Expiring within {expiryDays} days
            {stats?.expiry_breakdown
              ? ` · ${stats.expiry_breakdown.expired ?? 0} expired`
              : ""}
          </div>
        </div>
      </section>

      <section className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Drop Zone */}
        <motion.div
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.25 }}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            void handleFile(e.dataTransfer.files?.[0]);
          }}
          className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-6 text-center transition-colors ${
            dragOver
              ? "border-emerald-500 bg-emerald-50/70 dark:bg-emerald-950/30"
              : "border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900"
          }`}
        >
          <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600 dark:bg-emerald-950 dark:text-emerald-400">
            <UploadCloud className="h-6 w-6" />
          </div>
          <h2 className="mt-3 text-base font-semibold text-navy-900 dark:text-white">
            Drop your invoice here
          </h2>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            PDF · JPG · PNG · Local CPU OCR
          </p>
          <label className="mt-4 inline-flex cursor-pointer items-center gap-2 rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 dark:bg-emerald-600 dark:hover:bg-emerald-500">
            <span>{uploading ? "Running local OCR..." : "Select invoice"}</span>
            <input
              type="file"
              accept=".pdf,.jpg,.jpeg,.png"
              disabled={uploading}
              onChange={(e) => {
                void handleFile(e.target.files?.[0]);
                e.target.value = "";
              }}
              className="hidden"
            />
          </label>
        </motion.div>

        {/* Recent Invoices */}
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs dark:border-slate-800 dark:bg-slate-900 lg:col-span-2">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-navy-900 dark:text-white">Recent invoices</h2>
            <button
              type="button"
              onClick={() => navigate("/invoices")}
              className="text-xs font-medium text-emerald-700 hover:underline dark:text-emerald-400"
            >
              View all
            </button>
          </div>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:text-slate-400">
                  <th className="py-2.5 pr-4">Invoice</th>
                  <th className="py-2.5 pr-4">Supplier / File</th>
                  <th className="py-2.5 pr-4">Amount</th>
                  <th className="py-2.5 pr-4">Status</th>
                  <th className="py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-sm text-slate-400">
                      Loading invoice records...
                    </td>
                  </tr>
                ) : stats && stats.recent_invoices.length > 0 ? (
                  stats.recent_invoices.map((inv) => (
                    <tr
                      key={inv.id}
                      className="border-b border-slate-100 last:border-none hover:bg-slate-50/70 dark:border-slate-800/70 dark:hover:bg-slate-800/40"
                    >
                      <td className="py-3 pr-4 font-medium text-navy-900 dark:text-white">
                        {inv.invoice_number || `DOC-${inv.id}`}
                      </td>
                      <td className="py-3 pr-4">
                        <div className="text-slate-800 dark:text-slate-200">
                          {inv.supplier_name_raw || "Unverified supplier"}
                        </div>
                        <div className="text-xs text-slate-400">{inv.original_filename}</div>
                      </td>
                      <td className="py-3 pr-4 font-mono text-xs">{formatINR(inv.grand_total)}</td>
                      <td className="py-3 pr-4">
                        <StatusBadge status={inv.status} />
                      </td>
                      <td className="py-3 text-right">
                        <button
                          type="button"
                          onClick={() => navigate(`/review/${inv.id}`)}
                          className="rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-navy-900 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                        >
                          {inv.status === "APPROVED" ? "Inspect" : "Review"}
                        </button>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-sm text-slate-400">
                      No invoices processed yet. Drop a PDF or image invoice on the left to begin.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* Verified Spend Chart + Status Breakdown */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs dark:border-slate-800 dark:bg-slate-900 lg:col-span-2">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-navy-900 dark:text-white">
                Approved Monthly Spend
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Computed strictly from explicitly verified &amp; approved invoices
              </p>
            </div>
          </div>
          <div className="mt-4 h-56">
            {stats && stats.monthly_spend.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={stats.monthly_spend}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} />
                  <Tooltip formatter={(val: number) => formatINR(val)} />
                  <Bar dataKey="amount" fill="#10b981" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-slate-200 text-xs text-slate-400 dark:border-slate-800">
                Approve your first verified invoice to populate monthly spend analytics.
              </div>
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-base font-semibold text-navy-900 dark:text-white">Workflow Status</h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">Real-time database breakdown</p>
          <div className="mt-4 space-y-3">
            {["NEEDS_REVIEW", "DRAFT", "APPROVED", "REJECTED"].map((st) => (
              <div key={st} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2.5 dark:bg-slate-800/60">
                <StatusBadge status={st} />
                <span className="font-mono text-sm font-semibold text-navy-900 dark:text-white">
                  {stats?.status_breakdown?.[st] ?? 0}
                </span>
              </div>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}

function KpiCard({
  label,
  value,
  sub,
  icon,
}: {
  label: string;
  value: string;
  sub: string;
  icon: React.ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
          {label}
        </span>
        {icon}
      </div>
      <div className="mt-3 text-3xl font-semibold tracking-tight text-navy-900 dark:text-white">{value}</div>
      <div className="mt-1 text-xs text-slate-400">{sub}</div>
    </div>
  );
}
