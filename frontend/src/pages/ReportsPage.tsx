import { useEffect, useState } from "react";
import { Download, FileSpreadsheet, FileText } from "lucide-react";
import { api } from "../api/client";
import { formatINR, StatusBadge } from "../components/StatusBadge";
import type { InvoiceSummary } from "../types/api";

export function ReportsPage() {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [previewRows, setPreviewRows] = useState<InvoiceSummary[]>([]);
  const [loading, setLoading] = useState(true);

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
    </div>
  );
}
