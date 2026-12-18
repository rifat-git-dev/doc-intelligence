"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { CircleAlert, FileUp, Trash2, UploadCloud } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { bytes } from "@/lib/format";
import type { DocStatus, DocumentSummary, UploadResponse } from "@/lib/types";
import { useToast } from "@/components/Toast";
import { FileBadge, PageHeader, Progress, StatusPill } from "@/components/ui";

const ACCEPT = ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv";
const ALLOWED = new Set(ACCEPT.split(","));
const MAX_MB = 50;
const BATCH_FILES = 10;
const BATCH_BYTES = 200 * 1024 * 1024; // stays under the API's request size limit

/** Split files into upload requests bounded by count and total size. */
function toBatches(files: File[]): File[][] {
  const batches: File[][] = [];
  let current: File[] = [];
  let size = 0;
  for (const f of files) {
    if (current.length && (current.length >= BATCH_FILES || size + f.size > BATCH_BYTES)) {
      batches.push(current);
      current = [];
      size = 0;
    }
    current.push(f);
    size += f.size;
  }
  if (current.length) batches.push(current);
  return batches;
}

type Tracked = { id: string; filename: string; status: DocStatus; progress: number; stage: string | null; invoices: number; error: string | null };

function extOf(name: string) {
  const i = name.lastIndexOf(".");
  return i >= 0 ? name.slice(i).toLowerCase() : "";
}

const TYPE_BY_EXT: Record<string, string> = { ".jpg": "jpeg", ".jpeg": "jpeg", ".tif": "tiff", ".tiff": "tiff" };
const typeOf = (name: string) => TYPE_BY_EXT[extOf(name)] ?? extOf(name).slice(1);

