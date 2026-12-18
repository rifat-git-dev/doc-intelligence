"use client";

import { animate, motion, useReducedMotion } from "framer-motion";
import { useEffect, useRef } from "react";
import { AlertTriangle, CircleCheck, CircleX, FileImage, FileSpreadsheet, FileText, Info, Loader2 } from "lucide-react";
import type { DocStatus, Issue } from "@/lib/types";
import { STAGE_LABELS } from "@/lib/format";

/** Page or section heading. */
export function Title({ children, className = "", as: Tag = "h1" }: { children: string; className?: string; as?: "h1" | "h2" | "h3" }) {
  return <Tag className={className}>{children.trim()}</Tag>;
}

export function PageHeader({
  title,
  children,
  actions,
}: {
  title: string;
  children?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-2xl">
        <Title className="text-[clamp(1.6rem,3vw,2.1rem)] font-semibold leading-tight text-ink">{title}</Title>
        {children && <p className="mt-2.5 text-[15px] leading-relaxed text-muted">{children}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

const STATUS_STYLE: Record<DocStatus, { label: string; cls: string }> = {
  queued: { label: "Queued", cls: "bg-paper-2 text-ink-2 border-line-2" },
  processing: { label: "Processing", cls: "bg-accent-soft text-accent-ink border-accent/30" },
  completed: { label: "Verified", cls: "bg-ok-soft text-ok border-ok/25" },
  needs_review: { label: "Needs review", cls: "bg-warn-soft text-warn border-warn/30" },
  failed: { label: "Failed", cls: "bg-bad-soft text-bad border-bad/25" },
};

export function StatusPill({ status }: { status: DocStatus }) {
  const s = STATUS_STYLE[status] ?? STATUS_STYLE.queued;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-bold ${s.cls}`}>
      {status === "processing" && <Loader2 className="h-3 w-3 animate-spin" />}
      {s.label}
    </span>
  );
}

export function Progress({ value, status, stage }: { value: number; status: DocStatus; stage?: string | null }) {
  const live = status === "processing" || status === "queued";
  const color = status === "failed" ? "bg-bad" : status === "needs_review" ? "bg-warn" : live ? "progress-live" : "bg-ok";
  return (
    <div className="w-full">
      <div className="track h-2.5 w-full overflow-hidden rounded-full" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
        <div className={`h-full rounded-full transition-all duration-500 ${color}`} style={{ width: `${Math.max(value, live ? 4 : 0)}%` }} />
      </div>
      {live && (
        <div className="mt-1 text-[11px] font-semibold text-muted">
          {status === "queued" ? "Waiting in queue" : (STAGE_LABELS[stage ?? ""] ?? "Working")} · <span className="num">{value}%</span>
        </div>
      )}
    </div>
  );
}

export function Confidence({ value, uncertain }: { value: number | undefined; uncertain?: boolean }) {
  const v = value ?? 0;
  const tone = uncertain || v < 0.5 ? "bg-warn" : v < 0.8 ? "bg-info" : "bg-ok";
  const label = v === 0 ? "Not found" : uncertain ? "Low confidence" : v >= 0.99 ? "Exact" : v >= 0.8 ? "High confidence" : "Medium confidence";
  return (
    <span className="inline-flex items-center gap-1" title={`${label} (${Math.round(v * 100)}%)`}>
      {[0.33, 0.66, 0.9].map((t) => (
        <span key={t} className={`h-1.5 w-1.5 rounded-full ${v >= t && v > 0 ? tone : "bg-line-2"}`} />
      ))}
      <span className="sr-only">{label}</span>
    </span>
  );
}

const SEV = {
  error: { icon: CircleX, cls: "text-bad bg-bad-soft border-bad/20" },
  warning: { icon: AlertTriangle, cls: "text-warn bg-warn-soft border-warn/25" },
  info: { icon: Info, cls: "text-info bg-info-soft border-info/20" },
};

export function IssueRow({ issue }: { issue: Issue }) {
  const s = SEV[issue.severity] ?? SEV.info;
  const Icon = s.icon;
  return (
    <li className={`flex items-start gap-2.5 rounded-xl border px-3 py-2 text-[13px] ${s.cls}`}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <span className="font-medium">{issue.message}</span>
    </li>
  );
}

export function AllClear({ text = "All checks passed" }: { text?: string }) {
  return (
    <div className="flex items-center gap-2 rounded-xl border border-ok/20 bg-ok-soft px-3 py-2 text-[13px] font-semibold text-ok">
      <CircleCheck className="h-4 w-4" /> {text}
    </div>
  );
}

export function Empty({ icon: Icon, title, children }: { icon: React.ElementType; title: string; children?: React.ReactNode }) {
  return (
    <div className="well-dashed flex flex-col items-center justify-center rounded-3xl px-6 py-16 text-center">
      <div className="surface-raised mb-4 rounded-2xl p-4 text-accent-ink">
        <Icon className="h-7 w-7" />
      </div>
      <div className="text-lg font-bold text-ink">{title}</div>
      {children && <div className="mt-1.5 max-w-sm text-sm text-muted">{children}</div>}
    </div>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`surface-inset animate-pulse rounded-lg ${className}`} />;
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-2xl border border-bad/20 bg-bad-soft px-4 py-3 text-sm text-bad">
      <span className="font-medium">{message}</span>
      {onRetry && (
        <button className="btn btn-ghost !py-1" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

const FILE_ICON: Record<string, typeof FileText> = {
  png: FileImage,
  jpeg: FileImage,
  tiff: FileImage,
  xlsx: FileSpreadsheet,
  xls: FileSpreadsheet,
  csv: FileSpreadsheet,
};

/** Plain file-type icon; the type is spelled out for screen readers and on hover. */
export function FileBadge({ type }: { type: string }) {
  const Icon = FILE_ICON[type] ?? FileText;
  const label = (type === "jpeg" ? "jpg" : type).toUpperCase();
  return (
    <span className="inline-flex h-9 w-7 shrink-0 items-center justify-center text-muted" title={label}>
      <Icon className="h-5 w-5" strokeWidth={1.6} aria-label={label} />
    </span>
  );
}

/** Pill-shaped tab/filter switch; the selected pill springs between options. */
export function Segmented<T extends string>({
  id,
  label,
  items,
  value,
  onChange,
  className = "",
}: {
  id: string;
  label: string;
  items: { value: T; label: string; icon?: React.ElementType }[];
  value: T;
  onChange: (v: T) => void;
  className?: string;
}) {
  return (
    <div className={`seg max-w-full overflow-x-auto ${className}`} role="tablist" aria-label={label}>
      {items.map((it) => {
        const on = it.value === value;
        const Icon = it.icon;
        return (
          <button key={it.value} role="tab" aria-selected={on} onClick={() => onChange(it.value)} className="seg-item shrink-0">
            {on && <motion.span layoutId={`seg-${id}`} transition={{ type: "spring", stiffness: 420, damping: 34 }} className="seg-pill" />}
            {Icon && <Icon className="relative z-10 h-4 w-4" />}
            <span className="relative z-10">{it.label}</span>
          </button>
        );
      })}
    </div>
  );
}

/** A number that counts up to its value (and glides between later values). Tabular figures. */
export function CountUp({ value, format = (n: number) => Math.round(n).toLocaleString() }: { value: number; format?: (n: number) => string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const from = useRef(0);
  const reduce = useReducedMotion();
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (reduce) {
      el.textContent = format(value);
      from.current = value;
      return;
    }
    const controls = animate(from.current, value, {
      duration: 0.9,
      ease: [0.2, 0.8, 0.2, 1],
      onUpdate: (v) => {
        el.textContent = format(v);
      },
    });
    from.current = value;
    return () => controls.stop();
  }, [value, format, reduce]);
  return (
    <span ref={ref} className="num">
      {format(value)}
    </span>
  );
}

/** Thick-stroke circular progress ring in a recessed groove, with a centred read-out. */
export function Ring({ value, size = 64, stroke = 7, color = "var(--sage)", children }: { value: number; size?: number; stroke?: number; color?: string; children?: React.ReactNode }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const v = Math.min(Math.max(value, 0), 1);
  return (
    <div className="relative inline-flex shrink-0 items-center justify-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--well)" strokeWidth={stroke} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgb(45 38 28 / 0.06)" strokeWidth={stroke - 3} />
        <motion.circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={color}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={c}
          initial={{ strokeDashoffset: c }}
          animate={{ strokeDashoffset: c * (1 - v) }}
          transition={{ duration: 1, ease: [0.2, 0.8, 0.2, 1] }}
        />
      </svg>
      {children && <div className="absolute inset-0 flex items-center justify-center">{children}</div>}
    </div>
  );
}

/** Donut chart: thick rounded segments with a central read-out. */
export function Donut({
  parts,
  size = 148,
  stroke = 16,
  children,
}: {
  parts: { key: string; value: number; color: string }[];
  size?: number;
  stroke?: number;
  children?: React.ReactNode;
}) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const total = parts.reduce((a, p) => a + p.value, 0);
  const gap = parts.filter((p) => p.value > 0).length > 1 ? stroke * 0.9 : 0;
  let start = 0;
  return (
    <div className="relative inline-flex shrink-0 items-center justify-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--well)" strokeWidth={stroke} />
        {total > 0 &&
          parts.map((p) => {
            if (!p.value) return null;
            const len = Math.max((p.value / total) * c - gap, 0.001);
            const offset = -start;
            start += (p.value / total) * c;
            return (
              <motion.circle
                key={p.key}
                cx={size / 2}
                cy={size / 2}
                r={r}
                fill="none"
                stroke={p.color}
                strokeWidth={stroke}
                strokeLinecap="round"
                strokeDashoffset={offset}
                initial={{ strokeDasharray: `0 ${c}` }}
                animate={{ strokeDasharray: `${len} ${c}` }}
                transition={{ duration: 0.9, ease: [0.2, 0.8, 0.2, 1] }}
              />
            );
          })}
      </svg>
      {children && <div className="absolute inset-0 flex flex-col items-center justify-center">{children}</div>}
    </div>
  );
}
