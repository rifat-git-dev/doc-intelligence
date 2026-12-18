"use client";

import Link from "next/link";
import { useState } from "react";
import { ArrowLeftRight, CircleCheck, CircleX, GitCompareArrows, MinusCircle, TriangleAlert } from "lucide-react";
import { api, useApi } from "@/lib/api";
import { FIELD_LABELS } from "@/lib/format";
import type { CrossVerifyResult, DocumentList } from "@/lib/types";
import { useToast } from "@/components/Toast";
import { Empty, PageHeader } from "@/components/ui";

const STATUS = {
  match: { label: "Match", icon: CircleCheck, cls: "text-ok bg-ok-soft" },
  partial: { label: "Partial", icon: TriangleAlert, cls: "text-warn bg-warn-soft" },
  mismatch: { label: "Mismatch", icon: CircleX, cls: "text-bad bg-bad-soft" },
  missing_in_left: { label: "Only in B", icon: MinusCircle, cls: "text-info bg-info-soft" },
  missing_in_right: { label: "Only in A", icon: MinusCircle, cls: "text-info bg-info-soft" },
};

export default function VerifyPage() {
  const toast = useToast();
  const docs = useApi<DocumentList>("/documents?limit=200");
  const [left, setLeft] = useState("");
  const [right, setRight] = useState("");
  const [result, setResult] = useState<CrossVerifyResult | null>(null);
  const [busy, setBusy] = useState(false);

  const ready = (docs.data?.items ?? []).filter((d) => d.status === "completed" || d.status === "needs_review");
  const name = (id: string) => ready.find((d) => d.id === id)?.original_filename ?? "";

  async function run() {
    setBusy(true);
    try {
      setResult(
        await api<CrossVerifyResult>("/cross-verifications", {
          method: "POST",
          body: JSON.stringify({ left_document_id: left, right_document_id: right }),
        }),
      );
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Comparison failed");
    } finally {
      setBusy(false);
    }
  }

  const sum = result?.summary;

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Cross-verify">
        Compare a PDF with another PDF or with a spreadsheet export. Invoices are matched by number and every field is
        checked: amounts within a cent, names allowing for legal suffixes like “Ltd”.
      </PageHeader>

      <div className="card grid items-end gap-4 p-5 md:grid-cols-[1fr_auto_1fr_auto]">
        <label>
          <span className="label">Document A</span>
          <select className="field mt-1" value={left} onChange={(e) => setLeft(e.target.value)}>
            <option value="">Choose a processed document…</option>
            {ready.map((d) => (
              <option key={d.id} value={d.id} disabled={d.id === right}>
                {d.original_filename} ({d.invoice_count})
              </option>
            ))}
          </select>
        </label>
        <button
          className="mb-1 hidden h-9 w-9 items-center justify-center rounded-full border border-line-2 text-muted hover:text-ink md:flex"
          onClick={() => {
            setLeft(right);
            setRight(left);
          }}
          aria-label="Swap documents"
        >
          <ArrowLeftRight className="h-4 w-4" />
        </button>
        <label>
          <span className="label">Document B</span>
          <select className="field mt-1" value={right} onChange={(e) => setRight(e.target.value)}>
            <option value="">Choose a processed document…</option>
            {ready.map((d) => (
              <option key={d.id} value={d.id} disabled={d.id === left}>
                {d.original_filename} ({d.invoice_count})
              </option>
            ))}
          </select>
        </label>
        <button className="btn btn-primary" disabled={!left || !right || left === right || busy} onClick={run}>
          <GitCompareArrows className="h-4 w-4" /> {busy ? "Comparing…" : "Compare"}
        </button>
      </div>

      {result && sum ? (
        <section className="mt-6 space-y-5">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {[
              ["Matched", sum.matched, "text-ok"],
              ["Partial", sum.partial, "text-warn"],
              ["Mismatched", sum.mismatched, "text-bad"],
              ["Only in A", sum.missing_in_right, "text-info"],
              ["Only in B", sum.missing_in_left, "text-info"],
            ].map(([label, n, cls]) => (
              <div key={label as string} className="card p-4">
                <div className="label">{label}</div>
                <div className={`num mt-1 text-2xl font-semibold ${cls}`}>{n as number}</div>
              </div>
            ))}
          </div>
          <div className="card overflow-hidden">
            <div className="grid grid-cols-[180px_1fr] border-b border-line bg-paper/60 px-5 py-3 text-xs font-semibold text-muted">
              <span>
                A: <Link className="text-ink hover:underline" href={`/documents/${result.left_document_id}`}>{name(result.left_document_id)}</Link>
              </span>
              <span className="text-right">
                B: <Link className="text-ink hover:underline" href={`/documents/${result.right_document_id}`}>{name(result.right_document_id)}</Link>
              </span>
            </div>
            <ul className="divide-y divide-line">
              {result.results.map((r) => {
                const st = STATUS[r.status];
                const Icon = st.icon;
                return (
                  <li key={`${r.invoice_number}-${r.status}`} className="px-5 py-3.5">
                    <div className="flex items-center gap-3">
                      <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-bold ${st.cls}`}>
                        <Icon className="h-3.5 w-3.5" /> {st.label}
                      </span>
                      <span className="num font-semibold">{r.invoice_number}</span>
                    </div>
                    {r.mismatches.length > 0 && (
                      <table className="mt-2 w-full text-sm">
                        <tbody>
                          {r.mismatches.map((m) => (
                            <tr key={m.field} className="border-t border-dashed border-line">
                              <td className="w-40 py-1.5 text-xs font-bold uppercase tracking-wide text-muted">{FIELD_LABELS[m.field] ?? m.field}</td>
                              <td className="num py-1.5">{m.left ?? <em className="text-muted">missing</em>}</td>
                              <td className="num py-1.5 text-right">{m.right ?? <em className="text-muted">missing</em>}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </li>
                );
              })}
              {!result.results.length && <li className="px-5 py-6 text-sm text-muted">Neither document has invoices with numbers to compare.</li>}
            </ul>
          </div>
        </section>
      ) : (
        <div className="mt-6">
          <Empty icon={GitCompareArrows} title="Pick two documents">
            For example, a supplier’s PDF statement and your accounts-payable spreadsheet.
          </Empty>
        </div>
      )}
    </div>
  );
}
