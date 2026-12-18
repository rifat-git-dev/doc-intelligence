"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  CircleDashed,
  CircleX,
  Download,
  FileSearch,
  FileText,
  RotateCcw,
  Trash2,
} from "lucide-react";
import { api, API_BASE, useApi } from "@/lib/api";
import { bytes, duration, relativeTime, STAGE_LABELS } from "@/lib/format";
import type { DocumentDetail, Invoice, PageText, ProcessingEvent } from "@/lib/types";
import { InvoiceEditor } from "@/components/InvoiceEditor";
import { useToast } from "@/components/Toast";
import { Empty, ErrorBox, FileBadge, Progress, Segmented, Skeleton, StatusPill } from "@/components/ui";

type Tab = "preview" | "text" | "timeline";

export function DocumentView() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const toast = useToast();
  const [tab, setTab] = useState<Tab>("preview");
  const [busy, setBusy] = useState(false);
  const doc = useApi<DocumentDetail>(`/documents/${id}`, {
    interval: 1500,
    shouldPoll: (d) => !d || d.status === "queued" || d.status === "processing",
  });
  const d = doc.data;
  const running = d?.status === "queued" || d?.status === "processing";

  async function reprocess() {
    if (!d) return;
    if (d.invoices.some((i) => i.is_corrected) && !window.confirm("Reprocessing replaces the extracted data, including your corrections. Continue?")) return;
    setBusy(true);
    try {
      await api(`/documents/${id}/reprocess`, { method: "POST" });
      toast("ok", "Document re-queued");
      await doc.reload();
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Could not reprocess");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!window.confirm("Delete this document and all extracted data? This cannot be undone.")) return;
    setBusy(true);
    try {
      await api(`/documents/${id}`, { method: "DELETE" });
      toast("ok", "Document deleted");
      router.push("/documents");
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Could not delete");
      setBusy(false);
    }
  }

  function onSaved(updated: Invoice) {
    doc.setData((prev) => (prev ? { ...prev, invoices: prev.invoices.map((i) => (i.id === updated.id ? updated : i)) } : prev));
    void doc.reload();
  }

  if (doc.error && !d) {
    return (
      <div className="mx-auto max-w-6xl">
        <BackLink />
        <ErrorBox message={doc.error.status === 404 ? "This document does not exist or was deleted." : doc.error.message} onRetry={doc.reload} />
      </div>
    );
  }
  if (!d) {
    return (
      <div className="mx-auto max-w-6xl space-y-4">
        <BackLink />
        <Skeleton className="h-24" />
        <Skeleton className="h-96" />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1400px]">
      <BackLink />
      <header className="mb-6 flex flex-wrap items-start gap-4">
        <FileBadge type={d.file_type} />
        <div className="min-w-0 flex-1">
          <h1 className="break-all font-display text-2xl leading-tight md:text-3xl">{d.original_filename}</h1>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
            <StatusPill status={d.status} />
            <span>{bytes(d.size_bytes)}</span>
            {d.page_count !== null && (
              <span>
                <span className="num">{d.page_count}</span> page{d.page_count === 1 ? "" : "s"}
                {d.ocr_pages > 0 && (
                  <>
                    {" "}
                    (<span className="num">{d.ocr_pages}</span> via OCR)
                  </>
                )}
              </span>
            )}
            {d.sheet_count !== null && (
              <span>
                <span className="num">{d.sheet_count}</span> sheet{d.sheet_count === 1 ? "" : "s"}
              </span>
            )}
            <span>Processed in {duration(d.processing_ms)}</span>
            <span>Uploaded {relativeTime(d.created_at)}</span>
          </div>
        </div>
        <div className="flex gap-2">
          <a className="btn btn-ghost" href={`${API_BASE}/documents/${id}/file`} download={d.original_filename}>
            <Download className="h-4 w-4" /> Original
          </a>
          <button className="btn btn-ghost" onClick={reprocess} disabled={busy || running}>
            <RotateCcw className="h-4 w-4" /> Reprocess
          </button>
          <button className="btn btn-ghost hover:!border-bad/40 hover:!text-bad" onClick={remove} disabled={busy || d.status === "processing"} aria-label="Delete document">
            <Trash2 className="h-4 w-4" />
          </button>
        </div>
      </header>

      {running && (
        <div className="card mb-6 p-5">
          <div className="mb-2 text-sm font-semibold">{d.status === "queued" ? "Waiting for a worker…" : (STAGE_LABELS[d.stage ?? ""] ?? "Processing…")}</div>
          <Progress value={d.progress} status={d.status} stage={d.stage} />
        </div>
      )}
      {d.status === "failed" && (
        <div className="mb-6 flex items-start gap-3 rounded-2xl border border-bad/25 bg-bad-soft p-4 text-bad">
          <CircleX className="mt-0.5 h-5 w-5 shrink-0" />
          <div>
            <div className="font-bold">Processing failed{d.stage ? ` while ${(STAGE_LABELS[d.stage] ?? d.stage).toLowerCase()}` : ""}</div>
            <div className="mt-0.5 text-sm">{d.error_message}</div>
            <div className="mt-1 text-xs opacity-80">Attempt {d.attempts}. Fix the file and upload it again, or reprocess if the error was temporary.</div>
          </div>
        </div>
      )}
      {d.warnings.length > 0 && (
        <div className="mb-6 rounded-2xl border border-warn/25 bg-warn-soft p-4 text-warn">
          <div className="mb-1 flex items-center gap-2 text-sm font-bold">
            <AlertTriangle className="h-4 w-4" /> Processing notes
          </div>
          <ul className="list-disc space-y-0.5 pl-6 text-sm">
            {d.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <section className="card flex h-fit flex-col overflow-hidden xl:sticky xl:top-6">
          <div className="border-b border-line p-3">
            <Segmented
              id="doc-tab"
              label="Document view"
              value={tab}
              onChange={setTab}
              className="!shadow-none"
              items={[
                { value: "preview", label: "Original" },
                { value: "text", label: "Extracted text" },
                { value: "timeline", label: "Timeline" },
              ]}
            />
          </div>
          <div className="h-[60vh] min-h-[420px] xl:h-[75vh]">
            {tab === "preview" && <Preview doc={d} />}
            {tab === "text" && <TextPanel id={id} ready={!running} />}
            {tab === "timeline" && <Timeline id={id} live={running} />}
          </div>
        </section>

        <section className="space-y-5">
          <div className="flex items-baseline justify-between">
            <h2 className="font-display text-2xl">Extracted invoices</h2>
            {d.invoices.length > 0 && (
              <span className="text-sm text-muted">
                <span className="num">{d.invoices.length}</span> found · <span className="num">{d.review_count}</span> need review
              </span>
            )}
          </div>
          {running ? (
            <div className="space-y-4">
              <Skeleton className="h-64" />
            </div>
          ) : d.invoices.length ? (
            d.invoices.map((inv) => <InvoiceEditor key={`${inv.id}-${inv.reviewed_at}-${inv.is_corrected}`} invoice={inv} onSaved={onSaved} />)
          ) : (
            <Empty icon={FileSearch} title="No invoice data found">
              {d.status === "failed" ? "The document could not be read." : "This document does not appear to contain an invoice or receipt."}
            </Empty>
          )}
        </section>
      </div>
    </div>
  );
}

function BackLink() {
  return (
    <Link href="/documents" className="mb-5 inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-ink">
      <ArrowLeft className="h-4 w-4" /> Documents
    </Link>
  );
}

function Preview({ doc }: { doc: DocumentDetail }) {
  const src = `${API_BASE}/documents/${doc.id}/file`;
  if (doc.file_type === "pdf") return <iframe title="Original document" src={src} className="h-full w-full bg-paper-2" />;
  if (doc.file_type === "png" || doc.file_type === "jpeg") {
    return (
      <div className="h-full overflow-auto bg-paper-2 p-4">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={src} alt={doc.original_filename} className="mx-auto max-w-full rounded shadow" />
      </div>
    );
  }
  return (
    <div className="flex h-full items-center justify-center p-6">
      <Empty icon={FileText} title="No inline preview">
        {doc.file_type.toUpperCase()} files are shown in the Extracted text tab. Use “Original” to download the file.
      </Empty>
    </div>
  );
}

function TextPanel({ id, ready }: { id: string; ready: boolean }) {
  const [offset, setOffset] = useState(0);
  const { data, loading } = useApi<PageText[]>(ready ? `/documents/${id}/pages?limit=10&offset=${offset}` : null);
  if (!ready) return <div className="p-6 text-sm text-muted">Text appears when processing finishes.</div>;
  if (loading && !data) return <div className="p-6"><Skeleton className="h-64" /></div>;
  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 space-y-4 overflow-auto p-4">
        {data?.length ? (
          data.map((p) => (
            <div key={p.page_number} className="rounded-xl border border-line">
              <div className="flex items-center justify-between border-b border-line bg-paper/60 px-3 py-1.5 text-xs font-semibold text-muted">
                <span>{p.sheet_name ? `Sheet: ${p.sheet_name}` : `Page ${p.page_number}`}</span>
                <span className="uppercase tracking-wider">
                  {p.method}
                  {p.ocr_confidence !== null && <> · <span className="num">{Math.round(p.ocr_confidence * 100)}%</span> conf.</>}
                </span>
              </div>
              <pre className="num max-h-[480px] overflow-auto whitespace-pre-wrap break-words p-3 text-[12px] leading-relaxed text-ink-2">{p.text || "(no text)"}</pre>
            </div>
          ))
        ) : (
          <div className="text-sm text-muted">No text was extracted.</div>
        )}
      </div>
      <div className="flex justify-between border-t border-line px-4 py-2 text-xs">
        <button className="font-semibold text-accent-ink disabled:opacity-40" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 10))}>
          ← Previous pages
        </button>
        <button className="font-semibold text-accent-ink disabled:opacity-40" disabled={(data?.length ?? 0) < 10} onClick={() => setOffset(offset + 10)}>
          Next pages →
        </button>
      </div>
    </div>
  );
}

