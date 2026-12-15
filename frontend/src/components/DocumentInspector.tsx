"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  X,
  Save,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Plus,
  Trash2,
  History,
  Download,
  Table,
  FileText,
} from "lucide-react";
import {
  DocumentDetail,
  InvoiceRecord,
  LineItem,
  getDocumentDetail,
  getDocumentFileUrl,
  reprocessDocument,
  updateInvoice,
} from "@/lib/api";

interface DocumentInspectorProps {
  documentId: string;
  onClose: () => void;
  onUpdated: () => void;
}

interface ParsedSheet {
  name: string;
  rows: string[][];
}

function parseCsvLine(line: string): string[] {
  const result: string[] = [];
  let cur = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        cur += '"';
        i++;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === "," && !inQuotes) {
      result.push(cur);
      cur = "";
    } else {
      cur += ch;
    }
  }
  result.push(cur);
  return result;
}

function parseSpreadsheetSections(rawText: string): ParsedSheet[] {
  const sections: ParsedSheet[] = [];
  let current: ParsedSheet = { name: "Sheet 1", rows: [] };
  for (const line of rawText.split(/\r?\n/)) {
    const sheetMatch = line.match(/^---\s*(?:SHEET\s+(.+?)|CSV)\s*---$/);
    if (sheetMatch) {
      if (current.rows.length > 0) sections.push(current);
      current = { name: sheetMatch[1] || "CSV Data", rows: [] };
      continue;
    }
    if (!line.trim()) continue;
    current.rows.push(parseCsvLine(line));
  }
  if (current.rows.length > 0) sections.push(current);
  return sections;
}