export default function UploadPage() {
  const toast = useToast();
  const inputRef = useRef<HTMLInputElement>(null);
  const [staged, setStaged] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [tracked, setTracked] = useState<Tracked[]>([]);
  const [rejected, setRejected] = useState<{ filename: string; reason: string }[]>([]);

  const addFiles = useCallback((list: FileList | File[]) => {
    const bad: { filename: string; reason: string }[] = [];
    const good: File[] = [];
    for (const f of Array.from(list)) {
      if (!ALLOWED.has(extOf(f.name))) bad.push({ filename: f.name, reason: "Unsupported file type" });
      else if (f.size > MAX_MB * 1024 * 1024) bad.push({ filename: f.name, reason: `Larger than ${MAX_MB} MB` });
      else if (f.size === 0) bad.push({ filename: f.name, reason: "File is empty" });
      else good.push(f);
    }
    setStaged((s) => {
      const seen = new Set(s.map((x) => `${x.name}:${x.size}`));
      return [...s, ...good.filter((g) => !seen.has(`${g.name}:${g.size}`))];
    });
    if (bad.length) setRejected((r) => [...bad, ...r]);
  }, []);

  async function submit() {
    if (!staged.length) return;
    setUploading(true);
    const accepted: Tracked[] = [];
    const rejectedNow: { filename: string; reason: string }[] = [];
    const sent = new Set<File>();
    let failure: string | null = null;
    for (const batch of toBatches(staged)) {
      const form = new FormData();
      batch.forEach((f) => form.append("files", f, f.name));
      try {
        const res = await api<UploadResponse>("/documents", { method: "POST", body: form });
        res.accepted.forEach((a) =>
          accepted.push({ id: a.id, filename: a.filename, status: a.status, progress: 0, stage: null, invoices: 0, error: null }),
        );
        rejectedNow.push(...res.rejected);
      } catch (e) {
        const detail = e instanceof ApiError ? e.detail : null;
        if (detail && typeof detail === "object" && "rejected" in detail) {
          rejectedNow.push(...(detail as { rejected: { filename: string; reason: string }[] }).rejected);
        } else {
          // Network or server error: stop here and keep the unsent files staged so they can be retried.
          failure = e instanceof Error ? e.message : "Upload failed";
          break;
        }
      }
      batch.forEach((f) => sent.add(f));
    }
    setTracked((t) => [...accepted, ...t]);
    setRejected((r) => [...rejectedNow, ...r]);
    setStaged((s) => s.filter((f) => !sent.has(f)));
    if (accepted.length) toast("ok", `${accepted.length} document${accepted.length > 1 ? "s" : ""} queued for processing`);
    if (rejectedNow.length) toast("error", `${rejectedNow.length} file${rejectedNow.length > 1 ? "s were" : " was"} rejected`);
    if (failure) toast("error", `${failure}. The remaining files are still listed; try again.`);
    setUploading(false);
  }

  // Poll the status of everything that is still running
  useEffect(() => {
    const active = tracked.filter((t) => t.status === "queued" || t.status === "processing");
    if (!active.length) return;
    const id = window.setInterval(async () => {
      const updates = await Promise.all(
        active.map((t) => api<DocumentSummary>(`/documents/${t.id}`).catch(() => null)),
      );
      setTracked((prev) =>
        prev.map((t) => {
          const u = updates.find((x) => x?.id === t.id);
          return u
            ? { ...t, status: u.status, progress: u.progress, stage: u.stage, invoices: u.invoice_count, error: u.error_message }
            : t;
        }),
      );
    }, 1200);
    return () => window.clearInterval(id);
  }, [tracked]);

  const totalSize = staged.reduce((a, f) => a + f.size, 0);

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="Upload documents">
        PDF (digital or scanned, up to thousands of pages), JPG, PNG, TIFF, XLSX, XLS and CSV. Up to {MAX_MB} MB per
        file. Processing runs in the background, so you can keep working.
      </PageHeader>

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          addFiles(e.dataTransfer.files);
        }}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
        role="button"
        tabIndex={0}
        aria-label="Choose files to upload"
        className={`well-dashed group relative cursor-pointer overflow-hidden rounded-3xl px-6 py-16 text-center transition ${
          dragging ? "!border-accent !bg-accent-soft" : "hover:!border-accent/50"
        }`}
      >
        <div className="relative">
          <div className={`surface-dark-pill mx-auto mb-5 flex h-16 w-16 items-center justify-center rounded-full transition ${dragging ? "scale-110" : "group-hover:-translate-y-1"}`}>
            <UploadCloud className="h-7 w-7" />
          </div>
          <div className="font-display text-2xl">{dragging ? "Release to add files" : "Drag files here, or click to browse"}</div>
          <div className="mt-2 text-sm text-muted">Multiple files at once · mixed formats welcome</div>
        </div>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT}
          className="hidden"
          onChange={(e) => {
            if (e.target.files) addFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      {staged.length > 0 && (
        <section className="card rise mt-6 p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="font-display text-lg">Ready to upload</div>
              <div className="text-xs text-muted">
                {staged.length} file{staged.length > 1 ? "s" : ""} · {bytes(totalSize)}
              </div>
            </div>
            <div className="flex gap-2">
              <button className="btn btn-ghost" onClick={() => setStaged([])} disabled={uploading}>
                Clear
              </button>
              <button className="btn btn-primary" onClick={submit} disabled={uploading}>
                <FileUp className="h-4 w-4" /> {uploading ? "Uploading…" : `Process ${staged.length} file${staged.length > 1 ? "s" : ""}`}
              </button>
            </div>
          </div>
          <ul className="divide-y divide-line">
            {staged.map((f, i) => (
              <li key={`${f.name}-${i}`} className="flex items-center gap-3 py-2.5">
                <FileBadge type={typeOf(f.name)} />
                <span className="min-w-0 flex-1 truncate text-sm font-medium">{f.name}</span>
                <span className="num text-xs text-muted">{bytes(f.size)}</span>
                <button
                  className="rounded-md p-1.5 text-muted hover:bg-paper-2 hover:text-bad"
                  aria-label={`Remove ${f.name}`}
                  onClick={() => setStaged((s) => s.filter((_, j) => j !== i))}
                  disabled={uploading}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {rejected.length > 0 && (
        <section className="mt-6 rounded-2xl border border-bad/20 bg-bad-soft p-4">
          <div className="mb-2 flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-bold text-bad">
              <CircleAlert className="h-4 w-4" /> Not accepted
            </div>
            <button className="text-xs font-semibold text-bad/80 hover:underline" onClick={() => setRejected([])}>
              Dismiss
            </button>
          </div>
          <ul className="space-y-1 text-sm text-bad">
            {rejected.map((r, i) => (
              <li key={i}>
                <span className="font-semibold">{r.filename}</span> — {r.reason}
              </li>
            ))}
          </ul>
        </section>
      )}

      {tracked.length > 0 && (
        <section className="card mt-6 p-5">
          <div className="mb-3 font-display text-lg">This session</div>
          <ul className="divide-y divide-line">
            {tracked.map((t) => (
              <li key={t.id} className="rise flex flex-wrap items-center gap-4 py-3">
                <div className="min-w-0 flex-1">
                  <Link href={`/documents/${t.id}`} className="block truncate text-sm font-semibold hover:text-accent-ink">
                    {t.filename}
                  </Link>
                  <div className="mt-1.5 max-w-md">
                    {t.status === "queued" || t.status === "processing" ? (
                      <Progress value={t.progress} status={t.status} stage={t.stage} />
                    ) : t.status === "failed" ? (
                      <span className="text-xs font-medium text-bad">{t.error ?? "Processing failed"}</span>
                    ) : (
                      <span className="text-xs text-muted">
                        {t.invoices} invoice{t.invoices === 1 ? "" : "s"} extracted
                      </span>
                    )}
                  </div>
                </div>
                <StatusPill status={t.status} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