function Timeline({ id, live }: { id: string; live: boolean }) {
  const { data } = useApi<ProcessingEvent[]>(`/documents/${id}/history`, { interval: live ? 1500 : undefined });
  if (!data) return <div className="p-6"><Skeleton className="h-40" /></div>;
  const finished = data.filter((e) => e.status !== "started");
  return (
    <ol className="h-full space-y-0 overflow-auto p-6">
      {finished.map((e, idx) => {
        const Icon = e.status === "succeeded" ? CheckCircle2 : e.status === "failed" ? CircleX : CircleDashed;
        const color = e.status === "succeeded" ? "text-ok" : e.status === "failed" ? "text-bad" : "text-muted";
        return (
          <li key={e.id} className="relative flex gap-3 pb-5 last:pb-0">
            {idx < finished.length - 1 && <span className="absolute left-[9px] top-6 h-full w-px bg-line" />}
            <Icon className={`relative mt-0.5 h-5 w-5 shrink-0 bg-card ${color}`} />
            <div className="min-w-0">
              <div className="text-sm font-semibold">
                {STAGE_LABELS[e.step] ?? e.step}
                <span className="ml-2 text-xs font-normal text-muted">attempt {e.attempt}</span>
              </div>
              {e.message && <div className="break-words text-xs text-ink-2">{e.message}</div>}
              <div className="num text-[11px] text-muted">
                {duration(e.duration_ms)} · {new Date(e.created_at).toLocaleTimeString()}
              </div>
            </div>
          </li>
        );
      })}
      {!finished.length && <li className="text-sm text-muted">No events yet.</li>}
    </ol>
  );
}
