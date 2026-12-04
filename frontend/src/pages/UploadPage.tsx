import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  FileUp,
  Layers,
  Loader2,
  RefreshCw,
  ShieldCheck,
  UploadCloud,
  XCircle,
} from "lucide-react";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import type { BulkJobRecord, OcrMode } from "../types/api";

const modeDescriptions: Record<OcrMode, string> = {
  rapid: "Use for clean, upright invoices.",
  adaptive: "Adjusts processing to the document quality.",
  precision: "Runs extra checks for difficult scans and dense tables.",
};

export function UploadPage() {
  const navigate = useNavigate();
  const [mode, setMode] = useState<"single" | "bulk">("single");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [ocrMode, setOcrMode] = useState<OcrMode>("adaptive");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);

  // Bulk queue state
  const [bulkJobs, setBulkJobs] = useState<BulkJobRecord[]>([]);
  const [activeJob, setActiveJob] = useState<BulkJobRecord | null>(null);
  const [bulkUploading, setBulkUploading] = useState(false);

  const loadBulkJobs = async () => {
    try {
      const jobs = await api.listBulkJobs();
      setBulkJobs(jobs);
      if (jobs.length > 0 && !activeJob) {
        setActiveJob(jobs[0]);
      } else if (activeJob) {
        const refreshed = jobs.find((j) => j.id === activeJob.id);
        if (refreshed) setActiveJob(refreshed);
      }
    } catch {
      // Ignore background poll transient failures
    }
  };

  useEffect(() => {
    if (mode === "bulk") {
      void loadBulkJobs();
    }
  }, [mode]);

  useEffect(() => {
    if (mode !== "bulk") return;
    const hasRunning = bulkJobs.some((j) => j.status === "QUEUED" || j.status === "RUNNING");
    if (!hasRunning && activeJob?.status !== "QUEUED" && activeJob?.status !== "RUNNING") return;
    const timer = window.setInterval(() => {
      void loadBulkJobs();
    }, 1200);
    return () => window.clearInterval(timer);
  }, [mode, bulkJobs, activeJob?.status]);

  const handleUpload = async (file: File) => {
    setSelectedFile(file);
    setError(null);
    setProcessing(true);
    setElapsedSeconds(0);
    const startedAt = performance.now();
    const timer = window.setInterval(() => {
      setElapsedSeconds(Math.floor((performance.now() - startedAt) / 1000));
    }, 250);

    try {
      const inv = await api.uploadInvoice(file, ocrMode);
      navigate(`/review/${inv.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to process invoice");
    } finally {
      window.clearInterval(timer);
      setProcessing(false);
    }
  };

  const handleBulkUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setError(null);
    setBulkUploading(true);
    try {
      const job = await api.bulkUploadInvoices(Array.from(files), ocrMode);
      setActiveJob(job);
      setBulkJobs((prev) => [job, ...prev.filter((j) => j.id !== job.id)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to enqueue bulk files");
    } finally {
      setBulkUploading(false);
    }
  };

  const handleCancelJob = async (jobId: number) => {
    try {
      const updated = await api.cancelBulkJob(jobId);
      setActiveJob(updated);
      await loadBulkJobs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to cancel queue job");
    }
  };

  const handleRetryJob = async (jobId: number) => {
    try {
      const updated = await api.retryBulkJob(jobId);
      setActiveJob(updated);
      await loadBulkJobs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to retry failed items");
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
            Document Ingestion
          </p>
          <h1 className="mt-1 font-serif text-3xl font-semibold text-navy-900 dark:text-white">
            Scan pharmacy invoice
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Upload a digital PDF, scanned PDF, JPG, or PNG. All processing runs locally on your CPU; no external uploads occur.
          </p>
        </div>

        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 dark:border-slate-800 dark:bg-slate-900">
          <button
            type="button"
            disabled={processing || bulkUploading}
            onClick={() => setMode("single")}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
              mode === "single"
                ? "bg-navy-900 text-white dark:bg-emerald-600"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
            }`}
          >
            Single invoice
          </button>
          <button
            type="button"
            disabled={processing || bulkUploading}
            onClick={() => setMode("bulk")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
              mode === "bulk"
                ? "bg-navy-900 text-white dark:bg-emerald-600"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            Bulk queue
          </button>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 p-4 dark:border-slate-800">
        <label htmlFor="ocr-mode" className="mr-3 text-sm font-semibold">OCR mode</label>
        <select
          id="ocr-mode"
          value={ocrMode}
          onChange={(event) => setOcrMode(event.target.value as OcrMode)}
          disabled={processing || bulkUploading}
          aria-describedby="ocr-mode-description"
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900"
        >
          <option value="rapid">Rapid</option>
          <option value="adaptive">Adaptive</option>
          <option value="precision">Precision</option>
        </select>
        <p id="ocr-mode-description" className="mt-2 text-sm text-slate-600 dark:text-slate-400">
          {modeDescriptions[ocrMode]} Every invoice requires review.
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
          {error}
        </div>
      )}

      {mode === "single" ? (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!processing) setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            if (!processing && e.dataTransfer.files?.[0]) {
              void handleUpload(e.dataTransfer.files[0]);
            }
          }}
          className={`rounded-2xl border-2 border-dashed p-10 text-center transition-colors ${
            dragOver
              ? "border-emerald-500 bg-emerald-50/70 dark:bg-emerald-950/30"
              : "border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900"
          }`}
        >
          {processing ? (
            <div className="mx-auto flex max-w-md items-center gap-3 text-left" role="status">
              <Loader2 className="h-6 w-6 shrink-0 animate-spin text-emerald-600 motion-reduce:animate-none" />
              <div className="min-w-0">
                <div className="break-words font-semibold">Processing {selectedFile?.name}</div>
                <div className="text-xs text-slate-500">Elapsed time <span>{elapsedSeconds}s</span></div>
              </div>
            </div>
          ) : (
            <>
              <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-emerald-50 text-emerald-600 dark:bg-emerald-950 dark:text-emerald-400">
                <UploadCloud className="h-7 w-7" />
              </div>
              <h2 className="mt-4 text-lg font-semibold text-navy-900 dark:text-white">
                Drop pharmacy invoice here
              </h2>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Supported formats: PDF, JPG, JPEG, PNG (max 25 MB)
              </p>
              <label className="mt-6 inline-flex cursor-pointer items-center gap-2 rounded-xl bg-navy-900 px-5 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-navy-800 dark:bg-emerald-600 dark:hover:bg-emerald-500">
                <FileUp className="h-4 w-4" />
                <span>Choose invoice file</span>
                <input
                  type="file"
                  accept=".pdf,.jpg,.jpeg,.png"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void handleUpload(f);
                    e.target.value = "";
                  }}
                  className="hidden"
                />
              </label>
            </>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="rounded-2xl border-2 border-dashed border-slate-300 bg-white p-8 text-center dark:border-slate-700 dark:bg-slate-900">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-50 text-emerald-600 dark:bg-emerald-950 dark:text-emerald-400">
              <Layers className="h-6 w-6" />
            </div>
            <h2 className="mt-3 text-base font-semibold text-navy-900 dark:text-white">
              Sequential CPU Bulk Queue
            </h2>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Select multiple PDF/image invoices. One CPU worker processes them sequentially using the shared OCR model so memory stays stable.
            </p>
            <label className="mt-5 inline-flex cursor-pointer items-center gap-2 rounded-xl bg-navy-900 px-5 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-navy-800 dark:bg-emerald-600 dark:hover:bg-emerald-500">
              <FileUp className="h-4 w-4" />
              <span>{bulkUploading ? "Queueing files..." : "Select multiple invoices"}</span>
              <input
                type="file"
                multiple
                accept=".pdf,.jpg,.jpeg,.png"
                disabled={bulkUploading}
                onChange={(e) => {
                  void handleBulkUpload(e.target.files);
                  e.target.value = "";
                }}
                className="hidden"
              />
            </label>
          </div>

          {activeJob && (
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-sm font-semibold text-navy-900 dark:text-white">
                      Batch Job #{activeJob.id}
                    </h3>
                    <span className="rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700 dark:bg-slate-800 dark:text-slate-200">
                      {activeJob.status}
                    </span>
                  </div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    Processed {activeJob.processed_files} / {activeJob.total_files} · Failed {activeJob.failed_files}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {(activeJob.status === "QUEUED" || activeJob.status === "RUNNING") && (
                    <button
                      type="button"
                      onClick={() => void handleCancelJob(activeJob.id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-300"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Cancel queue
                    </button>
                  )}
                  {activeJob.failed_files > 0 && (
                    <button
                      type="button"
                      onClick={() => void handleRetryJob(activeJob.id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300"
                    >
                      <RefreshCw className="h-3.5 w-3.5" />
                      Retry failed
                    </button>
                  )}
                </div>
              </div>

              <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                <div
                  className="h-full bg-emerald-500 transition-all"
                  style={{
                    width: `${
                      activeJob.total_files > 0
                        ? Math.round((activeJob.processed_files / activeJob.total_files) * 100)
                        : 0
                    }%`,
                  }}
                />
              </div>

              <div className="mt-4 divide-y divide-slate-100 text-xs dark:divide-slate-800">
                {activeJob.items.map((it) => (
                  <div key={it.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <div>
                      <div className="font-medium text-navy-900 dark:text-white">{it.filename}</div>
                      {it.error_message && <div className="text-[11px] text-rose-600">{it.error_message}</div>}
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={it.status === "COMPLETED" ? "NEEDS_REVIEW" : it.status} />
                      {it.invoice_id && (
                        <button
                          type="button"
                          onClick={() => navigate(`/review/${it.invoice_id}`)}
                          className="rounded-md border border-slate-200 px-2.5 py-1 text-[11px] font-semibold text-navy-900 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200"
                        >
                          Review #{it.invoice_id}
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
        <div>
          <span className="font-semibold text-navy-900 dark:text-white">Mandatory Human Verification:</span>{" "}
          Newly extracted invoices always enter <code className="rounded bg-slate-100 px-1 py-0.5 dark:bg-slate-800">NEEDS_REVIEW</code> status—including bulk queue jobs. Inventory records only change after explicit staff approval.
        </div>
      </div>
    </div>
  );
}
