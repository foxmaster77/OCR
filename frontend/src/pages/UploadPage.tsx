import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { CheckCircle2, FileUp, Loader2, ShieldCheck, UploadCloud } from "lucide-react";
import { api } from "../api/client";

export function UploadPage() {
  const navigate = useNavigate();
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [stageIndex, setStageIndex] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const stages = [
    "Validating format, magic bytes & SHA-256 hash",
    "Rendering page previews & running pdfplumber / PaddleOCR",
    "Reconstructing pharmacy table rows & financial totals",
    "Running Decimal validation & opening review workspace",
  ];

  const handleUpload = async (file: File) => {
    setSelectedFile(file);
    setError(null);
    setProcessing(true);
    setStageIndex(0);

    const timer = window.setInterval(() => {
      setStageIndex((prev) => (prev < stages.length - 1 ? prev + 1 : prev));
    }, 1500);

    try {
      const inv = await api.uploadInvoice(file);
      window.clearInterval(timer);
      navigate(`/review/${inv.id}`);
    } catch (err) {
      window.clearInterval(timer);
      setError(err instanceof Error ? err.message : "Failed to process invoice");
      setProcessing(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-6">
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

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
          {error}
        </div>
      )}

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
          <div className="mx-auto max-w-md space-y-4 text-left">
            <div className="flex items-center gap-3 text-navy-900 dark:text-white">
              <Loader2 className="h-6 w-6 animate-spin text-emerald-600" />
              <div>
                <div className="font-semibold">Processing {selectedFile?.name}</div>
                <div className="text-xs text-slate-500">
                  Native PDFs complete in milliseconds; scanned images take ~25–45s on CPU.
                </div>
              </div>
            </div>
            <div className="space-y-2 rounded-xl bg-slate-50 p-4 dark:bg-slate-800/70">
              {stages.map((label, idx) => (
                <div key={label} className="flex items-center gap-2.5 text-xs">
                  {idx < stageIndex ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  ) : idx === stageIndex ? (
                    <Loader2 className="h-4 w-4 animate-spin text-navy-700 dark:text-emerald-400" />
                  ) : (
                    <span className="h-4 w-4 rounded-full border border-slate-300 dark:border-slate-600" />
                  )}
                  <span className={idx <= stageIndex ? "font-medium text-slate-800 dark:text-slate-100" : "text-slate-400"}>
                    {label}
                  </span>
                </div>
              ))}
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

      <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
        <div>
          <span className="font-semibold text-navy-900 dark:text-white">Mandatory Human Verification:</span>{" "}
          Newly extracted invoices always enter <code className="rounded bg-slate-100 px-1 py-0.5 dark:bg-slate-800">NEEDS_REVIEW</code> status. Inventory records only change after explicit staff approval.
        </div>
      </div>
    </div>
  );
}
