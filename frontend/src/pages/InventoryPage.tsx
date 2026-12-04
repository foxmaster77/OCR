import { useEffect, useState } from "react";
import { AlertTriangle, Search } from "lucide-react";
import { api } from "../api/client";
import { formatINR } from "../components/StatusBadge";
import type { InventoryItemRecord } from "../types/api";

export function InventoryPage() {
  const [items, setItems] = useState<InventoryItemRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [expiryStatus, setExpiryStatus] = useState("");

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setItems(await api.listInventory({ search: search || undefined, expiry_status: expiryStatus || undefined }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load inventory");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [expiryStatus]);

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
          Verified Stock Ledger
        </p>
        <h1 className="mt-1 font-serif text-3xl font-semibold text-navy-900 dark:text-white">
          Inventory records
        </h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Updated solely through explicit human approval of verified invoices.
        </p>
      </div>

      <div className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 sm:flex-row">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void load();
            }}
            placeholder="Filter by product, batch, manufacturer, or HSN..."
            className="w-full rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
        </div>
        <select
          value={expiryStatus}
          onChange={(e) => setExpiryStatus(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
        >
          <option value="">All stock</option>
          <option value="expiring_soon">Expiring within 90 days</option>
          <option value="expired">Expired only</option>
        </select>
        <button
          type="button"
          onClick={() => void load()}
          className="rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 dark:bg-emerald-600"
        >
          Search
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>
      )}

      <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-xs dark:border-slate-800 dark:bg-slate-900">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800 dark:text-slate-400">
              <th className="px-4 py-3">Product</th>
              <th className="px-4 py-3">HSN</th>
              <th className="px-4 py-3">Batch</th>
              <th className="px-4 py-3">Expiry</th>
              <th className="px-4 py-3">Pack</th>
              <th className="px-4 py-3 text-right">Qty On Hand</th>
              <th className="px-4 py-3 text-right">Free</th>
              <th className="px-4 py-3 text-right">MRP</th>
              <th className="px-4 py-3 text-right">Last Rate</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={9} className="px-4 py-10 text-center text-slate-400">
                  Loading inventory...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={9} className="px-4 py-10 text-center text-slate-400">
                  No verified inventory batches yet. Approve an invoice in OCR Review to populate stock.
                </td>
              </tr>
            ) : (
              items.map((item) => (
                <tr
                  key={item.id}
                  className="border-b border-slate-100 last:border-none hover:bg-slate-50/70 dark:border-slate-800/70 dark:hover:bg-slate-800/40"
                >
                  <td className="px-4 py-3">
                    <div className="font-medium text-navy-900 dark:text-white">{item.product_name}</div>
                    {item.manufacturer && <div className="text-xs text-slate-400">{item.manufacturer}</div>}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{item.hsn_code || "—"}</td>
                  <td className="px-4 py-3 font-mono text-xs font-semibold">{item.batch_number}</td>
                  <td className="px-4 py-3 font-mono text-xs">
                    <span className="inline-flex items-center gap-1">
                      {item.expiry_date || "—"}
                      {expiryStatus && <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-xs">{item.pack_size || "—"}</td>
                  <td className="px-4 py-3 text-right font-mono font-semibold text-emerald-700 dark:text-emerald-400">
                    {Number(item.quantity_on_hand)}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-xs">{Number(item.free_quantity_on_hand)}</td>
                  <td className="px-4 py-3 text-right font-mono text-xs">{formatINR(item.mrp)}</td>
                  <td className="px-4 py-3 text-right font-mono text-xs">{formatINR(item.last_purchase_rate)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
