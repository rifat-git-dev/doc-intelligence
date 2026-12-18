"use client";

import Link from "next/link";
import { ArrowRight, ArrowUpRight, FileStack, Gauge, ScanLine, ShieldCheck, Timer, UploadCloud } from "lucide-react";
import { useApi } from "@/lib/api";
import { duration, money, relativeTime } from "@/lib/format";
import type { DocumentList, Stats } from "@/lib/types";
import { CountUp, Donut, Empty, ErrorBox, FileBadge, PageHeader, Progress, Ring, Skeleton, StatusPill } from "@/components/ui";

const STATUS_ORDER = [
  { key: "completed", label: "Verified", color: "bg-sage", stroke: "var(--sage)" },
  { key: "needs_review", label: "Needs review", color: "bg-accent", stroke: "var(--accent)" },
  { key: "processing", label: "Processing", color: "bg-slate", stroke: "var(--slate)" },
  { key: "queued", label: "Queued", color: "bg-sand", stroke: "var(--sand)" },
  { key: "failed", label: "Failed", color: "bg-bad", stroke: "var(--bad)" },
];

// Stable formatters (CountUp re-animates when its formatter changes).
const pct = (n: number) => `${n.toFixed(1)}%`;
const ms = (n: number) => duration(n);

function Kpi({
  icon: Icon,
  label,
  value,
  hint,
  aside,
  href,
}: {
  icon: React.ElementType;
  label: string;
  value: React.ReactNode;
  hint?: string;
  aside?: React.ReactNode;
  href: string;
}) {
  return (
    <Link href={href} className="tile">
      <div className="flex items-center justify-between text-[13px] font-medium text-ink-2">
        <span className="flex items-center gap-2">
          <Icon className="h-4 w-4 text-muted" />
          {label}
        </span>
        <ArrowUpRight className="h-4 w-4 text-muted opacity-0 transition-opacity [.tile:hover_&]:opacity-100" />
      </div>
      <div className="mt-3 flex items-end justify-between gap-3">
        <div className="min-w-0">
          <div className="num text-[1.85rem] font-semibold leading-none text-ink">{value}</div>
          {hint && <div className="mt-2 text-xs text-muted">{hint}</div>}
        </div>
        {aside}
      </div>
    </Link>
  );
}

