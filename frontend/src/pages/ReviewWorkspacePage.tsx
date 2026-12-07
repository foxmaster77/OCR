import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  AlertCircle,
  AlertTriangle,
  BookOpen,
  Brain,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Crosshair,
  Eye,
  History,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Trash2,
  XCircle,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { api } from "../api/client";
import { formatINR, StatusBadge } from "../components/StatusBadge";
import type {
  InvoiceDetail,
  InvoiceDraftPayload,
  InvoiceItemDraft,
  InvoiceSummary,
  ProductSuggestion,
  RecoveryCandidate,
  UserRole,
  ValidationWarning,
} from "../types/api";

interface OcrPageSnapshot {
  page_number: number;
  width: number;
  height: number;
  mean_confidence: number | null;
  processing_method: string;
  blocks: Array<{ text: string; bbox: [number, number, number, number]; confidence: number }>;
}

interface HighlightBox {
  page: number;
  bbox: [number, number, number, number];
  label: string;
}

function parseJsonSafe<T>(raw: string | null | undefined, fallback: T): T {
  if (!raw) return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

type StoredRecoveryEvidence = {
  page_number?: number;
  raw_value?: string | number | null;
  ocr_confidence?: number | null;
  recovery_candidates?: Pick<RecoveryCandidate, "profile" | "recovered_text" | "recovered_confidence" | "disagreement">[];
};

function savedRecoveryCandidates(invoice: InvoiceDetail): RecoveryCandidate[] {
  const evidenceSources = [
    { rowIndex: null, json: invoice.header_evidence_json },
    ...invoice.items.map((item) => ({ rowIndex: item.row_index, json: item.evidence_json })),
  ];

  return evidenceSources.flatMap(({ rowIndex, json }) =>
    Object.entries(parseJsonSafe<Record<string, StoredRecoveryEvidence>>(json, {})).flatMap(([field, evidence]) => {
      const candidates = evidence?.recovery_candidates ?? [];
      const candidate = candidates[candidates.length - 1];
      if (!candidate) return [];
      return [{
        ...candidate,
        target: rowIndex === null ? "header" as const : "item" as const,
        row_index: rowIndex,
        field,
        page_number: evidence.page_number ?? 1,
        original_value: evidence.raw_value == null ? null : String(evidence.raw_value),
        original_confidence: evidence.ocr_confidence ?? null,
      }];
    }),
  );
}

export function ReviewWorkspacePage({ userRole = "OPERATOR" }: { userRole?: UserRole }) {
  const { id } = useParams();
  const navigate = useNavigate();

  const [queue, setQueue] = useState<InvoiceSummary[]>([]);
  const [invoice, setInvoice] = useState<InvoiceDetail | null>(null);
  const [draft, setDraft] = useState<InvoiceDraftPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Left document viewer state
  const [pageNum, setPageNum] = useState(1);
  const [pageImageUrl, setPageImageUrl] = useState<string | null>(null);
  const [pageImageError, setPageImageError] = useState<string | null>(null);
  const [zoom, setZoom] = useState(100);
  const [showAllBoxes, setShowAllBoxes] = useState(false);
  const [activeHighlight, setActiveHighlight] = useState<HighlightBox | null>(null);

  // Rejection inline modal & audit drawer
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [showAudit, setShowAudit] = useState(false);

  // Prompt 8: Selective OCR recovery, Adaptive supplier memory & Product Master suggestions
  const [recovering, setRecovering] = useState(false);
  const [recoveryCandidates, setRecoveryCandidates] = useState<RecoveryCandidate[]>([]);
  const [learnTemplateOnApprove, setLearnTemplateOnApprove] = useState(false);
  const [activeRowIdx, setActiveRowIdx] = useState<number | null>(null);
  const [productSuggestions, setProductSuggestions] = useState<ProductSuggestion[]>([]);
  const [itemPage, setItemPage] = useState(1);
  const ITEMS_PER_PAGE = 50;

  const loadQueueAndInvoice = async (targetId?: number) => {
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      const list = await api.listInvoices();
      setQueue(list);
      const chosenId =
        targetId ??
        list.find((x) => x.status === "NEEDS_REVIEW" || x.status === "DRAFT")?.id ??
        list[0]?.id;

      if (!chosenId) {
        setInvoice(null);
        setDraft(null);
        return;
      }

      const detail = await api.getInvoice(chosenId);
      setInvoice(detail);
      setPageNum(1);
      setItemPage(1);
      setActiveHighlight(null);
      setRecoveryCandidates(savedRecoveryCandidates(detail));
      setActiveRowIdx(null);
      setProductSuggestions([]);
      setDraft({
        invoice_number: detail.invoice_number,
        invoice_date: detail.invoice_date,
        po_number: detail.po_number,
        supplier_name_raw: detail.supplier_name_raw,
        supplier_gstin_raw: detail.supplier_gstin_raw,
        supplier_address_raw: detail.supplier_address_raw,
        payment_details: detail.payment_details,
        taxable_amount: detail.taxable_amount,
        cgst_amount: detail.cgst_amount,
        sgst_amount: detail.sgst_amount,
        igst_amount: detail.igst_amount,
        discount_amount: detail.discount_amount,
        round_off: detail.round_off,
        grand_total: detail.grand_total,
        items: detail.items.map((it) => ({
          id: it.id,
          row_index: it.row_index,
          product_name: it.product_name,
          manufacturer: it.manufacturer,
          hsn_code: it.hsn_code,
          batch_number: it.batch_number,
          mfg_date: it.mfg_date,
          expiry_date: it.expiry_date,
          expiry_precision: it.expiry_precision,
          pack_size: it.pack_size,
          quantity: it.quantity,
          free_quantity: it.free_quantity,
          mrp: it.mrp,
          purchase_rate: it.purchase_rate,
          discount_percent: it.discount_percent,
          tax_percent: it.tax_percent,
          line_amount: it.line_amount,
          needs_review: it.needs_review,
        })),
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load invoice");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const parsedId = id ? Number(id) : undefined;
    void loadQueueAndInvoice(parsedId && !Number.isNaN(parsedId) ? parsedId : undefined);
  }, [id]);

  const { pages: ocrPages, ocrMode: parsedOcrMode } = useMemo(() => {
    const parsed = parseJsonSafe<{ pages?: OcrPageSnapshot[]; ocr_mode?: string }>(invoice?.raw_ocr_json, {});
    return { pages: parsed.pages || [], ocrMode: parsed.ocr_mode || null };
  }, [invoice?.raw_ocr_json]);

  const currentOcrPage = ocrPages.find((p) => p.page_number === pageNum) || ocrPages[0];
  const warnings = useMemo<ValidationWarning[]>(
    () => parseJsonSafe<ValidationWarning[]>(invoice?.validation_warnings_json, []),
    [invoice?.validation_warnings_json]
  );
  const headerEvidence = useMemo<Record<string, { page_number?: number; bbox?: [number, number, number, number] }>>(
    () => parseJsonSafe(invoice?.header_evidence_json, {}),
    [invoice?.header_evidence_json]
  );

  const isLocked = invoice?.status === "APPROVED" || userRole === "AUDITOR";

  useEffect(() => {
    if (!invoice?.id) {
      setPageImageUrl(null);
      setPageImageError(null);
      return;
    }
    const controller = new AbortController();
    let activeObjectUrl: string | null = null;
    setPageImageError(null);
    setPageImageUrl(null);

    void api
      .fetchPageImageBlobUrl(invoice.id, pageNum, controller.signal)
      .then((objectUrl) => {
        activeObjectUrl = objectUrl;
        setPageImageUrl(objectUrl);
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setPageImageError(err instanceof Error ? err.message : "Failed to load invoice preview");
        }
      });

    return () => {
      controller.abort();
      if (activeObjectUrl) {
        URL.revokeObjectURL(activeObjectUrl);
      }
    };
  }, [invoice?.id, pageNum]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        if (!isLocked && invoice && draft && !saving) {
          void handleSaveDraft();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isLocked, invoice, draft, saving]);

  const focusHeaderEvidence = (field: string, label: string) => {
    const ev = headerEvidence[field];
    if (ev?.bbox && ev.bbox.length === 4) {
      const pg = ev.page_number || 1;
      setPageNum(pg);
      setActiveHighlight({ page: pg, bbox: ev.bbox, label });
    }
  };

  const focusRowEvidence = (idx: number) => {
    const orig = invoice?.items[idx];
    if (!orig?.evidence_json) return;
    const ev = parseJsonSafe<Record<string, { page_number?: number; bbox?: [number, number, number, number] }>>(
      orig.evidence_json,
      {}
    );
    const boxes: Array<{ page: number; bbox: [number, number, number, number] }> = [];
    Object.values(ev).forEach((val) => {
      if (val && typeof val === "object" && Array.isArray(val.bbox) && val.bbox.length === 4) {
        boxes.push({ page: val.page_number || 1, bbox: val.bbox });
      }
    });
    if (boxes.length === 0) return;
    const targetPage = boxes[0].page;
    const samePage = boxes.filter((b) => b.page === targetPage).map((b) => b.bbox);
    const merged: [number, number, number, number] = [
      Math.min(...samePage.map((b) => b[0])),
      Math.min(...samePage.map((b) => b[1])),
      Math.max(...samePage.map((b) => b[2])),
      Math.max(...samePage.map((b) => b[3])),
    ];
    setPageNum(targetPage);
    setActiveHighlight({ page: targetPage, bbox: merged, label: `Row #${idx + 1}` });
  };

  const updateHeader = (key: keyof InvoiceDraftPayload, value: string) => {
    if (!draft || isLocked) return;
    setDraft({ ...draft, [key]: value === "" ? null : value });
  };

  const updateItem = (idx: number, key: keyof InvoiceItemDraft, value: string | boolean) => {
    if (!draft || isLocked) return;
    const next = [...draft.items];
    next[idx] = {
      ...next[idx],
      [key]: typeof value === "string" ? (value === "" ? null : value) : value,
    };
    setDraft({ ...draft, items: next });
  };

  const addMissingRow = () => {
    if (!draft || isLocked) return;
    setDraft({
      ...draft,
      items: [
        ...draft.items,
        {
          row_index: draft.items.length + 1,
          product_name: null,
          manufacturer: null,
          hsn_code: null,
          batch_number: null,
          mfg_date: null,
          expiry_date: null,
          expiry_precision: "MONTH",
          pack_size: null,
          quantity: null,
          free_quantity: "0",
          mrp: null,
          purchase_rate: null,
          discount_percent: "0",
          tax_percent: null,
          line_amount: null,
          needs_review: true,
        },
      ],
    });
  };

  const deleteRow = (idx: number) => {
    if (!draft || isLocked) return;
    const next = draft.items
      .filter((_, i) => i !== idx)
      .map((item, i) => ({ ...item, row_index: i + 1 }));
    setDraft({ ...draft, items: next });
  };

  const handleSaveDraft = async (): Promise<boolean> => {
    if (!invoice || !draft) return false;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.saveDraft(invoice.id, draft);
      setInvoice(updated);
      setNotice("Draft saved and validation re-checked.");
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save draft");
      return false;
    } finally {
      setSaving(false);
    }
  };

  const handleApprove = async () => {
    if (!invoice || !draft) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      // Save any pending edits first, then explicitly approve
      await api.saveDraft(invoice.id, draft);
      const approved = await api.approveInvoice(invoice.id, {
        learn_template: learnTemplateOnApprove,
      });
      setInvoice(approved);
      setNotice(
        `Invoice verified & approved. ${approved.transactions_count} inventory transaction(s) posted.${
          learnTemplateOnApprove ? " Supplier layout memory updated." : ""
        }`
      );
      const refreshedQueue = await api.listInvoices();
      setQueue(refreshedQueue);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval blocked by validation errors");
    } finally {
      setSaving(false);
    }
  };

  const handleRunRecovery = async () => {
    if (!invoice) return;
    setRecovering(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.recoverInvoiceFields(invoice.id);
      setRecoveryCandidates(res.candidates);
      const refreshed = await api.getInvoice(invoice.id);
      setInvoice(refreshed);
      setNotice(
        `Selective OCR checked ${res.regions_inspected} cropped region(s): ${res.candidates.length} candidate(s), ${res.disagreements_found} disagreement(s). Originals preserved.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Selective recovery failed");
    } finally {
      setRecovering(false);
    }
  };

  const applyRecoveryCandidate = (cand: RecoveryCandidate) => {
    if (!draft || isLocked || !cand.recovered_text) return;
    if (cand.target === "header") {
      const keyMap: Record<string, keyof InvoiceDraftPayload> = {
        invoice_number: "invoice_number",
        invoice_date: "invoice_date",
        supplier_gstin: "supplier_gstin_raw",
        grand_total: "grand_total",
      };
      const k = keyMap[cand.field];
      if (k) {
        updateHeader(k, cand.recovered_text);
        setNotice(`Applied recovered value to ${cand.field}; click Save draft to validate.`);
      }
    } else if (cand.target === "item" && cand.row_index != null) {
      const rowIdx = draft.items.findIndex((it) => it.row_index === cand.row_index);
      if (rowIdx >= 0) {
        updateItem(rowIdx, cand.field as keyof InvoiceItemDraft, cand.recovered_text);
        setNotice(`Applied recovered value to row #${cand.row_index} ${cand.field}; click Save draft to validate.`);
      }
    }
  };

  const handleLearnTemplate = async () => {
    if (!invoice) return;
    setSaving(true);
    setError(null);
    try {
      const tpl = await api.learnSupplierTemplate(invoice.id);
      setNotice(`Saved supplier template v${tpl.version} for ${tpl.supplier_name}.`);
      setInvoice(await api.getInvoice(invoice.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save supplier template");
    } finally {
      setSaving(false);
    }
  };

  const fetchSuggestionsForRow = async (idx: number, name: string | null | undefined, pack: string | null | undefined) => {
    setActiveRowIdx(idx);
    const q = (name || "").trim();
    if (q.length < 2) {
      setProductSuggestions([]);
      return;
    }
    try {
      setProductSuggestions(await api.suggestProducts(q, pack));
    } catch {
      setProductSuggestions([]);
    }
  };

  const handlePromoteProductToMaster = async (item: InvoiceItemDraft) => {
    if (!item.product_name) return;
    try {
      await api.createProduct({
        canonical_name: item.product_name,
        manufacturer: item.manufacturer,
        hsn_code: item.hsn_code,
        default_pack_size: item.pack_size || "",
        default_gst_percent: item.tax_percent,
      });
      setNotice(`Added '${item.product_name}' to Product Master.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save to Product Master");
    }
  };

  const handleReject = async () => {
    if (!invoice || !rejectReason.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const rejected = await api.rejectInvoice(invoice.id, rejectReason.trim());
      setInvoice(rejected);
      setShowRejectBox(false);
      setRejectReason("");
      setNotice("Invoice marked as REJECTED. No inventory changes were applied.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reject invoice");
    } finally {
      setSaving(false);
    }
  };

  const liveLineSum = useMemo(() => {
    if (!draft) return 0;
    return draft.items.reduce((acc, it) => acc + (Number(it.line_amount) || 0), 0);
  }, [draft]);

  if (loading) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-12 text-center text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Loading invoice verification workspace...
      </div>
    );
  }

  if (!invoice || !draft) {
    return (
      <div className="mx-auto max-w-xl rounded-2xl border border-slate-200 bg-white p-10 text-center dark:border-slate-800 dark:bg-slate-900">
        <h1 className="font-serif text-2xl font-semibold text-navy-900 dark:text-white">No invoices to review</h1>
        <p className="mt-2 text-sm text-slate-500">Upload a pharmacy invoice first to begin manual verification.</p>
        <button
          type="button"
          onClick={() => navigate("/upload")}
          className="mt-5 rounded-xl bg-navy-900 px-5 py-2.5 text-xs font-semibold text-white hover:bg-navy-800 dark:bg-emerald-600"
        >
          Scan invoice
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Top Action Header */}
      <div className="flex flex-col justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900 xl:flex-row xl:items-center">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="font-serif text-xl font-semibold text-navy-900 dark:text-white">
                Invoice verification
              </h1>
              <StatusBadge status={invoice.status} />
            </div>
            <div className="mt-0.5 text-xs text-slate-500">
              {invoice.original_filename} · Method: <span className="font-mono">{invoice.processing_method || "—"}</span>
              {parsedOcrMode && ` · Mode: ${parsedOcrMode.toUpperCase()}`}
              {invoice.processing_duration_ms != null && ` · ${invoice.processing_duration_ms} ms`}
            </div>
          </div>

          <select
            value={invoice.id}
            onChange={(e) => navigate(`/review/${e.target.value}`)}
            className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium dark:border-slate-700 dark:bg-slate-800"
            aria-label="Select invoice"
          >
            {queue.map((q) => (
              <option key={q.id} value={q.id}>
                #{q.id} — {q.invoice_number || q.original_filename} ({q.status})
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowAudit((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            <History className="h-3.5 w-3.5" />
            Audit ({invoice.audit_logs.length})
          </button>

          {!isLocked && (
            <>
              <button
                type="button"
                disabled={recovering || saving}
                onClick={() => void handleRunRecovery()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs font-medium text-sky-800 hover:bg-sky-100 disabled:opacity-50 dark:border-sky-900 dark:bg-sky-950/50 dark:text-sky-300"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${recovering ? "animate-spin" : ""}`} />
                {recovering ? "Recovering..." : "Recover uncertain"}
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleSaveDraft()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-white"
              >
                <Save className="h-3.5 w-3.5" />
                Save draft
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => setShowRejectBox((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-300"
              >
                <XCircle className="h-3.5 w-3.5" />
                Reject
              </button>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-[11px] text-slate-600 dark:border-slate-700 dark:text-slate-300">
                <input
                  type="checkbox"
                  checked={learnTemplateOnApprove}
                  onChange={(e) => setLearnTemplateOnApprove(e.target.checked)}
                  className="rounded border-slate-300"
                />
                <span>Learn layout</span>
              </label>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleApprove()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-emerald-500 disabled:opacity-50"
              >
                <ShieldCheck className="h-4 w-4" />
                Verify &amp; approve
              </button>
            </>
          )}

          {invoice.status === "APPROVED" && (
            <div className="flex flex-wrap items-center gap-2">
              {userRole !== "AUDITOR" && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void handleLearnTemplate()}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-white px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 dark:border-emerald-900 dark:bg-slate-800 dark:text-emerald-300"
                >
                  <Brain className="h-3.5 w-3.5" />
                  Learn supplier layout
                </button>
              )}
              <span className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300">
                <CheckCircle2 className="h-4 w-4" />
                Approved · {invoice.transactions_count} Stock Tx Posted
              </span>
            </div>
          )}
          {invoice.status !== "APPROVED" && userRole === "AUDITOR" && (
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-slate-100 px-3 py-2 text-xs font-semibold text-slate-700 dark:bg-slate-800 dark:text-slate-300">
              Auditor Mode · Read-Only Inspection
            </span>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300">
          {notice}
        </div>
      )}

      {showRejectBox && !isLocked && (
        <div className="flex flex-col gap-2 rounded-xl border border-rose-200 bg-rose-50/70 p-4 dark:border-rose-900 dark:bg-rose-950/30 sm:flex-row sm:items-center">
          <input
            type="text"
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder="Enter rejection reason (e.g., unreadable scan, wrong supplier bill)..."
            className="flex-1 rounded-lg border border-rose-200 bg-white px-3 py-2 text-sm dark:border-rose-800 dark:bg-slate-900"
          />
          <button
            type="button"
            disabled={!rejectReason.trim() || saving}
            onClick={() => void handleReject()}
            className="rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
          >
            Confirm rejection
          </button>
        </div>
      )}

      {showAudit && (
        <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Audit Trail</h2>
          <div className="mt-2 max-h-40 space-y-1.5 overflow-y-auto text-xs">
            {invoice.audit_logs.map((log) => (
              <div key={log.id} className="flex flex-wrap justify-between gap-2 border-b border-slate-100 pb-1 dark:border-slate-800">
                <span>
                  <strong className="text-navy-900 dark:text-white">{log.action}</strong>{" "}
                  {log.field_path ? `(${log.field_path})` : ""}{" "}
                  {log.old_value !== null || log.new_value !== null
                    ? `: "${log.old_value ?? "null"}" → "${log.new_value ?? "null"}"`
                    : ""}
                </span>
                <span className="font-mono text-slate-400">
                  {log.actor} · {new Date(log.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* SPLIT-SCREEN WORKSPACE */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        {/* LEFT PANE: Original Invoice Viewer + Bounding Box Overlay */}
        <section className="flex flex-col rounded-2xl border border-slate-200 bg-white shadow-xs dark:border-slate-800 dark:bg-slate-900 xl:col-span-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3 dark:border-slate-800">
            <div className="text-xs font-semibold uppercase tracking-wide text-slate-600 dark:text-slate-300">
              Original source document
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setShowAllBoxes((v) => !v)}
                className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-medium ${
                  showAllBoxes
                    ? "border-emerald-500 bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
                    : "border-slate-200 text-slate-600 dark:border-slate-700 dark:text-slate-300"
                }`}
              >
                <Eye className="h-3 w-3" />
                OCR boxes
              </button>
              <button
                type="button"
                onClick={() => setZoom((z) => Math.max(50, z - 15))}
                className="rounded-md border border-slate-200 p-1 hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
                aria-label="Zoom out"
              >
                <ZoomOut className="h-3.5 w-3.5" />
              </button>
              <span className="w-10 text-center font-mono text-xs">{zoom}%</span>
              <button
                type="button"
                onClick={() => setZoom((z) => Math.min(200, z + 15))}
                className="rounded-md border border-slate-200 p-1 hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
                aria-label="Zoom in"
              >
                <ZoomIn className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="relative max-h-[75vh] flex-1 overflow-auto bg-slate-100 p-4 dark:bg-slate-950">
            <div className="relative mx-auto inline-block shadow-md" style={{ width: `${zoom}%`, minWidth: "280px" }}>
              {pageImageUrl ? (
                <img
                  src={pageImageUrl}
                  alt={`Invoice page ${pageNum}`}
                  className="block h-auto w-full rounded bg-white"
                />
              ) : (
                <div className="flex min-h-[320px] items-center justify-center rounded bg-white p-6 text-xs text-slate-500 dark:bg-slate-900 dark:text-slate-400">
                  {pageImageError || "Loading invoice preview..."}
                </div>
              )}

              {currentOcrPage && (
                <svg
                  viewBox={`0 0 ${currentOcrPage.width} ${currentOcrPage.height}`}
                  className="pointer-events-none absolute inset-0 h-full w-full"
                >
                  {showAllBoxes &&
                    currentOcrPage.blocks.map((blk, i) => {
                      const [x0, y0, x1, y1] = blk.bbox;
                      const low = blk.confidence < 0.85;
                      return (
                        <rect
                          key={`${i}-${x0}-${y0}`}
                          x={x0}
                          y={y0}
                          width={Math.max(1, x1 - x0)}
                          height={Math.max(1, y1 - y0)}
                          fill={low ? "rgba(245, 158, 11, 0.14)" : "rgba(14, 165, 233, 0.08)"}
                          stroke={low ? "#d97706" : "#0284c7"}
                          strokeWidth={1.5}
                        />
                      );
                    })}

                  {activeHighlight && activeHighlight.page === pageNum && (
                    <rect
                      x={activeHighlight.bbox[0] - 4}
                      y={activeHighlight.bbox[1] - 4}
                      width={Math.max(4, activeHighlight.bbox[2] - activeHighlight.bbox[0] + 8)}
                      height={Math.max(4, activeHighlight.bbox[3] - activeHighlight.bbox[1] + 8)}
                      rx={4}
                      fill="rgba(16, 185, 129, 0.22)"
                      stroke="#059669"
                      strokeWidth={3}
                    />
                  )}
                </svg>
              )}
            </div>
          </div>

          <div className="flex items-center justify-between border-t border-slate-200 px-4 py-2.5 text-xs dark:border-slate-800">
            <span className="text-slate-500">
              {currentOcrPage?.mean_confidence != null
                ? `Page OCR confidence: ${(currentOcrPage.mean_confidence * 100).toFixed(1)}%`
                : "Source preview"}
              {activeHighlight && ` · Highlighting: ${activeHighlight.label}`}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={pageNum <= 1}
                onClick={() => setPageNum((p) => Math.max(1, p - 1))}
                className="rounded border border-slate-200 p-1 disabled:opacity-40 dark:border-slate-700"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <span className="font-mono">
                Page {pageNum} / {invoice.page_count}
              </span>
              <button
                type="button"
                disabled={pageNum >= invoice.page_count}
                onClick={() => setPageNum((p) => Math.min(invoice.page_count, p + 1))}
                className="rounded border border-slate-200 p-1 disabled:opacity-40 dark:border-slate-700"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        </section>

        {/* RIGHT PANE: Editable Invoice Metadata + Product Rows + Validation */}
        <section className="space-y-4 xl:col-span-7">
          {/* Validation Warnings */}
          {warnings.length > 0 && (
            <div className="space-y-1.5 rounded-2xl border border-amber-200 bg-amber-50/70 p-4 dark:border-amber-900 dark:bg-amber-950/30">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-amber-900 dark:text-amber-300">
                <AlertTriangle className="h-4 w-4" />
                Validation Checks ({warnings.length})
              </div>
              <ul className="space-y-1 text-xs">
                {warnings.map((w, idx) => (
                  <li key={`${w.code}-${idx}`} className="flex items-start gap-2">
                    {w.severity === "error" ? (
                      <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600" />
                    ) : (
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                    )}
                    <span className={w.severity === "error" ? "font-medium text-rose-800 dark:text-rose-300" : "text-amber-900 dark:text-amber-200"}>
                      {w.message}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Selective OCR Recovery Candidates */}
          {recoveryCandidates.length > 0 && (
            <div className="space-y-2 rounded-2xl border border-sky-200 bg-sky-50/70 p-4 dark:border-sky-900 dark:bg-sky-950/30">
              <div className="text-xs font-semibold uppercase tracking-wide text-sky-900 dark:text-sky-300">
                Selective Crop OCR Recovery ({recoveryCandidates.length})
              </div>
              <div className="space-y-1.5 text-xs">
                {recoveryCandidates.map((cand, i) => (
                  <div
                    key={`${cand.target}-${cand.row_index}-${cand.field}-${i}`}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white/80 px-3 py-2 dark:bg-slate-900/70"
                  >
                    <div>
                      <span className="font-semibold">
                        {cand.row_index ? `Row #${cand.row_index} ` : ""}
                        {cand.field}
                      </span>{" "}
                      <span className="text-slate-500">({cand.profile})</span>:{" "}
                      <span className="font-mono text-slate-600 line-through">{cand.original_value || "empty"}</span>{" "}
                      → <span className="font-mono font-semibold text-emerald-700 dark:text-emerald-300">{cand.recovered_text}</span>
                      {cand.disagreement && (
                        <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                          Disagreement
                        </span>
                      )}
                    </div>
                    {!isLocked && cand.recovered_text && (
                      <button
                        type="button"
                        onClick={() => applyRecoveryCandidate(cand)}
                        className="rounded border border-sky-300 bg-sky-50 px-2.5 py-1 text-[11px] font-semibold text-sky-800 hover:bg-sky-100 dark:border-sky-800 dark:bg-sky-950 dark:text-sky-200"
                      >
                        Use recovered
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Header Metadata Card */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Extracted Invoice Header
            </h2>
            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <FieldInput
                label="Invoice number *"
                value={draft.invoice_number}
                missing={!draft.invoice_number}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("invoice_number", "Invoice number")}
                onChange={(v) => updateHeader("invoice_number", v)}
              />
              <FieldInput
                label="Invoice date"
                type="date"
                value={draft.invoice_date}
                missing={!draft.invoice_date}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("invoice_date", "Invoice date")}
                onChange={(v) => updateHeader("invoice_date", v)}
              />
              <FieldInput
                label="PO number"
                value={draft.po_number}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("po_number", "PO number")}
                onChange={(v) => updateHeader("po_number", v)}
              />
              <FieldInput
                label="Supplier name *"
                value={draft.supplier_name_raw}
                missing={!draft.supplier_name_raw}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("supplier_name", "Supplier name")}
                onChange={(v) => updateHeader("supplier_name_raw", v)}
              />
              <FieldInput
                label="GSTIN"
                value={draft.supplier_gstin_raw}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("supplier_gstin", "Supplier GSTIN")}
                onChange={(v) => updateHeader("supplier_gstin_raw", v)}
              />
              <FieldInput
                label="Payment details"
                value={draft.payment_details}
                disabled={isLocked}
                onChange={(v) => updateHeader("payment_details", v)}
              />
            </div>
            <div className="mt-3">
              <FieldInput
                label="Supplier address"
                value={draft.supplier_address_raw}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("supplier_address", "Supplier address")}
                onChange={(v) => updateHeader("supplier_address_raw", v)}
              />
            </div>
          </div>

          {/* Product Line Items Grid */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Product Line Items ({draft.items.length})
                </h2>
                <p className="text-[11px] text-slate-400">
                  Click any row or the crosshair icon to highlight its source coordinates on the document.
                </p>
              </div>
              {!isLocked && (
                <button
                  type="button"
                  onClick={addMissingRow}
                  className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Add missing row
                </button>
              )}
            </div>

            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[960px] text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] uppercase text-slate-500 dark:border-slate-800">
                    <th className="py-2 pr-2">#</th>
                    <th className="py-2 pr-2">Product Name *</th>
                    <th className="py-2 pr-2">Mfg</th>
                    <th className="py-2 pr-2">HSN</th>
                    <th className="py-2 pr-2">Batch *</th>
                    <th className="py-2 pr-2">Expiry</th>
                    <th className="py-2 pr-2">Pack</th>
                    <th className="py-2 pr-2">Qty *</th>
                    <th className="py-2 pr-2">Free</th>
                    <th className="py-2 pr-2">MRP</th>
                    <th className="py-2 pr-2">Rate</th>
                    <th className="py-2 pr-2">Disc%</th>
                    <th className="py-2 pr-2">Tax%</th>
                    <th className="py-2 pr-2">Amount</th>
                    <th className="py-2 text-right">Tools</th>
                  </tr>
                </thead>
                <tbody>
                  {draft.items.length === 0 ? (
                    <tr>
                      <td colSpan={15} className="py-8 text-center text-slate-400">
                        No rows extracted. Click &ldquo;Add missing row&rdquo; to enter items manually.
                      </td>
                    </tr>
                  ) : (
                    draft.items
                      .slice((itemPage - 1) * ITEMS_PER_PAGE, itemPage * ITEMS_PER_PAGE)
                      .map((item, pageOffset) => {
                      const idx = (itemPage - 1) * ITEMS_PER_PAGE + pageOffset;
                      const origItem = invoice.items[idx];
                      const ev = parseJsonSafe<{
                        confidence_breakdown?: { ambiguous_batch_chars?: string[]; ocr_confidence?: number };
                      }>(origItem?.evidence_json, {});
                      const ambigBatch = (ev.confidence_breakdown?.ambiguous_batch_chars?.length || 0) > 0;
                      return (
                        <tr
                          key={item.id ?? `new-${idx}`}
                          onFocus={() => {
                            focusRowEvidence(idx);
                            void fetchSuggestionsForRow(idx, item.product_name, item.pack_size);
                          }}
                          className="border-b border-slate-100 align-top last:border-none dark:border-slate-800"
                        >
                          <td className="py-2 pr-2 pt-3 font-mono text-slate-400">{idx + 1}</td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.product_name}
                              missing={!item.product_name}
                              disabled={isLocked}
                              width="w-44"
                              onChange={(v) => {
                                updateItem(idx, "product_name", v);
                                void fetchSuggestionsForRow(idx, v, item.pack_size);
                              }}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.manufacturer}
                              disabled={isLocked}
                              width="w-24"
                              onChange={(v) => updateItem(idx, "manufacturer", v)}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.hsn_code}
                              disabled={isLocked}
                              width="w-16"
                              onChange={(v) => updateItem(idx, "hsn_code", v)}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.batch_number}
                              missing={!item.batch_number}
                              warn={ambigBatch}
                              disabled={isLocked}
                              width="w-24 font-mono"
                              onChange={(v) => updateItem(idx, "batch_number", v)}
                            />
                            {ambigBatch && (
                              <div className="mt-0.5 text-[10px] text-amber-600">Confirm O/0/I/1</div>
                            )}
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.expiry_date}
                              missing={!item.expiry_date}
                              disabled={isLocked}
                              width="w-24 font-mono"
                              placeholder="MM/YYYY"
                              onChange={(v) => updateItem(idx, "expiry_date", v)}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.pack_size}
                              disabled={isLocked}
                              width="w-16"
                              onChange={(v) => updateItem(idx, "pack_size", v)}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.quantity}
                              missing={!item.quantity || Number(item.quantity) <= 0}
                              disabled={isLocked}
                              width="w-16 font-mono text-right"
                              onChange={(v) => updateItem(idx, "quantity", v)}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.free_quantity}
                              disabled={isLocked}
                              width="w-14 font-mono text-right"
                              onChange={(v) => updateItem(idx, "free_quantity", v)}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.mrp}
                              disabled={isLocked}
                              width="w-20 font-mono text-right"
                              onChange={(v) => updateItem(idx, "mrp", v)}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.purchase_rate}
                              disabled={isLocked}
                              width="w-20 font-mono text-right"
                              onChange={(v) => updateItem(idx, "purchase_rate", v)}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.discount_percent}
                              disabled={isLocked}
                              width="w-14 font-mono text-right"
                              onChange={(v) => updateItem(idx, "discount_percent", v)}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.tax_percent}
                              disabled={isLocked}
                              width="w-14 font-mono text-right"
                              onChange={(v) => updateItem(idx, "tax_percent", v)}
                            />
                          </td>
                          <td className="py-1.5 pr-1.5">
                            <GridInput
                              value={item.line_amount}
                              disabled={isLocked}
                              width="w-24 font-mono text-right"
                              onChange={(v) => updateItem(idx, "line_amount", v)}
                            />
                          </td>
                          <td className="py-1.5 text-right">
                            <div className="flex justify-end gap-1 pt-1">
                              <button
                                type="button"
                                title="Highlight source box"
                                onClick={() => focusRowEvidence(idx)}
                                className="rounded p-1 text-slate-500 hover:bg-slate-100 hover:text-emerald-600 dark:hover:bg-slate-800"
                              >
                                <Crosshair className="h-3.5 w-3.5" />
                              </button>
                              {item.product_name && (
                                <button
                                  type="button"
                                  title="Add to Product Master"
                                  onClick={() => void handlePromoteProductToMaster(item)}
                                  className="rounded p-1 text-slate-500 hover:bg-emerald-50 hover:text-emerald-700 dark:hover:bg-emerald-950/50"
                                >
                                  <BookOpen className="h-3.5 w-3.5" />
                                </button>
                              )}
                              {!isLocked && (
                                <button
                                  type="button"
                                  title="Delete row"
                                  onClick={() => deleteRow(idx)}
                                  className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950/50"
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>

            {draft.items.length > ITEMS_PER_PAGE && (
              <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2.5 text-xs dark:border-slate-800">
                <span className="text-slate-500">
                  Showing rows {(itemPage - 1) * ITEMS_PER_PAGE + 1}–
                  {Math.min(itemPage * ITEMS_PER_PAGE, draft.items.length)} of {draft.items.length}
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={itemPage <= 1}
                    onClick={() => setItemPage((p) => Math.max(1, p - 1))}
                    className="rounded border border-slate-200 px-2.5 py-1 disabled:opacity-40 dark:border-slate-700"
                  >
                    Prev rows
                  </button>
                  <button
                    type="button"
                    disabled={itemPage * ITEMS_PER_PAGE >= draft.items.length}
                    onClick={() => setItemPage((p) => p + 1)}
                    className="rounded border border-slate-200 px-2.5 py-1 disabled:opacity-40 dark:border-slate-700"
                  >
                    Next rows
                  </button>
                </div>
              </div>
            )}

            {!isLocked && activeRowIdx !== null && productSuggestions.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/50 px-3 py-2 text-xs dark:border-emerald-900 dark:bg-emerald-950/20">
                <span className="font-semibold text-emerald-800 dark:text-emerald-300">
                  Product Master Suggestions (Row #{activeRowIdx + 1} · click to apply):
                </span>
                {productSuggestions.map((sug) => (
                  <button
                    key={sug.product.id}
                    type="button"
                    onClick={() => {
                      updateItem(activeRowIdx, "product_name", sug.product.canonical_name);
                      if (sug.product.hsn_code) updateItem(activeRowIdx, "hsn_code", sug.product.hsn_code);
                      if (sug.product.manufacturer) updateItem(activeRowIdx, "manufacturer", sug.product.manufacturer);
                      setProductSuggestions([]);
                    }}
                    className="rounded-lg border border-emerald-300 bg-white px-2.5 py-1 text-[11px] font-medium text-navy-900 hover:bg-emerald-100 dark:border-emerald-800 dark:bg-slate-900 dark:text-white"
                  >
                    {sug.product.canonical_name}
                    {sug.product.default_pack_size ? ` (${sug.product.default_pack_size})` : ""} ·{" "}
                    {Math.round(sug.similarity * 100)}%
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Financial Totals Card */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Financial Summary (Decimal)
              </h2>
              <span className="font-mono text-xs text-slate-500">
                Sum of line amounts: <strong>{formatINR(liveLineSum)}</strong>
              </span>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
              <FieldInput
                label="Taxable"
                value={draft.taxable_amount}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("taxable_amount", "Taxable amount")}
                onChange={(v) => updateHeader("taxable_amount", v)}
              />
              <FieldInput
                label="CGST"
                value={draft.cgst_amount}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("cgst_amount", "CGST")}
                onChange={(v) => updateHeader("cgst_amount", v)}
              />
              <FieldInput
                label="SGST"
                value={draft.sgst_amount}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("sgst_amount", "SGST")}
                onChange={(v) => updateHeader("sgst_amount", v)}
              />
              <FieldInput
                label="IGST"
                value={draft.igst_amount}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("igst_amount", "IGST")}
                onChange={(v) => updateHeader("igst_amount", v)}
              />
              <FieldInput
                label="Discount"
                value={draft.discount_amount}
                disabled={isLocked}
                onChange={(v) => updateHeader("discount_amount", v)}
              />
              <FieldInput
                label="Round Off"
                value={draft.round_off}
                disabled={isLocked}
                onChange={(v) => updateHeader("round_off", v)}
              />
              <FieldInput
                label="Grand Total *"
                value={draft.grand_total}
                missing={!draft.grand_total}
                disabled={isLocked}
                onFocus={() => focusHeaderEvidence("grand_total", "Grand total")}
                onChange={(v) => updateHeader("grand_total", v)}
              />
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}

function FieldInput({
  label,
  value,
  missing,
  disabled,
  type = "text",
  onFocus,
  onChange,
}: {
  label: string;
  value: string | null | undefined;
  missing?: boolean;
  disabled?: boolean;
  type?: string;
  onFocus?: () => void;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="mb-1 flex items-center justify-between text-[11px] font-medium text-slate-600 dark:text-slate-400">
        <span>{label}</span>
        {missing && <span className="text-[10px] font-semibold text-amber-600">Review</span>}
      </span>
      <input
        type={type}
        value={value ?? ""}
        disabled={disabled}
        onFocus={onFocus}
        onChange={(e) => onChange(e.target.value)}
        className={`w-full rounded-lg border px-2.5 py-1.5 text-xs transition-colors focus:outline-none focus:ring-2 focus:ring-emerald-500/40 disabled:bg-slate-100 dark:disabled:bg-slate-800/60 ${
          missing
            ? "border-amber-400 bg-amber-50/40 dark:border-amber-700 dark:bg-amber-950/20"
            : "border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-800"
        }`}
      />
    </label>
  );
}

function GridInput({
  value,
  missing,
  warn,
  disabled,
  width,
  placeholder,
  onChange,
}: {
  value: string | null | undefined;
  missing?: boolean;
  warn?: boolean;
  disabled?: boolean;
  width: string;
  placeholder?: string;
  onChange: (value: string) => void;
}) {
  return (
    <input
      type="text"
      value={value ?? ""}
      disabled={disabled}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
      className={`${width} rounded border px-1.5 py-1 text-xs focus:outline-none focus:ring-2 focus:ring-emerald-500/40 disabled:bg-slate-100 dark:disabled:bg-slate-800/60 ${
        missing
          ? "border-rose-400 bg-rose-50/50 dark:border-rose-700 dark:bg-rose-950/20"
          : warn
            ? "border-amber-400 bg-amber-50/50 dark:border-amber-700 dark:bg-amber-950/20"
            : "border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-800"
      }`}
    />
  );
}
