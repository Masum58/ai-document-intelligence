"use client";

import { useEffect, useState } from "react";
import { GitCompare, Loader2, CheckCircle2, AlertTriangle } from "lucide-react";
import {
  CrossVerifyResult,
  CrossVerifyRunResponse,
  DocumentSummary,
  listCrossVerifications,
  listDocuments,
  runCrossVerify,
} from "@/lib/api";

function DiscrepancyBadge({ d }: { d: Record<string, unknown> }) {
  if (typeof d.reason === "string") {
    return (
      <span className="inline-block rounded-md bg-amber-50 px-2 py-1 text-xs text-amber-800">
        {d.reason}
      </span>
    );
  }
  const field = String(d.field || "field");
  const src = d.source !== undefined ? String(d.source) : "—";
  const tgt = d.target !== undefined ? String(d.target) : "—";
  const diff = d.diff !== undefined ? ` (Diff: ${d.diff})` : "";
  return (
    <span className="inline-block rounded-md bg-rose-50 px-2.5 py-1 text-xs text-rose-800">
      <strong className="capitalize">{field.replace("_", " ")}:</strong>{" "}
      Source <strong>{src}</strong> vs Target <strong>{tgt}</strong>
      {diff}
    </span>
  );
}

export function CrossVerifyPanel() {
  const [running, setRunning] = useState(false);
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [sourceDocId, setSourceDocId] = useState("");
  const [targetDocId, setTargetDocId] = useState("");
  const [lastRun, setLastRun] = useState<CrossVerifyRunResponse | null>(null);
  const [history, setHistory] = useState<CrossVerifyResult[]>([]);
  const [error, setError] = useState<string | null>(null);

  const loadInitial = async () => {
    try {
      const [histRes, docsRes] = await Promise.all([
        listCrossVerifications(),
        listDocuments({ limit: 100 }),
      ]);
      setHistory(histRes.items);
      setDocs(docsRes.items.filter((d) => d.status !== "failed"));
    } catch {
      // ignore initial load error
    }
  };

  useEffect(() => {
    loadInitial();
  }, []);

  const handleRun = async (type: "pdf_pdf" | "pdf_excel") => {
    setRunning(true);
    setError(null);
    try {
      const res = await runCrossVerify(
        type,
        sourceDocId ? [sourceDocId] : undefined,
        targetDocId ? [targetDocId] : undefined
      );
      setLastRun(res);
      const histRes = await listCrossVerifications();
      setHistory(histRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed");
    } finally {
      setRunning(false);
    }
  };

  const rows = lastRun ? lastRun.results : history;
  const pdfOrImgDocs = docs.filter((d) =>
    ["pdf", "jpg", "jpeg", "png", "tif", "tiff"].includes(d.file_type.toLowerCase())
  );
  const sheetDocs = docs.filter((d) =>
    ["xlsx", "xls", "csv"].includes(d.file_type.toLowerCase())
  );

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Cross-Document Reconciliation (PDF ↔ PDF &amp; PDF ↔ Excel)
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                Compare extracted invoices across PDFs or against Excel/CSV ledgers to catch amount, tax, date, or missing record mismatches.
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

          {/* Optional Source vs Target Selection */}
          <div className="grid grid-cols-1 gap-3 border-t border-slate-100 pt-3 sm:grid-cols-2">
            <label className="block">
              <span className="text-xs font-medium text-slate-600">
                Source File (Optional — defaults to all PDFs/Images)
              </span>
              <select
                value={sourceDocId}
                onChange={(e) => setSourceDocId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700"
              >
                <option value="">All PDF / Image Documents ({pdfOrImgDocs.length})</option>
                {pdfOrImgDocs.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.filename} {d.primary_invoice_number ? `(#${d.primary_invoice_number})` : ""}
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="text-xs font-medium text-slate-600">
                Target File (Optional — defaults to all Spreadsheets / PDFs)
              </span>
              <select
                value={targetDocId}
                onChange={(e) => setTargetDocId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700"
              >
                <option value="">
                  All Target Files ({sheetDocs.length} sheets, {pdfOrImgDocs.length} PDFs)
                </option>
                {docs.map((d) => (
                  <option key={d.id} value={d.id}>
                    [{d.file_type.toUpperCase()}] {d.filename}
                  </option>
                ))}
              </select>
            </label>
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
                <th className="px-4 py-3">Invoice &amp; Supplier</th>
                <th className="px-4 py-3">Compared Files</th>
                <th className="px-4 py-3">Discrepancies</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center text-slate-500">
                    No cross-verification runs yet. Upload PDFs and an Excel/CSV ledger, then click Run above.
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
                          {r.match_status.replaceAll("_", " ")}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs">
                      <div className="font-semibold text-slate-900">
                        {r.invoice_number ? `#${r.invoice_number}` : "No Invoice #"}
                      </div>
                      <div className="text-slate-500">
                        {r.supplier_name || "Unknown supplier"}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      <div>
                        <span className="font-medium text-slate-800">Source:</span>{" "}
                        {r.source_filename || "—"}
                      </div>
                      <div>
                        <span className="font-medium text-slate-800">Target:</span>{" "}
                        {r.target_filename || "—"}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      {r.discrepancies.length === 0 ? (
                        <span className="text-xs font-medium text-emerald-700">
                          All checked fields match
                        </span>
                      ) : (
                        <div className="flex flex-wrap gap-1.5">
                          {r.discrepancies.map((d, j) => (
                            <DiscrepancyBadge key={j} d={d} />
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
