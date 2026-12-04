import { useEffect, useState } from "react";
import { AlertTriangle, BookOpen, Package, Plus, Search, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { formatINR } from "../components/StatusBadge";
import type { InventoryItemRecord, ProductMasterRecord } from "../types/api";

export function InventoryPage() {
  const [tab, setTab] = useState<"stock" | "master">("stock");

  // Verified Stock state
  const [items, setItems] = useState<InventoryItemRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [expiryStatus, setExpiryStatus] = useState("");

  // Product Master state
  const [products, setProducts] = useState<ProductMasterRecord[]>([]);
  const [prodSearch, setProdSearch] = useState("");
  const [newName, setNewName] = useState("");
  const [newStrength, setNewStrength] = useState("");
  const [newPack, setNewPack] = useState("");
  const [newHsn, setNewHsn] = useState("");
  const [newMfg, setNewMfg] = useState("");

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

  const loadProducts = async () => {
    setError(null);
    try {
      setProducts(await api.listProducts(prodSearch || undefined));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load product master");
    }
  };

  useEffect(() => {
    void load();
  }, [expiryStatus]);

  useEffect(() => {
    if (tab === "master") void loadProducts();
  }, [tab]);

  const handleAddProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setError(null);
    try {
      await api.createProduct({
        canonical_name: newName.trim(),
        strength: newStrength.trim() || null,
        default_pack_size: newPack.trim(),
        hsn_code: newHsn.trim() || null,
        manufacturer: newMfg.trim() || null,
      });
      setNewName("");
      setNewStrength("");
      setNewPack("");
      setNewHsn("");
      setNewMfg("");
      await loadProducts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create product master entry");
    }
  };

  const handleDeleteProduct = async (id: number) => {
    try {
      await api.deleteProduct(id);
      await loadProducts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete product");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
            Verified Stock Ledger &amp; Catalog
          </p>
          <h1 className="mt-1 font-serif text-3xl font-semibold text-navy-900 dark:text-white">
            Inventory records
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Batch stock updates strictly through explicit human approval; Product Master stays cleanly separated by strength &amp; pack.
          </p>
        </div>

        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 dark:border-slate-800 dark:bg-slate-900">
          <button
            type="button"
            onClick={() => setTab("stock")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
              tab === "stock"
                ? "bg-navy-900 text-white dark:bg-emerald-600"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300"
            }`}
          >
            <Package className="h-3.5 w-3.5" />
            Stock ledger
          </button>
          <button
            type="button"
            onClick={() => setTab("master")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
              tab === "master"
                ? "bg-navy-900 text-white dark:bg-emerald-600"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300"
            }`}
          >
            <BookOpen className="h-3.5 w-3.5" />
            Product master
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>
      )}

      {tab === "stock" ? (
        <>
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
              <option value="expiring_30">Expiring within 30 days</option>
              <option value="expiring_60">Expiring within 60 days</option>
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

          <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-xs dark:border-slate-800 dark:bg-slate-900">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800 dark:text-slate-400">
                  <th className="px-4 py-3">Product</th>
                  <th className="px-4 py-3">HSN</th>
                  <th className="px-4 py-3">Batch</th>
                  <th className="px-4 py-3">Expiry &amp; Alert</th>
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
                      No verified inventory batches match current filters.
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
                        <div className="inline-flex items-center gap-1.5">
                          <span>{item.expiry_date || "—"}</span>
                          {item.expiry_precision && (
                            <span className="rounded bg-slate-100 px-1 py-0.5 text-[10px] text-slate-500 dark:bg-slate-800">
                              {item.expiry_precision}
                            </span>
                          )}
                          {item.expiry_alert_tier && item.expiry_alert_tier !== "OK" && (
                            <span
                              className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                item.expiry_alert_tier === "EXPIRED" || item.expiry_alert_tier === "CRITICAL_30"
                                  ? "bg-rose-100 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300"
                                  : "bg-amber-100 text-amber-800 dark:bg-amber-950/50 dark:text-amber-300"
                              }`}
                            >
                              <AlertTriangle className="h-3 w-3" />
                              {item.days_until_expiry != null && item.days_until_expiry < 0
                                ? "Expired"
                                : `${item.days_until_expiry}d`}
                            </span>
                          )}
                        </div>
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
        </>
      ) : (
        <div className="space-y-4">
          <form
            onSubmit={(e) => void handleAddProduct(e)}
            className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 sm:grid-cols-2 lg:grid-cols-6"
          >
            <input
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Canonical name (e.g., Amoxicillin 500mg Cap)"
              className="rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800 lg:col-span-2"
              required
            />
            <input
              type="text"
              value={newStrength}
              onChange={(e) => setNewStrength(e.target.value)}
              placeholder="Strength (500mg)"
              className="rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
            />
            <input
              type="text"
              value={newPack}
              onChange={(e) => setNewPack(e.target.value)}
              placeholder="Pack (10x10)"
              className="rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
            />
            <input
              type="text"
              value={newHsn}
              onChange={(e) => setNewHsn(e.target.value)}
              placeholder="HSN (3004)"
              className="rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
            />
            <button
              type="submit"
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              <Plus className="h-3.5 w-3.5" />
              Add product
            </button>
          </form>

          <div className="flex gap-2 rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <input
              type="text"
              value={prodSearch}
              onChange={(e) => setProdSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void loadProducts();
              }}
              placeholder="Search Product Master..."
              className="flex-1 rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
            />
            <button
              type="button"
              onClick={() => void loadProducts()}
              className="rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 dark:bg-emerald-600"
            >
              Filter
            </button>
          </div>

          <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
                  <th className="px-4 py-3">Canonical Name</th>
                  <th className="px-4 py-3">Strength</th>
                  <th className="px-4 py-3">Pack Size</th>
                  <th className="px-4 py-3">HSN</th>
                  <th className="px-4 py-3">Manufacturer</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {products.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-10 text-center text-slate-400">
                      No Product Master entries yet. Add canonical items above or save from OCR Review.
                    </td>
                  </tr>
                ) : (
                  products.map((p) => (
                    <tr key={p.id} className="border-b border-slate-100 last:border-none dark:border-slate-800">
                      <td className="px-4 py-3 font-medium text-navy-900 dark:text-white">{p.canonical_name}</td>
                      <td className="px-4 py-3 font-mono text-xs">{p.strength || "—"}</td>
                      <td className="px-4 py-3 font-mono text-xs">{p.default_pack_size || "—"}</td>
                      <td className="px-4 py-3 font-mono text-xs">{p.hsn_code || "—"}</td>
                      <td className="px-4 py-3 text-xs text-slate-500">{p.manufacturer || "—"}</td>
                      <td className="px-4 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => void handleDeleteProduct(p.id)}
                          className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950/50"
                          title="Delete product"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
