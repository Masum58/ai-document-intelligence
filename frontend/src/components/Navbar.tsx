"use client";

import { useEffect, useState } from "react";
import { FileCheck2, GitCompare, ExternalLink, Activity } from "lucide-react";
import { API_BASE, getHealth } from "@/lib/api";

interface NavbarProps {
  activeTab: "documents" | "cross-verify";
  onTabChange: (tab: "documents" | "cross-verify") => void;
}

export function Navbar({ activeTab, onTabChange }: NavbarProps) {
  const [healthy, setHealthy] = useState<boolean | null>(null);

  useEffect(() => {
    let mounted = true;
    const check = async () => {
      try {
        const res = await getHealth();
        if (mounted) setHealthy(res.status === "ok");
      } catch {
        if (mounted) setHealthy(false);
      }
    };
    check();
    const timer = setInterval(check, 15000);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, []);

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6">
        <div className="flex items-center gap-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-sm">
              <FileCheck2 className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight text-slate-900">
                DocIntel AI
              </h1>
              <p className="text-xs text-slate-500">
                Document Extraction &amp; Reconciliation
              </p>
            </div>
          </div>

          <nav className="flex items-center gap-1 rounded-lg bg-slate-100 p-1">
            <button
              onClick={() => onTabChange("documents")}
              className={`rounded-md px-3 py-1.5 text-sm font-medium transition ${
                activeTab === "documents"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Documents &amp; Search
            </button>
            <button
              onClick={() => onTabChange("cross-verify")}
              className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition ${
                activeTab === "cross-verify"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <GitCompare className="h-4 w-4" />
              Cross-Verify
            </button>
          </nav>
        </div>

        <div className="flex items-center gap-3 text-xs">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ${
              healthy === true
                ? "bg-emerald-50 text-emerald-700"
                : healthy === false
                ? "bg-rose-50 text-rose-700"
                : "bg-slate-100 text-slate-600"
            }`}
          >
            <Activity className="h-3.5 w-3.5" />
            {healthy === true
              ? "API Online"
              : healthy === false
              ? "API Offline"
              : "Checking..."}
          </span>

          <a
            href={`${API_BASE}/docs`}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1.5 font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900"
          >
            API Docs
            <ExternalLink className="h-3 w-3" />
          </a>

          <a
            href="http://localhost:6333/dashboard"
            target="_blank"
            rel="noreferrer"
            className="hidden items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1.5 font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900 sm:inline-flex"
          >
            Qdrant
            <ExternalLink className="h-3 w-3" />
          </a>
        </div>
      </div>
    </header>
  );
}
