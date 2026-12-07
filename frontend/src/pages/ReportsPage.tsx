import { useEffect, useState } from "react";
import { Database, Download, FileSpreadsheet, FileText, ShieldCheck, Upload } from "lucide-react";
import { api } from "../api/client";
import { formatINR, StatusBadge } from "../components/StatusBadge";
import type { InvoiceSummary, SystemSafetyStatus, UserRole } from "../types/api";

export function ReportsPage({ userRole = "OPERATOR" }: { userRole?: UserRole }) {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [previewRows, setPreviewRows] = useState<InvoiceSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [safety, setSafety] = useState<SystemSafetyStatus | null>(null);
  const [restoreMsg, setRestoreMsg] = useState<string | null>(null);
  const [restoreErr, setRestoreErr] = useState<string | null>(null);
  const [downloadErr, setDownloadErr] = useState<string | null>(null);
  const [restoring, setRestoring] = useState(false);

  const filters = {
    status: status || undefined,
    search: search || undefined,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
  };

  useEffect(() => {
    setLoading(true);
    void api
      .listInvoices(filters)
      .then(setPreviewRows)
      .finally(() => setLoading(false));
  }, [status, search, dateFrom, dateTo]);

  const loadSafety = () => {
    void api.getSafetyStatus().then(setSafety).catch(() => setSafety(null));
  };

  useEffect(() => {
    loadSafety();
  }, []);

  const handleRestore = async (file: File | undefined) => {
    if (!file) return;
    setRestoring(true);
    setRestoreErr(null);
    setRestoreMsg(null);
    try {
      const res = await api.restoreDatabase(file);
      setRestoreMsg(
        `Database restored (${res.invoices_count} invoices, ${res.inventory_count} stock batches, ${res.audit_logs_count} audit events).`
      );
      loadSafety();
      setPreviewRows(await api.listInvoices(filters));
    } catch (err) {
      setRestoreErr(err instanceof Error ? err.message : "Failed to restore database backup");
    } finally {
      setRestoring(false);
    }
  };

  const handleAuthorizedDownload = async (
    event: React.MouseEvent<HTMLAnchorElement>,
    url: string,
    fallbackFilename: string,
    afterDownload?: () => void
  ) => {
    event.preventDefault();
    setDownloadErr(null);
    try {
      await api.downloadAuthorizedFile(url, fallbackFilename);
      afterDownload?.();
    } catch (err) {
      setDownloadErr(err instanceof Error ? err.message : "Failed to download file");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
          Export Center
        </p>
        <h1 className="mt-1 font-serif text-3xl font-semibold text-navy-900 dark:text-white">
          Reports &amp; exports
        </h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Generate multi-sheet Excel workbooks (Invoices + Verified Inventory) or CSV ledger exports.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900 sm:grid-cols-2 lg:grid-cols-4">
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter by supplier / invoice no..."
          className="min-w-0 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
        />
        <select
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          className="min-w-0 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
        >
          <option value="">All invoice statuses</option>
          <option value="APPROVED">Approved only</option>
          <option value="NEEDS_REVIEW">Needs Review</option>
          <option value="DRAFT">Draft</option>
          <option value="REJECTED">Rejected</option>
        </select>
        <input
          type="date"
          value={dateFrom}
          onChange={(e) => setDateFrom(e.target.value)}
          className="min-w-0 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
        />
        <input
          type="date"
          value={dateTo}
          onChange={(e) => setDateTo(e.target.value)}
          className="min-w-0 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <a
          href={api.exportExcelUrl(filters)}
          onClick={(e) => void handleAuthorizedDownload(e, api.exportExcelUrl(filters), "pharma_ocr_report.xlsx")}
          className="flex items-center justify-between rounded-2xl border border-emerald-200 bg-emerald-50/70 p-6 transition-colors hover:bg-emerald-100/70 dark:border-emerald-900 dark:bg-emerald-950/30"
        >
          <div className="flex items-center gap-4">
            <FileSpreadsheet className="h-9 w-9 text-emerald-700 dark:text-emerald-400" />
            <div>
              <div className="font-semibold text-navy-900 dark:text-white">Excel Workbook (.xlsx)</div>
              <div className="text-xs text-slate-600 dark:text-slate-400">
                OpenPyXL multi-sheet report ({previewRows.length} matching invoices + inventory)
              </div>
            </div>
          </div>
          <Download className="h-5 w-5 text-emerald-700 dark:text-emerald-400" />
        </a>

        <a
          href={api.exportCsvUrl(filters)}
          onClick={(e) => void handleAuthorizedDownload(e, api.exportCsvUrl(filters), "pharma_ocr_report.csv")}
          className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-6 transition-colors hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="flex items-center gap-4">
            <FileText className="h-9 w-9 text-navy-700 dark:text-sky-400" />
            <div>
              <div className="font-semibold text-navy-900 dark:text-white">Structured CSV (.csv)</div>
              <div className="text-xs text-slate-600 dark:text-slate-400">
                UTF-8 flat export of {previewRows.length} filtered invoice records
              </div>
            </div>
          </div>
          <Download className="h-5 w-5 text-slate-600 dark:text-slate-300" />
        </a>
      </div>

      {downloadErr && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
          {downloadErr}
        </div>
      )}

      <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <th className="px-4 py-3">Invoice No</th>
              <th className="px-4 py-3">Date</th>
              <th className="px-4 py-3">Supplier</th>
              <th className="px-4 py-3">Grand Total</th>
              <th className="px-4 py-3">Status</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-slate-400">
                  Loading preview...
                </td>
              </tr>
            ) : previewRows.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-slate-400">
                  No records match current filters.
                </td>
              </tr>
            ) : (
              previewRows.map((inv) => (
                <tr key={inv.id} className="border-b border-slate-100 last:border-none dark:border-slate-800">
                  <td className="px-4 py-2.5 font-medium">{inv.invoice_number || `DOC-${inv.id}`}</td>
                  <td className="px-4 py-2.5 text-xs">{inv.invoice_date || "—"}</td>
                  <td className="px-4 py-2.5">{inv.supplier_name_raw || inv.original_filename}</td>
                  <td className="px-4 py-2.5 font-mono text-xs">{formatINR(inv.grand_total)}</td>
                  <td className="px-4 py-2.5">
                    <StatusBadge status={inv.status} />
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Data Safety, Backup & Restore */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <div className="flex items-center gap-2">
              <Database className="h-5 w-5 text-emerald-600" />
              <h2 className="text-base font-semibold text-navy-900 dark:text-white">
                Local Database Backup, Restore &amp; Data Safety
              </h2>
            </div>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              {safety
                ? `SQLite WAL ${safety.wal_mode ? "Enabled" : "Off"} · ${(safety.database_size_bytes / 1024).toFixed(1)} KB · ${safety.audit_log_count} audit event(s) · ${safety.backup_count} local backup snapshot(s)`
                : "Inspecting local SQLite status..."}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {userRole === "ADMIN" ? (
              <>
                <a
                  href={api.backupDatabaseUrl()}
                  onClick={(e) =>
                    void handleAuthorizedDownload(e, api.backupDatabaseUrl(), "pharma_ocr_backup.db", () => {
                      window.setTimeout(loadSafety, 400);
                    })
                  }
                  className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 dark:bg-emerald-600 dark:hover:bg-emerald-500"
                >
                  <Download className="h-3.5 w-3.5" />
                  Download DB backup (.db)
                </a>

                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-white">
                  <Upload className="h-3.5 w-3.5" />
                  <span>{restoring ? "Restoring..." : "Restore backup (.db)"}</span>
                  <input
                    type="file"
                    accept=".db,.sqlite,.sqlite3"
                    disabled={restoring}
                    onChange={(e) => {
                      void handleRestore(e.target.files?.[0]);
                      e.target.value = "";
                    }}
                    className="hidden"
                  />
                </label>
              </>
            ) : (
              <span className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-500 dark:border-slate-800 dark:bg-slate-800">
                Database backup &amp; restore restricted to ADMIN role
              </span>
            )}
          </div>
        </div>

        {restoreErr && (
          <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            {restoreErr}
          </div>
        )}
        {restoreMsg && (
          <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
            {restoreMsg}
          </div>
        )}

        {safety && (
          <div className="mt-4 grid grid-cols-1 gap-2 border-t border-slate-100 pt-4 text-xs text-slate-600 dark:border-slate-800 dark:text-slate-300 md:grid-cols-2">
            {safety.security_checklist.map((item) => (
              <div key={item} className="flex items-start gap-2">
                <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                <span>{item}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
