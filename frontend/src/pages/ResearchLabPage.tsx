import { useEffect, useState } from "react";
import { CheckCircle2, FlaskConical, ShieldAlert } from "lucide-react";
import { api } from "../api/client";
import type { BenchmarkReport, RealWorldEvalReport } from "../types/api";

export function ResearchLabPage() {
  const [report, setReport] = useState<BenchmarkReport | null>(null);
  const [realEval, setRealEval] = useState<RealWorldEvalReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void Promise.all([api.getBenchmark(), api.getRealWorldEvaluation().catch(() => null)])
      .then(([bench, rw]) => {
        setReport(bench);
        setRealEval(rw);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load benchmark"))
      .finally(() => setLoading(false));
  }, []);

  const fieldAcc = report?.field_accuracy || {};
  const entries = Object.entries(fieldAcc);

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
            PHARMA OCR / RESEARCH LAB
          </p>
          <h1 className="mt-1 font-serif text-3xl font-semibold text-navy-900 dark:text-white">
            Intelligence Benchmark
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Live evaluation metrics loaded from <code className="rounded bg-slate-100 px-1 py-0.5 text-xs dark:bg-slate-800">GET /api/benchmark</code> (synthetic evaluation suite).
          </p>
        </div>
        <div className="inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300">
          <FlaskConical className="h-3.5 w-3.5" />
          <span>{report?.layouts_evaluated ? `${report.layouts_evaluated} Evaluation Layouts` : "Measured Suite"}</span>
        </div>
      </div>

      {error && <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{error}</div>}

      {realEval && (
        <div
          className={`rounded-2xl border p-5 text-xs ${
            realEval.real_world_status === "EVALUATED"
              ? "border-emerald-200 bg-emerald-50/50 dark:border-emerald-900 dark:bg-emerald-950/20"
              : "border-amber-200 bg-amber-50/70 dark:border-amber-900 dark:bg-amber-950/20"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold uppercase tracking-wide text-navy-900 dark:text-white">
              Real-World Held-Out Evaluation: {realEval.real_world_status}
            </span>
            <span className="font-mono text-[11px] text-slate-500">
              {realEval.held_out_samples} held-out · {realEval.train_samples_skipped} template-train
            </span>
          </div>
          {realEval.real_world_status === "PENDING_REAL_INVOICES" ? (
            <p className="mt-1.5 text-amber-900 dark:text-amber-200">
              {realEval.message} Synthetic benchmarks below do not represent real-world hospital invoice accuracy.
            </p>
          ) : (
            <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-5">
              <div>CER: <strong>{realEval.avg_cer ?? "—"}</strong></div>
              <div>WER: <strong>{realEval.avg_wer ?? "—"}</strong></div>
              <div>Critical Acc: <strong>{realEval.critical_field_accuracy_pct}%</strong></div>
              <div>Missing Rate: <strong>{realEval.missing_field_rate_pct}%</strong></div>
              <div>Avg Time: <strong>{realEval.avg_duration_ms} ms</strong></div>
            </div>
          )}
        </div>
      )}

      {report?.pilot_performance && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-base font-semibold text-navy-900 dark:text-white">Synthetic OCR mode comparison</h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            {report.pilot_performance.hardware}. {report.pilot_performance.workload_note}
          </p>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full whitespace-nowrap text-left text-sm">
              <thead className="text-xs text-slate-600 dark:text-slate-400">
                <tr>
                  <th scope="col" className="pb-2 pr-4">Document</th>
                  <th scope="col" className="pb-2 pr-4">Mode</th>
                  <th scope="col" className="pb-2 pr-4 text-right">Trials</th>
                  <th scope="col" className="pb-2 pr-4 text-right">Median upload</th>
                  <th scope="col" className="pb-2 pr-4 text-right">Exact fields</th>
                  <th scope="col" className="pb-2 text-right">Complete rows</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {report.pilot_performance.rows.map((row) => (
                  <tr key={row.document + row.mode}>
                    <td className="py-2 pr-4">{row.document}</td>
                    <td className="py-2 pr-4">{row.mode}</td>
                    <td className="py-2 pr-4 text-right tabular-nums">{row.samples}</td>
                    <td className="py-2 pr-4 text-right tabular-nums">{row.median_ms.toLocaleString()} ms</td>
                    <td className="py-2 pr-4 text-right tabular-nums">{row.fields_matched}/{row.fields_checked}</td>
                    <td className="py-2 text-right tabular-nums">{row.rows_matched}/{row.samples}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {loading ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-400 dark:border-slate-800 dark:bg-slate-900">
          Loading measured benchmark results...
        </div>
      ) : report?.status === "not_run" ? (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-800">
          {report.message}
        </div>
      ) : (
        <>
          {report?.before_after && (
            <div className="grid grid-cols-1 gap-4 rounded-2xl border border-emerald-200 bg-emerald-50/50 p-5 dark:border-emerald-900 dark:bg-emerald-950/20 sm:grid-cols-4">
              <div>
                <div className="text-[11px] font-semibold uppercase text-slate-500">Baseline Accuracy</div>
                <div className="mt-1 font-mono text-2xl font-semibold text-navy-900 dark:text-white">
                  {report.before_after.baseline_accuracy_pct}%
                </div>
                <div className="text-xs text-slate-500">{report.before_after.baseline_avg_ms} ms avg</div>
              </div>
              <div>
                <div className="text-[11px] font-semibold uppercase text-emerald-700 dark:text-emerald-400">
                  Adaptive + Recovery Accuracy
                </div>
                <div className="mt-1 font-mono text-2xl font-semibold text-emerald-700 dark:text-emerald-300">
                  {report.before_after.adaptive_recovery_accuracy_pct}%
                </div>
                <div className="text-xs text-emerald-700 dark:text-emerald-400">
                  {report.before_after.adaptive_avg_ms} ms avg
                </div>
              </div>
              <div>
                <div className="text-[11px] font-semibold uppercase text-slate-500">Net Gain</div>
                <div className="mt-1 font-mono text-2xl font-semibold text-navy-900 dark:text-white">
                  +
                  {(
                    report.before_after.adaptive_recovery_accuracy_pct - report.before_after.baseline_accuracy_pct
                  ).toFixed(1)}
                  %
                </div>
                <div className="text-xs text-slate-500">{report.before_after.cases_evaluated} challenge cases</div>
              </div>
              <div className="flex items-center text-xs text-slate-600 dark:text-slate-300">
                Measured on custom supplier column headers + low-contrast cropped recovery targets without auto-approval.
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {["invoice_number", "batch_number", "expiry_date", "complete_rows"].map((key) => {
              const stat = fieldAcc[key];
              return (
                <div
                  key={key}
                  className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900"
                >
                  <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    {key.replace(/_/g, " ")}
                  </div>
                  <div className="mt-2 text-3xl font-semibold text-navy-900 dark:text-white">
                    {stat ? `${stat.accuracy_pct}%` : "—"}
                  </div>
                  <div className="mt-1 text-xs text-emerald-700 dark:text-emerald-400">
                    {stat ? `${stat.matched}/${stat.total} exact matches (measured)` : "Not measured"}
                  </div>
                </div>
              );
            })}
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <div className="rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
              <h2 className="text-base font-semibold text-navy-900 dark:text-white">Field-level accuracy</h2>
              <p className="mt-1 text-xs text-slate-500">
                Measured on unseen synthetic layouts via <code>/api/invoices/upload</code>
              </p>
              <div className="mt-4 space-y-3">
                {entries.map(([field, val]) => (
                  <div key={field} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-medium capitalize text-slate-700 dark:text-slate-200">
                        {field.replace(/_/g, " ")}
                      </span>
                      <span className="font-mono font-semibold text-emerald-700 dark:text-emerald-400">
                        {val.accuracy_pct}% ({val.matched}/{val.total})
                      </span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                      <div
                        className="h-full rounded-full bg-emerald-500"
                        style={{ width: `${val.accuracy_pct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900 lg:col-span-2">
              <h2 className="text-base font-semibold text-navy-900 dark:text-white">Per-layout evaluation matrix</h2>
              <table className="mt-4 w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 uppercase text-slate-500 dark:border-slate-800">
                    <th className="py-2 pr-3">Layout</th>
                    <th className="py-2 pr-3">Method</th>
                    <th className="py-2 pr-3">Duration</th>
                    <th className="py-2 pr-3">Rows</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {(report?.per_layout || []).map((row) => (
                    <tr key={row.layout_id} className="border-b border-slate-100 last:border-none dark:border-slate-800">
                      <td className="py-2.5 pr-3">
                        <div className="font-mono font-semibold text-navy-900 dark:text-white">{row.layout_id}</div>
                        <div className="text-slate-500">{row.description}</div>
                      </td>
                      <td className="py-2.5 pr-3 font-mono">{row.method}</td>
                      <td className="py-2.5 pr-3 font-mono">{row.duration_ms} ms</td>
                      <td className="py-2.5 pr-3 font-mono">
                        {row.rows_extracted}/{row.rows_expected}
                      </td>
                      <td className="py-2.5">
                        {row.failures.length === 0 ? (
                          <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-400">
                            <CheckCircle2 className="h-3.5 w-3.5" /> Exact match
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-amber-700">
                            <ShieldAlert className="h-3.5 w-3.5" /> {row.failures.length} issue(s)
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
