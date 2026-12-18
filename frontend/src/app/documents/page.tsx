"use client";

import Link from "next/link";
import { useState } from "react";
import { ChevronLeft, ChevronRight, FileStack, RotateCcw, Search, UploadCloud } from "lucide-react";
import { api, qs, useApi } from "@/lib/api";
import { bytes, duration, relativeTime } from "@/lib/format";
import type { DocumentList } from "@/lib/types";
import { useToast } from "@/components/Toast";
import { Empty, ErrorBox, FileBadge, PageHeader, Progress, Segmented, Skeleton, StatusPill } from "@/components/ui";

const FILTERS = [
  { value: "", label: "All" },
  { value: "processing", label: "Processing" },
  { value: "needs_review", label: "Needs review" },
  { value: "completed", label: "Verified" },
  { value: "failed", label: "Failed" },
];
const PAGE = 25;

export default function DocumentsPage() {
  const toast = useToast();
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [term, setTerm] = useState("");
  const [offset, setOffset] = useState(0);
  const { data, error, loading, reload } = useApi<DocumentList>(
    `/documents${qs({ status, q: term, limit: PAGE, offset })}`,
    { interval: 2500, shouldPoll: (d) => !d || d.items.some((x) => x.status === "queued" || x.status === "processing") },
  );

  async function retryFailed() {
    try {
      const res = await api<{ queued: string[] }>("/jobs/reprocess-failed", { method: "POST" });
      toast("ok", res.queued.length ? `${res.queued.length} failed document(s) re-queued` : "No failed documents");
      void reload();
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Could not re-queue");
    }
  }

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Documents"
        actions={
          <>
            <button className="btn btn-ghost" onClick={retryFailed}>
              <RotateCcw className="h-4 w-4" /> Retry failed
            </button>
            <Link href="/upload" className="btn btn-primary">
              <UploadCloud className="h-4 w-4" /> Upload
            </Link>
          </>
        }
      >
        Every file you have uploaded, with live processing status.
      </PageHeader>

      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Segmented
          id="doc-status"
          label="Filter by status"
          items={FILTERS}
          value={status}
          onChange={(v) => {
            setStatus(v);
            setOffset(0);
          }}
        />
        <form
          className="relative ml-auto w-full sm:w-72"
          onSubmit={(e) => {
            e.preventDefault();
            setTerm(query.trim());
            setOffset(0);
          }}
        >
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
          <input className="field !pl-9" placeholder="Filter by file name" value={query} onChange={(e) => setQuery(e.target.value)} maxLength={200} />
        </form>
      </div>

      {error && <ErrorBox message={error.message} onRetry={reload} />}

      <div className="card overflow-hidden">
        {loading && !data ? (
          <div className="space-y-2 p-5">
            {[0, 1, 2, 3, 4].map((i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        ) : data && data.items.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <thead>
                <tr className="border-b border-line bg-paper/60 text-left">
                  <th className="label px-5 py-3">File</th>
                  <th className="label px-3 py-3">Status</th>
                  <th className="label px-3 py-3 text-right">Pages</th>
                  <th className="label px-3 py-3 text-right">Invoices</th>
                  <th className="label hidden px-3 py-3 text-right xl:table-cell">Time</th>
                  <th className="label px-5 py-3 text-right">Uploaded</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((d) => (
                  <tr key={d.id} className="border-b border-line last:border-0 hover:bg-paper/70">
                    <td className="px-5 py-3">
                      <Link href={`/documents/${d.id}`} className="flex items-center gap-3">
                        <FileBadge type={d.file_type} />
                        <div className="min-w-0">
                          <div className="max-w-[320px] truncate font-semibold text-ink hover:text-accent-ink">{d.original_filename}</div>
                          <div className="text-xs text-muted">{bytes(d.size_bytes)}</div>
                        </div>
                      </Link>
                    </td>
                    <td className="w-56 px-3 py-3">
                      {d.status === "queued" || d.status === "processing" ? (
                        <Progress value={d.progress} status={d.status} stage={d.stage} />
                      ) : (
                        <div className="flex flex-col items-start gap-1">
                          <StatusPill status={d.status} />
                          {d.status === "failed" && d.error_message && (
                            <span className="max-w-[200px] truncate text-xs text-bad" title={d.error_message}>
                              {d.error_message}
                            </span>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="num whitespace-nowrap px-3 py-3 text-right">
                      {d.page_count ?? (d.sheet_count ? `${d.sheet_count} sheet${d.sheet_count === 1 ? "" : "s"}` : "—")}
                      {d.ocr_pages > 0 && <div className="text-[10px] font-sans font-semibold text-muted">{d.ocr_pages} OCR</div>}
                    </td>
                    <td className="num whitespace-nowrap px-3 py-3 text-right">
                      {d.invoice_count}
                      {d.review_count > 0 && (
                        <span className="ml-1.5 whitespace-nowrap rounded-full bg-warn-soft px-2 py-0.5 font-sans text-[11px] font-bold text-warn" title={`${d.review_count} need review`}>
                          {d.review_count} to review
                        </span>
                      )}
                    </td>
                    <td className="num hidden px-3 py-3 text-right text-ink-2 xl:table-cell">{duration(d.processing_ms)}</td>
                    <td className="px-5 py-3 text-right text-xs text-muted">{relativeTime(d.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-6">
            <Empty icon={FileStack} title={term || status ? "No matching documents" : "No documents yet"}>
              {term || status ? "Try a different filter." : "Uploaded files will appear here."}
            </Empty>
          </div>
        )}
      </div>

      {data && data.total > PAGE && (
        <div className="mt-4 flex items-center justify-end gap-3 text-sm">
          <span className="text-muted">
            <span className="num">{offset + 1}</span>–<span className="num">{Math.min(offset + PAGE, data.total)}</span> of{" "}
            <span className="num">{data.total}</span>
          </span>
          <button className="btn btn-ghost !p-2" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} aria-label="Previous page">
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button className="btn btn-ghost !p-2" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)} aria-label="Next page">
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      )}
    </div>
  );
}