export default function Overview() {
  const stats = useApi<Stats>("/stats", { interval: 5000 });
  const recent = useApi<DocumentList>("/documents?limit=8", {
    interval: 2500,
    shouldPoll: (d) => !d || d.items.some((x) => x.status === "queued" || x.status === "processing"),
  });
  const s = stats.data;
  const totalDocs = s?.documents ?? 0;

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Overview"
        actions={
          <Link href="/upload" className="btn btn-primary">
            <UploadCloud className="h-4 w-4" /> Upload documents
          </Link>
        }
      >
        Upload PDFs, scans, photos and spreadsheets. Each document is read, its invoice data extracted, and every figure
        checked before it reaches your books.
      </PageHeader>

      {stats.error && <ErrorBox message={stats.error.message} onRetry={stats.reload} />}

      <section className="stagger grid grid-cols-2 gap-4 lg:grid-cols-4">
        {s ? (
          <>
            <Kpi icon={FileStack} href="/documents" label="Documents" value={<CountUp value={s.documents} />} hint={`${s.invoices} invoices extracted`} />
            <Kpi
              icon={ShieldCheck}
              href="/review"
              label="Awaiting review"
              value={<span className={s.invoices_needing_review ? "text-accent-ink" : ""}><CountUp value={s.invoices_needing_review} /></span>}
              hint="Invoices flagged by validation"
            />
            <Kpi
              icon={Gauge}
              href="/documents"
              label="Success rate"
              value={s.success_rate === null ? "—" : <CountUp value={s.success_rate * 100} format={pct} />}
              hint="Processed without failure"
              aside={s.success_rate === null ? undefined : <Ring value={s.success_rate} size={46} stroke={6} />}
            />
            <Kpi
              icon={Timer}
              href="/documents"
              label="Avg. processing"
              value={s.avg_processing_ms === null ? "—" : <CountUp value={s.avg_processing_ms} format={ms} />}
              hint="Per document, end to end"
            />
          </>
        ) : (
          [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[150px] rounded-[1.25rem]" />)
        )}
      </section>

      <section className="stagger mt-6 grid gap-6 lg:grid-cols-[1.6fr_1fr]">
        <div className="card p-6">
          <div className="mb-5 flex items-center justify-between">
            <h2 className="font-display text-xl">Recent documents</h2>
            <Link href="/documents" className="btn btn-ghost !px-3 !py-1.5 !text-xs">
              View all <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
          {recent.loading && !recent.data ? (
            <div className="space-y-3">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-14" />
              ))}
            </div>
          ) : recent.data && recent.data.items.length > 0 ? (
            <ul className="divide-y divide-line">
              {recent.data.items.map((d) => (
                <li key={d.id}>
                  <Link href={`/documents/${d.id}`} className="-mx-2 flex items-center gap-4 rounded-2xl px-2 py-3 transition-colors hover:bg-well/70">
                    <FileBadge type={d.file_type} />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-semibold text-ink">{d.original_filename}</div>
                      <div className="mt-1 w-full max-w-xs">
                        {d.status === "queued" || d.status === "processing" ? (
                          <Progress value={d.progress} status={d.status} stage={d.stage} />
                        ) : (
                          <span className="text-xs text-muted">
                            {d.invoice_count} invoice{d.invoice_count === 1 ? "" : "s"} · {relativeTime(d.created_at)}
                          </span>
                        )}
                      </div>
                    </div>
                    <StatusPill status={d.status} />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Empty icon={ScanLine} title="Nothing here yet">
              Upload your first invoices to see them read and validated in real time.
            </Empty>
          )}
        </div>

        <div className="flex flex-col gap-6">
          <div className="card p-6">
            <h2 className="font-display text-xl">Pipeline status</h2>
            <div className="mt-5 flex items-center gap-6">
              <Donut parts={STATUS_ORDER.map(({ key, stroke }) => ({ key, value: s?.by_status[key] ?? 0, color: stroke }))} size={132} stroke={14}>
                <div className="num text-2xl font-semibold leading-none text-ink">{totalDocs}</div>
                <div className="mt-1 text-[11px] text-muted">documents</div>
              </Donut>
            <ul className="min-w-0 flex-1 space-y-2 text-sm">
              {STATUS_ORDER.map(({ key, label, color }) => (
                <li key={key} className="flex items-center gap-2.5">
                  <span className={`h-2.5 w-2.5 rounded-full ${color}`} />
                  <span className="text-ink-2">{label}</span>
                  <span className="num ml-auto font-semibold">{s?.by_status[key] ?? 0}</span>
                </li>
              ))}
            </ul>
            </div>
          </div>

          <div className="card p-6">
            <h2 className="font-display text-xl">Invoice value</h2>
            <p className="mt-1 text-xs text-muted">Sum of extracted totals, by currency</p>
            <ul className="mt-4 space-y-2.5">
              {s && Object.keys(s.total_amount_by_currency).length > 0 ? (
                Object.entries(s.total_amount_by_currency)
                  .sort((a, b) => b[1] - a[1])
                  .map(([cur, amt]) => (
                    <li key={cur} className="flex items-baseline justify-between border-b border-line pb-2.5 last:border-0">
                      <span className="label">{cur}</span>
                      <span className="num text-lg font-semibold">{money(amt, cur === "UNKNOWN" ? null : cur)}</span>
                    </li>
                  ))
              ) : (
                <li className="text-sm text-muted">No totals yet.</li>
              )}
            </ul>
          </div>
        </div>
      </section>
    </div>
  );
}
