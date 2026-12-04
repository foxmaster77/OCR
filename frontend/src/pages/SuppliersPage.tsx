import { useEffect, useState } from "react";
import { Building2, Search } from "lucide-react";
import { api } from "../api/client";
import { formatINR } from "../components/StatusBadge";
import type { SupplierRecord } from "../types/api";

export function SuppliersPage() {
  const [suppliers, setSuppliers] = useState<SupplierRecord[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setSuppliers(await api.listSuppliers(search || undefined));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load suppliers");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
          Vendor Directory
        </p>
        <h1 className="mt-1 font-serif text-3xl font-semibold text-navy-900 dark:text-white">
          Supplier records
        </h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Verified distributors and pharmaceutical wholesalers linked from approved invoices.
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
    </div>
  );
}
