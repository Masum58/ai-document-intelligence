"use client";

import { useEffect, useState } from "react";
import { GitCompare, Loader2, CheckCircle2, AlertTriangle } from "lucide-react";
import {
  CrossVerifyResult,
  CrossVerifyRunResponse,
  listCrossVerifications,
  runCrossVerify,
} from "@/lib/api";

export function CrossVerifyPanel() {
  const [running, setRunning] = useState(false);
  const [lastRun, setLastRun] = useState<CrossVerifyRunResponse | null>(null);
  const [history, setHistory] = useState<CrossVerifyResult[]>([]);
  const [error, setError] = useState<string | null>(null);

  const loadHistory = async () => {
    try {
      const res = await listCrossVerifications();
      setHistory(res.items);
    } catch {
      // ignore initial empty load errors
    }
  };

  useEffect(() => {
    loadHistory();
  }, []);

  const handleRun = async (type: "pdf_pdf" | "pdf_excel") => {
    setRunning(true);
    setError(null);
    try {
      const res = await runCrossVerify(type);
      setLastRun(res);
      await loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed");
    } finally {
      setRunning(false);
    }
  };

  const rows = lastRun ? lastRun.results : history;

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Cross-Document Reconciliation
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Compare extracted PDF/image invoices against other PDFs or Excel/CSV ledgers to catch amount, tax, date, or missing record discrepancies.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={running}
              onClick={() => handleRun("pdf_excel")}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
            >
              {running ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <GitCompare className="h-3.5 w-3.5" />
              )}
              Run PDF ↔ Excel Verification
            </button>
            <button
              type="button"
              disabled={running}
              onClick={() => handleRun("pdf_pdf")}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <GitCompare className="h-3.5 w-3.5" />
              Run PDF ↔ PDF Verification
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
            {error}
          </div>
        )}

        {lastRun && (
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
              <div className="text-xs text-emerald-700">Matched</div>
              <div className="text-xl font-bold text-emerald-900">
                {lastRun.summary.matched}
              </div>
            </div>
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-3">
              <div className="text-xs text-rose-700">Discrepancies</div>
              <div className="text-xl font-bold text-rose-900">
                {lastRun.summary.mismatch}
              </div>
            </div>
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
              <div className="text-xs text-amber-700">Missing in Target</div>
              <div className="text-xl font-bold text-amber-900">
                {lastRun.summary.missing_in_target}
              </div>
            </div>
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
              <div className="text-xs text-amber-700">Missing in Source</div>
              <div className="text-xl font-bold text-amber-900">
                {lastRun.summary.missing_in_source}
              </div>
            </div>
          </div>
        )}
      </section>

      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-200 px-4 py-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
          Verification Results ({rows.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Invoice / ID</th>
                <th className="px-4 py-3">Discrepancies</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={3} className="px-4 py-8 text-center text-slate-500">
                    No cross-verification runs yet. Upload PDFs and an Excel/CSV ledger, then run verification above.
                  </td>
                </tr>
              ) : (
                rows.map((r, i) => (
                  <tr key={r.id || `${r.source_invoice_id}-${i}`}>
                    <td className="px-4 py-3">
                      {r.match_status === "matched" ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Matched
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-medium text-rose-700">
                          <AlertTriangle className="h-3.5 w-3.5" />
                          {r.match_status}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-700">
                      {r.invoice_number || r.source_invoice_id}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-700">
                      {r.discrepancies.length === 0 ? (
                        <span className="text-emerald-700">All checked fields match</span>
                      ) : (
                        <div className="space-y-1">
                          {r.discrepancies.map((d, j) => (
                            <div
                              key={j}
                              className="rounded bg-slate-100 px-2 py-1 font-mono text-[11px]"
                            >
                              {JSON.stringify(d)}
                            </div>
                          ))}
                        </div>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
