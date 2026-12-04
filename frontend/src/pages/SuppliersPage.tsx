import { useEffect, useState } from "react";
import { Brain, Building2, RotateCcw, Search } from "lucide-react";
import { api } from "../api/client";
import { formatINR } from "../components/StatusBadge";
import type { SupplierRecord, SupplierTemplateRecord, UserRole } from "../types/api";

export function SuppliersPage({ userRole = "OPERATOR" }: { userRole?: UserRole }) {
  const [suppliers, setSuppliers] = useState<SupplierRecord[]>([]);
  const [templates, setTemplates] = useState<SupplierTemplateRecord[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [supList, tplList] = await Promise.all([
        api.listSuppliers(search || undefined),
        api.listSupplierTemplates(false),
      ]);
      setSuppliers(supList);
      setTemplates(tplList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load suppliers");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleResetTemplate = async (templateId: number) => {
    try {
      await api.resetSupplierTemplate(templateId);
      setTemplates(await api.listSupplierTemplates(false));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset template");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
          Vendor Directory &amp; Adaptive Memory
        </p>
        <h1 className="mt-1 font-serif text-3xl font-semibold text-navy-900 dark:text-white">
          Supplier records
        </h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Verified distributors linked from approved invoices and versioned layout templates learned strictly from approved corrections.
        </p>
      </div>

      <div className="flex gap-3 rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void load();
            }}
            placeholder="Search supplier name or GSTIN..."
            className="w-full rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 dark:bg-emerald-600"
        >
          Filter
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>
      )}

      {loading ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-400 dark:border-slate-800 dark:bg-slate-900">
          Loading suppliers...
        </div>
      ) : suppliers.length === 0 ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-400 dark:border-slate-800 dark:bg-slate-900">
          No verified suppliers yet. Approve an invoice to register its supplier.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {suppliers.map((sup) => (
            <div
              key={sup.id}
              className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-navy-900/5 text-navy-900 dark:bg-emerald-950 dark:text-emerald-300">
                    <Building2 className="h-5 w-5" />
                  </div>
                  <div>
                    <h2 className="font-semibold text-navy-900 dark:text-white">{sup.name}</h2>
                    <div className="font-mono text-xs text-slate-500">{sup.gstin || "GSTIN not recorded"}</div>
                  </div>
                </div>
              </div>
              {sup.address && <p className="mt-3 text-xs text-slate-500">{sup.address}</p>}
              <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-xs dark:border-slate-800">
                <span className="text-slate-500">
                  Invoices: <strong className="text-navy-900 dark:text-white">{sup.invoice_count}</strong>
                </span>
                <span className="font-mono font-semibold text-emerald-700 dark:text-emerald-400">
                  {formatINR(sup.total_spend)}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Adaptive Supplier Memory Section */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs dark:border-slate-800 dark:bg-slate-900">
        <div className="flex items-center gap-2">
          <Brain className="h-5 w-5 text-emerald-600" />
          <h2 className="text-base font-semibold text-navy-900 dark:text-white">
            Adaptive Supplier Memory (Learned Layout Templates)
          </h2>
        </div>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          Templates are versioned and only learned from explicitly approved invoices—never from rejected or unverified documents.
        </p>

        {templates.length === 0 ? (
          <div className="mt-4 rounded-xl border border-dashed border-slate-200 p-6 text-center text-xs text-slate-400 dark:border-slate-800">
            No supplier layout templates learned yet. Enable &ldquo;Learn supplier layout&rdquo; when approving an invoice.
          </div>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 uppercase text-slate-500 dark:border-slate-800">
                  <th className="py-2 pr-3">Supplier</th>
                  <th className="py-2 pr-3">Version</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Date / Rate</th>
                  <th className="py-2 pr-3">Column Overrides</th>
                  <th className="py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {templates.map((tpl) => (
                  <tr key={tpl.id} className="border-b border-slate-100 last:border-none dark:border-slate-800">
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-navy-900 dark:text-white">{tpl.supplier_name}</div>
                      <div className="font-mono text-[11px] text-slate-400">{tpl.gstin || "No GSTIN"}</div>
                    </td>
                    <td className="py-2.5 pr-3 font-mono">v{tpl.version}</td>
                    <td className="py-2.5 pr-3">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          tpl.is_active
                            ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                            : "bg-slate-100 text-slate-500 dark:bg-slate-800"
                        }`}
                      >
                        {tpl.is_active ? "ACTIVE" : "INACTIVE"}
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 font-mono">
                      {tpl.date_order} · {tpl.default_rate_type}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-[11px]">
                      {Object.keys(tpl.column_overrides).length > 0
                        ? JSON.stringify(tpl.column_overrides)
                        : "Default heuristics"}
                    </td>
                    <td className="py-2.5 text-right">
                      {tpl.is_active && userRole === "ADMIN" && (
                        <button
                          type="button"
                          onClick={() => void handleResetTemplate(tpl.id)}
                          className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200"
                        >
                          <RotateCcw className="h-3 w-3" />
                          Reset
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
