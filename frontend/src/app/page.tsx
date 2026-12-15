"use client";

import { useState } from "react";
import { Navbar } from "@/components/Navbar";
import { UploadDropzone } from "@/components/UploadDropzone";
import { DocumentList } from "@/components/DocumentList";
import { DocumentInspector } from "@/components/DocumentInspector";
import { CrossVerifyPanel } from "@/components/CrossVerifyPanel";

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<"documents" | "cross-verify">("documents");
  const [refreshSignal, setRefreshSignal] = useState(0);
  const [inspectDocId, setInspectDocId] = useState<string | null>(null);

  const triggerRefresh = () => setRefreshSignal((n) => n + 1);

  return (
    <div className="min-h-screen bg-slate-50">
      <Navbar activeTab={activeTab} onTabChange={setActiveTab} />

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        {activeTab === "documents" ? (
          <>
            <UploadDropzone onUploaded={triggerRefresh} />
            <DocumentList
              refreshSignal={refreshSignal}
              onInspect={(id) => setInspectDocId(id)}
            />
          </>
        ) : (
          <CrossVerifyPanel />
        )}
      </main>

      {inspectDocId && (
        <DocumentInspector
          documentId={inspectDocId}
          onClose={() => setInspectDocId(null)}
          onUpdated={triggerRefresh}
        />
      )}
    </div>
  );
}