export function DocumentInspector({
  documentId,
  onClose,
  onUpdated,
}: DocumentInspectorProps) {
  const [detail, setDetail] = useState<DocumentDetail | null>(null);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [sheetIdx, setSheetIdx] = useState(0);
  const [showRawText, setShowRawText] = useState(false);
  const [form, setForm] = useState<Partial<InvoiceRecord>>({});
  const [lineItems, setLineItems] = useState<LineItem[]>([]);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    try {
      const data = await getDocumentDetail(documentId);
      setDetail(data);
      if (data.invoices.length > 0) {
        const inv = data.invoices[Math.min(selectedIdx, data.invoices.length - 1)];
        setForm({ ...inv });
        setLineItems(inv.line_items.map((li) => ({ ...li })));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load document");
    }
  }, [documentId, selectedIdx]);

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  const parsedSheets = useMemo(() => {
    if (!detail?.raw_text) return [];
    const ext = detail.file_type.toLowerCase();
    if (!["csv", "xlsx", "xls"].includes(ext)) return [];
    return parseSpreadsheetSections(detail.raw_text);
  }, [detail]);

  const selectInvoice = (idx: number) => {
    if (!detail) return;
    setSelectedIdx(idx);
    const inv = detail.invoices[idx];
    setForm({ ...inv });
    setLineItems(inv.line_items.map((li) => ({ ...li })));
    setMsg(null);
    setError(null);
  };

  const toNumOrNull = (val: unknown) => {
    if (val === "" || val === null || val === undefined) return null;
    const n = Number(val);
    return Number.isNaN(n) ? null : n;
  };

  const handleSave = async () => {
    if (!detail || !detail.invoices[selectedIdx]) return;
    const inv = detail.invoices[selectedIdx];
    setSaving(true);
    setMsg(null);
    setError(null);
    try {
      const updated = await updateInvoice(inv.id, {
        invoice_number: form.invoice_number || null,
        invoice_date: form.invoice_date || null,
        supplier_name: form.supplier_name || null,
        customer_name: form.customer_name || null,
        carrier_name: form.carrier_name || null,
        currency: form.currency || null,
        subtotal: toNumOrNull(form.subtotal),
        tax: toNumOrNull(form.tax),
        shipping: toNumOrNull(form.shipping),
        discount: toNumOrNull(form.discount),
        total: toNumOrNull(form.total),
        line_items: lineItems.map((li) => ({
          description: li.description || null,
          quantity: toNumOrNull(li.quantity),
          unit_price: toNumOrNull(li.unit_price),
          amount: toNumOrNull(li.amount),
        })),
      });
      setMsg(
        updated.validation_status === "ok"
          ? "Saved & validated — all checks pass."
          : "Saved & re-validated — review remaining issues below."
      );
      await loadDetail();
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const handleReprocess = async () => {
    await reprocessDocument(documentId);
    onUpdated();
    onClose();
  };

  const fileUrl = getDocumentFileUrl(documentId);
  const currentInvoice = detail?.invoices[selectedIdx];
  const ext = detail?.file_type.toLowerCase() || "";
  const isImage = ["png", "jpg", "jpeg"].includes(ext);
  const isPdf = ext === "pdf";
  const isSheet = ["csv", "xlsx", "xls"].includes(ext);
  const activeSheet = parsedSheets[Math.min(sheetIdx, Math.max(0, parsedSheets.length - 1))];
  const allMissing =
    currentInvoice &&
    !currentInvoice.invoice_number &&
    !currentInvoice.supplier_name &&
    currentInvoice.total === null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm">
      <div className="flex h-[90vh] w-full max-w-7xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              {detail?.filename || "Loading document..."}
            </h2>
            {detail && (
              <p className="text-xs text-slate-500">
                Status: <strong className="uppercase">{detail.status}</strong> • Pages/Sheets:{" "}
                {detail.pages_total} • Invoices: {detail.invoices.length}
                {detail.ocr_confidence !== null && ` • OCR Conf: ${detail.ocr_confidence}%`}
              </p>
            )}
          </div>
          <div className="flex items-center gap-2">
            <a
              href={fileUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              Original File
            </a>
            <button
              type="button"
              onClick={handleReprocess}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Reprocess
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {!detail ? (
          <div className="flex flex-1 items-center justify-center text-sm text-slate-500">
            Loading document details...
          </div>
        ) : (
          <div className="grid flex-1 grid-cols-1 overflow-hidden lg:grid-cols-2">
            {/* Left: Original Document / Spreadsheet Table Preview */}
            <div className="flex flex-col overflow-y-auto border-b border-slate-200 bg-slate-50 p-4 lg:border-b-0 lg:border-r">
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Source Document Preview
                </h3>
                {detail.raw_text && isSheet && (
                  <button
                    type="button"
                    onClick={() => setShowRawText((v) => !v)}
                    className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-100"
                  >
                    {showRawText ? (
                      <>
                        <Table className="h-3 w-3" /> Table View
                      </>
                    ) : (
                      <>
                        <FileText className="h-3 w-3" /> Raw Text
                      </>
                    )}
                  </button>
                )}
              </div>

              {isPdf ? (
                <iframe
                  src={fileUrl}
                  title={detail.filename}
                  className="h-96 w-full rounded-lg border border-slate-200 bg-white lg:h-[52vh]"
                />
              ) : isImage ? (
                <img
                  src={fileUrl}
                  alt={detail.filename}
                  className="max-h-[52vh] w-full rounded-lg border border-slate-200 bg-white object-contain"
                />
              ) : isSheet && parsedSheets.length > 0 && !showRawText ? (
                <div className="space-y-2">
                  {parsedSheets.length > 1 && (
                    <div className="flex flex-wrap gap-1.5">
                      {parsedSheets.map((s, i) => (
                        <button
                          key={s.name}
                          type="button"
                          onClick={() => setSheetIdx(i)}
                          className={`rounded-md border px-2.5 py-1 text-xs font-medium ${
                            i === sheetIdx
                              ? "border-indigo-600 bg-indigo-50 text-indigo-700"
                              : "border-slate-200 bg-white text-slate-600"
                          }`}
                        >
                          {s.name} ({s.rows.length})
                        </button>
                      ))}
                    </div>
                  )}
                  {activeSheet && (
                    <div className="max-h-[62vh] overflow-auto rounded-lg border border-slate-200 bg-white">
                      <table className="w-full border-collapse text-left text-xs">
                        <tbody>
                          {activeSheet.rows.slice(0, 80).map((row, rIdx) => (
                            <tr
                              key={rIdx}
                              className={
                                rIdx === 0
                                  ? "bg-slate-100 font-semibold text-slate-800"
                                  : "border-t border-slate-100 hover:bg-slate-50"
                              }
                            >
                              {row.map((cell, cIdx) => (
                                <td
                                  key={cIdx}
                                  className="border-r border-slate-100 px-2.5 py-1.5 whitespace-nowrap"
                                >
                                  {cell || <span className="text-slate-300">—</span>}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              ) : (
                <div className="rounded-lg border border-slate-200 bg-white p-4 text-xs text-slate-600">
                  Inline preview unavailable for `.{detail.file_type}`. Use{" "}
                  <strong>Original File</strong> above to download, or inspect extracted text below.
                </div>
              )}

              {detail.raw_text && (!isSheet || showRawText) && (
                <div className="mt-4">
                  <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Extracted / OCR Source Text
                  </h4>
                  <pre className="max-h-60 overflow-auto rounded-lg border border-slate-200 bg-white p-3 font-mono text-xs text-slate-700 whitespace-pre-wrap">
                    {detail.raw_text}
                  </pre>
                </div>
              )}
            </div>

            {/* Right: Editable Extracted Invoice + Validation + Audit Trail */}
            <div className="flex flex-col gap-5 overflow-y-auto p-5">
              {detail.error_message && (
                <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
                  <strong>Processing Error:</strong> {detail.error_message}
                </div>
              )}

              {allMissing && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                  <strong>No Invoice Fields Found:</strong> AI did not invent values because this file does not appear to contain standard invoice fields (check the left preview). If it is an invoice, enter the values below and save; otherwise you can delete it.
                </div>
              )}

              {detail.invoices.length > 1 && (
                <div className="flex flex-wrap gap-1.5">
                  {detail.invoices.map((inv, idx) => (
                    <button
                      key={inv.id}
                      type="button"
                      onClick={() => selectInvoice(idx)}
                      className={`rounded-md border px-2.5 py-1 text-xs font-medium ${
                        idx === selectedIdx
                          ? "border-indigo-600 bg-indigo-50 text-indigo-700"
                          : "border-slate-200 bg-white text-slate-600"
                      }`}
                    >
                      #{idx + 1}: {inv.invoice_number || "No #"} (p.{inv.page_start})
                    </button>
                  ))}
                </div>
              )}

              {currentInvoice && (
                <>
                  {/* Validation Issues */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                        Validation &amp; Grounding Checks
                      </h3>
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ${
                          currentInvoice.validation_status === "ok"
                            ? "bg-emerald-50 text-emerald-700"
                            : "bg-amber-50 text-amber-800"
                        }`}
                      >
                        {currentInvoice.validation_status === "ok" ? (
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        ) : (
                          <AlertTriangle className="h-3.5 w-3.5" />
                        )}
                        {currentInvoice.validation_status}
                      </span>
                    </div>

                    {currentInvoice.issues.length === 0 ? (
                      <div className="rounded-lg bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
                        No validation errors or warnings.
                      </div>
                    ) : (
                      <ul className="space-y-1.5">
                        {currentInvoice.issues.map((issue) => (
                          <li
                            key={issue.id}
                            className={`rounded-lg px-3 py-2 text-xs ${
                              issue.severity === "error"
                                ? "bg-rose-50 text-rose-800"
                                : "bg-amber-50 text-amber-800"
                            }`}
                          >
                            <span className="font-semibold uppercase">[{issue.code}]</span>{" "}
                            {issue.message}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {/* Manual Correction Form */}
                  <div className="space-y-3">
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      Extracted Invoice Fields (Editable)
                    </h3>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      {(
                        [
                          ["invoice_number", "Invoice Number", "text"],
                          ["invoice_date", "Invoice Date (YYYY-MM-DD)", "text"],
                          ["supplier_name", "Supplier", "text"],
                          ["customer_name", "Customer (Bill To)", "text"],
                          ["carrier_name", "Carrier", "text"],
                          ["currency", "Currency (ISO)", "text"],
                          ["subtotal", "Subtotal", "number"],
                          ["tax", "Tax", "number"],
                          ["shipping", "Shipping", "number"],
                          ["discount", "Discount", "number"],
                          ["total", "Total", "number"],
                        ] as const
                      ).map(([field, label, type]) => (
                        <label key={field} className="block">
                          <span className="text-xs font-medium text-slate-600">{label}</span>
                          <input
                            type={type}
                            step="0.01"
                            value={(form[field] as string | number | null) ?? ""}
                            onChange={(e) =>
                              setForm((prev) => ({
                                ...prev,
                                [field]: e.target.value === "" ? null : e.target.value,
                              }))
                            }
                            className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
                          />
                        </label>
                      ))}
                    </div>
                  </div>

                  {/* Line Items */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                        Line Items ({lineItems.length})
                      </h3>
                      <button
                        type="button"
                        onClick={() =>
                          setLineItems((prev) => [
                            ...prev,
                            { description: "", quantity: 1, unit_price: 0, amount: 0 },
                          ])
                        }
                        className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-800"
                      >
                        <Plus className="h-3.5 w-3.5" /> Add Row
                      </button>
                    </div>
                    <div className="space-y-2">
                      {lineItems.map((li, idx) => (
                        <div
                          key={idx}
                          className="grid grid-cols-12 items-center gap-2 rounded-lg border border-slate-200 p-2"
                        >
                          <input
                            type="text"
                            placeholder="Description"
                            value={li.description ?? ""}
                            onChange={(e) =>
                              setLineItems((prev) =>
                                prev.map((row, i) =>
                                  i === idx ? { ...row, description: e.target.value } : row
                                )
                              )
                            }
                            className="col-span-5 rounded border border-slate-200 px-2 py-1 text-xs"
                          />
                          <input
                            type="number"
                            placeholder="Qty"
                            value={li.quantity ?? ""}
                            onChange={(e) =>
                              setLineItems((prev) =>
                                prev.map((row, i) =>
                                  i === idx
                                    ? { ...row, quantity: toNumOrNull(e.target.value) }
                                    : row
                                )
                              )
                            }
                            className="col-span-2 rounded border border-slate-200 px-2 py-1 text-xs"
                          />
                          <input
                            type="number"
                            step="0.01"
                            placeholder="Price"
                            value={li.unit_price ?? ""}
                            onChange={(e) =>
                              setLineItems((prev) =>
                                prev.map((row, i) =>
                                  i === idx
                                    ? { ...row, unit_price: toNumOrNull(e.target.value) }
                                    : row
                                )
                              )
                            }
                            className="col-span-2 rounded border border-slate-200 px-2 py-1 text-xs"
                          />
                          <input
                            type="number"
                            step="0.01"
                            placeholder="Amount"
                            value={li.amount ?? ""}
                            onChange={(e) =>
                              setLineItems((prev) =>
                                prev.map((row, i) =>
                                  i === idx
                                    ? { ...row, amount: toNumOrNull(e.target.value) }
                                    : row
                                )
                              )
                            }
                            className="col-span-2 rounded border border-slate-200 px-2 py-1 text-xs"
                          />
                          <button
                            type="button"
                            onClick={() =>
                              setLineItems((prev) => prev.filter((_, i) => i !== idx))
                            }
                            className="col-span-1 flex justify-center text-slate-400 hover:text-rose-600"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>

                  {error && (
                    <div className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
                      {error}
                    </div>
                  )}
                  {msg && (
                    <div className="rounded-lg bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
                      {msg}
                    </div>
                  )}

                  <div className="flex justify-end">
                    <button
                      type="button"
                      disabled={saving}
                      onClick={handleSave}
                      className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
                    >
                      <Save className="h-3.5 w-3.5" />
                      {saving ? "Saving..." : "Save Corrections & Re-validate"}
                    </button>
                  </div>
                </>
              )}

              {/* Processing History */}
              <div className="border-t border-slate-200 pt-4">
                <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <History className="h-3.5 w-3.5" />
                  Processing &amp; Audit History
                </h3>
                <div className="space-y-1.5">
                  {detail.history.map((h) => (
                    <div
                      key={h.id}
                      className="rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-xs text-slate-700"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-slate-900">
                          {h.event_type} ({h.actor})
                        </span>
                        <span className="text-slate-400">
                          {new Date(h.created_at).toLocaleString()}
                        </span>
                      </div>
                      {h.details && (
                        <pre className="mt-1 overflow-x-auto text-[11px] text-slate-600">
                          {JSON.stringify(h.details)}
                        </pre>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
