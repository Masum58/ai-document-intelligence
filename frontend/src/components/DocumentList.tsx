"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Search,
  Sparkles,
  RefreshCw,
  Trash2,
  Eye,
  AlertTriangle,
  CheckCircle2,
  Clock,
  XCircle,
  Loader2,
  SlidersHorizontal,
  Files,
} from "lucide-react";
import {
  DocumentSummary,
  SemanticHit,
  StatusCounts,
  deleteDocument,
  listDocuments,
  reprocessDocument,
  semanticSearch,
} from "@/lib/api";

interface DocumentListProps {
  refreshSignal: number;
  onInspect: (documentId: string) => void;
}

function StatusBadge({ status }: { status: string }) {
  switch (status) {
    case "completed":
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
          <CheckCircle2 className="h-3.5 w-3.5" />
          Completed
        </span>
      );
    case "needs_review":
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-800">
          <AlertTriangle className="h-3.5 w-3.5" />
          Needs Review
        </span>
      );
    case "failed":
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-medium text-rose-700">
          <XCircle className="h-3.5 w-3.5" />
          Failed
        </span>
      );
    case "processing":
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          Processing
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
          <Clock className="h-3.5 w-3.5" />
          Queued
        </span>
      );
  }
}

export function DocumentList({ refreshSignal, onInspect }: DocumentListProps) {
  const [mode, setMode] = useState<"keyword" | "semantic">("keyword");
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [showFilters, setShowFilters] = useState(false);
  const [supplierFilter, setSupplierFilter] = useState("");
  const [minTotal, setMinTotal] = useState("");
  const [maxTotal, setMaxTotal] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [counts, setCounts] = useState<StatusCounts>({
    all: 0,
    completed: 0,
    needs_review: 0,
    processing: 0,
    queued: 0,
    failed: 0,
  });
  const [semanticHits, setSemanticHits] = useState<SemanticHit[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (mode === "semantic" && query.trim().length >= 2) {
        const res = await semanticSearch({
          q: query.trim(),
          status: statusFilter || undefined,
          doc_type: typeFilter || undefined,
          supplier_name: supplierFilter.trim() || undefined,
          limit: 20,
        });
        setSemanticHits(res.results);
      } else {
        const res = await listDocuments({
          q: query.trim() || undefined,
          status: statusFilter || undefined,
          file_type: typeFilter || undefined,
          supplier: supplierFilter.trim() || undefined,
          min_total: minTotal || undefined,
          max_total: maxTotal || undefined,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
          limit: 50,
        });
        setDocs(res.items);
        setTotal(res.total);
        if (res.status_counts) {
          setCounts(res.status_counts);
        }
        setSemanticHits([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents");
    } finally {
      setLoading(false);
    }
  }, [
    mode,
    query,
    statusFilter,
    typeFilter,
    supplierFilter,
    minTotal,
    maxTotal,
    dateFrom,
    dateTo,
  ]);

  useEffect(() => {
    fetchList();
  }, [fetchList, refreshSignal]);

  useEffect(() => {
    const hasActive = docs.some(
      (d) => d.status === "queued" || d.status === "processing"
    );
    if (!hasActive || mode === "semantic") return;
    const timer = setInterval(fetchList, 2000);
    return () => clearInterval(timer);
  }, [docs, mode, fetchList]);

  const handleReprocess = async (id: string) => {
    try {
      await reprocessDocument(id);
      fetchList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reprocess failed");
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await deleteDocument(id);
      fetchList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  const kpiCards = [
    {
      label: "All Documents",
      value: counts.all,
      filter: "",
      icon: Files,
      style: "border-slate-200 bg-white text-slate-900",
      activeRing: "ring-2 ring-indigo-500",
    },
    {
      label: "Completed (Verified)",
      value: counts.completed,
      filter: "completed",
      icon: CheckCircle2,
      style: "border-emerald-200 bg-emerald-50/70 text-emerald-900",
      activeRing: "ring-2 ring-emerald-500",
    },
    {
      label: "Needs Review",
      value: counts.needs_review,
      filter: "needs_review",
      icon: AlertTriangle,
      style: "border-amber-200 bg-amber-50/70 text-amber-900",
      activeRing: "ring-2 ring-amber-500",
    },
    {
      label: "Failed Jobs",
      value: counts.failed,
      filter: "failed",
      icon: XCircle,
      style: "border-rose-200 bg-rose-50/70 text-rose-900",
      activeRing: "ring-2 ring-rose-500",
    },
  ];

  return (
    <div className="space-y-4">
      {/* KPI Summary Cards */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {kpiCards.map((card) => {
          const Icon = card.icon;
          const active = statusFilter === card.filter;
          return (
            <button
              key={card.label}
              type="button"
              onClick={() => setStatusFilter(card.filter)}
              className={`flex items-center justify-between rounded-xl border p-4 text-left shadow-sm transition hover:shadow ${
                card.style
              } ${active ? card.activeRing : ""}`}
            >
              <div>
                <div className="text-xs font-medium opacity-75">{card.label}</div>
                <div className="mt-1 text-2xl font-bold">{card.value}</div>
              </div>
              <Icon className="h-6 w-6 opacity-60" />
            </button>
          );
        })}
      </div>

      {/* Search & Table Card */}
      <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="space-y-3 border-b border-slate-200 p-4">
          <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex flex-1 items-center gap-2">
              <div className="inline-flex rounded-lg bg-slate-100 p-1">
                <button
                  type="button"
                  onClick={() => setMode("keyword")}
                  className={`flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium ${
                    mode === "keyword"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-600"
                  }`}
                >
                  <Search className="h-3.5 w-3.5" />
                  Keyword
                </button>
                <button
                  type="button"
                  onClick={() => setMode("semantic")}
                  className={`flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium ${
                    mode === "semantic"
                      ? "bg-white text-indigo-700 shadow-sm"
                      : "text-slate-600"
                  }`}
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  Semantic AI
                </button>
              </div>

              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && fetchList()}
                placeholder={
                  mode === "semantic"
                    ? "Search by meaning (e.g. computer accessories, office furniture)..."
                    : "Search filename, invoice #, supplier, customer, or text..."
                }
                className="w-full rounded-lg border border-slate-200 px-3 py-1.5 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700"
              >
                <option value="">All Statuses</option>
                <option value="completed">Completed</option>
                <option value="needs_review">Needs Review</option>
                <option value="processing">Processing</option>
                <option value="queued">Queued</option>
                <option value="failed">Failed</option>
              </select>

              <select
                value={typeFilter}
                onChange={(e) => setTypeFilter(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700"
              >
                <option value="">All Formats</option>
                <option value="pdf">PDF</option>
                <option value="jpg">JPG</option>
                <option value="png">PNG</option>
                <option value="tiff">TIFF</option>
                <option value="xlsx">XLSX</option>
                <option value="xls">XLS</option>
                <option value="csv">CSV</option>
              </select>

              <button
                type="button"
                onClick={() => setShowFilters((v) => !v)}
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
                  showFilters
                    ? "border-indigo-300 bg-indigo-50 text-indigo-700"
                    : "border-slate-200 text-slate-700 hover:bg-slate-50"
                }`}
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                Filters
              </button>

              <button
                type="button"
                onClick={fetchList}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
                Refresh
              </button>
            </div>
          </div>

          {showFilters && (
            <div className="grid grid-cols-2 gap-2 border-t border-slate-100 pt-3 sm:grid-cols-5">
              <input
                type="text"
                value={supplierFilter}
                onChange={(e) => setSupplierFilter(e.target.value)}
                placeholder="Supplier name"
                className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
              />
              <input
                type="number"
                value={minTotal}
                onChange={(e) => setMinTotal(e.target.value)}
                placeholder="Min total ($)"
                className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
              />
              <input
                type="number"
                value={maxTotal}
                onChange={(e) => setMaxTotal(e.target.value)}
                placeholder="Max total ($)"
                className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
              />
              <input
                type="date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                title="Invoice date from"
                className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
              />
              <input
                type="date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                title="Invoice date to"
                className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
              />
            </div>
          )}
        </div>

        {error && (
          <div className="border-b border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-700">
            {error}
          </div>
        )}

        {mode === "semantic" && query.trim().length >= 2 ? (
          <div className="divide-y divide-slate-100">
            <div className="bg-indigo-50/40 px-4 py-2 text-xs font-medium text-indigo-800">
              Semantic AI Matches ({semanticHits.length}) — ranked by meaning similarity in Qdrant
            </div>
            {semanticHits.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500">
                No semantic matches found.
              </div>
            ) : (
              semanticHits.map((hit) => (
                <div
                  key={hit.id}
                  className="flex items-center justify-between gap-4 px-4 py-3 hover:bg-slate-50"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-indigo-100 px-2 py-0.5 text-xs font-semibold text-indigo-800">
                        {(hit.score * 100).toFixed(1)}% match
                      </span>
                      <span className="font-medium text-slate-900">
                        {hit.payload.filename}
                      </span>
                      {hit.payload.invoice_number && (
                        <span className="text-xs font-medium text-slate-600">
                          #{hit.payload.invoice_number}
                        </span>
                      )}
                      <StatusBadge status={hit.payload.status} />
                    </div>
                    <p className="mt-1 truncate text-xs text-slate-600">
                      {hit.payload.supplier_name || "Unknown supplier"} •{" "}
                      {hit.payload.total !== null
                        ? `${hit.payload.total} ${hit.payload.currency}`
                        : "No total"}{" "}
                      — {hit.payload.snippet}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onInspect(hit.payload.document_id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-white"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    Inspect
                  </button>
                </div>
              ))
            )}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3">Document ({total})</th>
                  <th className="px-4 py-3">Invoice &amp; Supplier</th>
                  <th className="px-4 py-3">Total</th>
                  <th className="px-4 py-3">Status &amp; Progress</th>
                  <th className="px-4 py-3">Time</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {docs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-10 text-center text-slate-500">
                      No documents match this filter. Upload files above or clear filters.
                    </td>
                  </tr>
                ) : (
                  docs.map((doc) => {
                    const pct =
                      doc.pages_total > 0
                        ? Math.round((doc.pages_processed / doc.pages_total) * 100)
                        : 0;
                    return (
                      <tr key={doc.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => onInspect(doc.id)}
                              className="font-medium text-slate-900 hover:text-indigo-600"
                            >
                              {doc.filename}
                            </button>
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-600">
                              {doc.file_type}
                            </span>
                          </div>
                          {doc.top_issue && (
                            <p
                              className={`mt-1 max-w-md truncate text-xs ${
                                doc.status === "failed"
                                  ? "text-rose-600"
                                  : "text-amber-700"
                              }`}
                            >
                              {doc.top_issue}
                            </p>
                          )}
                        </td>
                        <td className="px-4 py-3 text-xs">
                          {doc.invoice_count === 0 ? (
                            <span className="text-slate-400">No invoice extracted</span>
                          ) : (
                            <div>
                              <div className="font-medium text-slate-800">
                                {doc.primary_invoice_number
                                  ? `#${doc.primary_invoice_number}`
                                  : "Missing #"}
                                {doc.invoice_count > 1 && (
                                  <span className="ml-1.5 rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-700">
                                    +{doc.invoice_count - 1} more
                                  </span>
                                )}
                              </div>
                              <div className="text-slate-500">
                                {doc.primary_supplier || "Unknown supplier"}
                              </div>
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3 font-medium text-slate-800">
                          {doc.primary_total !== null
                            ? `${doc.primary_total.toFixed(2)} ${
                                doc.primary_currency || ""
                              }`
                            : "—"}
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex flex-col gap-1">
                            <StatusBadge status={doc.status} />
                            {(doc.status === "processing" || doc.pages_total > 1) && (
                              <div className="flex items-center gap-2 text-xs text-slate-500">
                                <div className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-200">
                                  <div
                                    className="h-full bg-indigo-600 transition-all"
                                    style={{ width: `${pct}%` }}
                                  />
                                </div>
                                <span>
                                  {doc.pages_processed}/{doc.pages_total}p
                                </span>
                              </div>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-xs text-slate-600">
                          {doc.processing_seconds !== null
                            ? `${doc.processing_seconds}s`
                            : "—"}
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => onInspect(doc.id)}
                              className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-white"
                            >
                              <Eye className="h-3.5 w-3.5" />
                              Inspect
                            </button>
                            {(doc.status === "failed" || doc.status === "needs_review") && (
                              <button
                                type="button"
                                onClick={() => handleReprocess(doc.id)}
                                title="Reprocess document"
                                className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-white"
                              >
                                <RefreshCw className="h-3.5 w-3.5" />
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => handleDelete(doc.id)}
                              title="Delete document"
                              className="inline-flex items-center rounded-md border border-slate-200 px-2 py-1 text-xs text-slate-500 hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
