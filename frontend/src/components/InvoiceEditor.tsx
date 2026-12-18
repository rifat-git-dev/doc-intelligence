"use client";

import { useMemo, useState } from "react";
import { BadgeCheck, History, Plus, Save, Sparkles, Trash2, Undo2 } from "lucide-react";
import { api } from "@/lib/api";
import { FIELD_LABELS, money, relativeTime } from "@/lib/format";
import type { Invoice, LineItem } from "@/lib/types";
import { useToast } from "@/components/Toast";
import { AllClear, Confidence, IssueRow } from "@/components/ui";

type Form = {
  invoice_number: string;
  invoice_date: string;
  supplier_name: string;
  customer_name: string;
  subtotal: string;
  tax: string;
  total: string;
  currency: string;
};
type Row = { description: string; quantity: string; unit_price: string; amount: string };

const TEXT_FIELDS: (keyof Form)[] = ["invoice_number", "invoice_date", "supplier_name", "customer_name"];
const MONEY_FIELDS: (keyof Form)[] = ["subtotal", "tax", "total"];

const s = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const toForm = (inv: Invoice): Form => ({
  invoice_number: s(inv.invoice_number),
  invoice_date: s(inv.invoice_date),
  supplier_name: s(inv.supplier_name),
  customer_name: s(inv.customer_name),
  subtotal: s(inv.subtotal),
  tax: s(inv.tax),
  total: s(inv.total),
  currency: s(inv.currency),
});
const toRows = (items: LineItem[]): Row[] =>
  items.map((li) => ({ description: s(li.description), quantity: s(li.quantity), unit_price: s(li.unit_price), amount: s(li.amount) }));
const num = (v: string): number | null => {
  const t = v.replace(/,/g, "").trim();
  if (!t) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : NaN;
};

const METHOD_LABEL: Record<string, string> = { llm: "AI model", heuristic: "Rule-based", spreadsheet: "Spreadsheet columns" };

export function InvoiceEditor({ invoice, onSaved, locked }: { invoice: Invoice; onSaved: (inv: Invoice) => void; locked?: boolean }) {
  const toast = useToast();
  const [form, setForm] = useState<Form>(() => toForm(invoice));
  const [rows, setRows] = useState<Row[]>(() => toRows(invoice.line_items));
  const [saving, setSaving] = useState(false);
  const [showHistory, setShowHistory] = useState(false);

  const original = useMemo(() => toForm(invoice), [invoice]);
  const originalRows = useMemo(() => JSON.stringify(toRows(invoice.line_items)), [invoice]);
  const dirtyFields = (Object.keys(form) as (keyof Form)[]).filter((k) => form[k].trim() !== original[k].trim());
  const rowsDirty = JSON.stringify(rows) !== originalRows;
  const dirty = dirtyFields.length > 0 || rowsDirty;

  const issuesByField = useMemo(() => {
    const m: Record<string, number> = {};
    invoice.issues.forEach((i) => {
      if (i.field && i.severity !== "info") m[i.field] = Math.max(m[i.field] ?? 0, i.severity === "error" ? 2 : 1);
    });
    return m;
  }, [invoice.issues]);

  // Live arithmetic check while editing
  const sub = num(form.subtotal);
  const tax = num(form.tax);
  const total = num(form.total);
  const lineSum = rows.reduce((a, r) => a + (num(r.amount) || 0), 0);
  const expectedTotal = sub !== null && !Number.isNaN(sub) ? sub + (tax && !Number.isNaN(tax) ? tax : 0) : null;
  const totalOk = expectedTotal === null || total === null || Number.isNaN(total) ? null : Math.abs(expectedTotal - total) <= 0.02;
  const linesOk = !rows.length || sub === null || Number.isNaN(sub) ? null : Math.abs(lineSum - sub) <= 0.02;

  const hasErrors = invoice.issues.some((i) => i.severity === "error");

  async function save(markReviewed = false) {
    const body: Record<string, unknown> = {};
    for (const k of dirtyFields) {
      const v = form[k].trim();
      if (MONEY_FIELDS.includes(k)) {
        const n = num(v);
        if (Number.isNaN(n)) return toast("error", `${FIELD_LABELS[k]} must be a number`);
        body[k] = n;
      } else if (k === "invoice_date" && v && !/^\d{4}-\d{2}-\d{2}$/.test(v)) {
        return toast("error", "Use the date format YYYY-MM-DD");
      } else if (k === "currency" && v && !/^[A-Za-z]{3}$/.test(v)) {
        return toast("error", "Currency must be a 3-letter code, e.g. USD");
      } else {
        body[k] = v || null;
      }
    }
    if (rowsDirty) {
      const items = rows
        .filter((r) => r.description.trim() || r.amount.trim() || r.quantity.trim() || r.unit_price.trim())
        .map((r) => ({ description: r.description.trim() || null, quantity: num(r.quantity), unit_price: num(r.unit_price), amount: num(r.amount) }));
      if (items.some((i) => [i.quantity, i.unit_price, i.amount].some((x) => Number.isNaN(x)))) {
        return toast("error", "Line item quantities and amounts must be numbers");
      }
      body.line_items = items;
    }
    if (markReviewed) body.mark_reviewed = true;
    setSaving(true);
    try {
      const updated = await api<Invoice>(`/invoices/${invoice.id}`, { method: "PATCH", body: JSON.stringify(body) });
      setForm(toForm(updated));
      setRows(toRows(updated.line_items));
      onSaved(updated);
      toast("ok", markReviewed ? "Invoice approved" : "Corrections saved and re-validated");
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  function fieldBox(k: keyof Form, opts: { mono?: boolean; placeholder?: string } = {}) {
    const issue = issuesByField[k];
    const uncertain = invoice.uncertain_fields.includes(k);
    const changed = dirtyFields.includes(k);
    return (
      <label className="block min-w-0">
        <span className="mb-1 flex items-center justify-between gap-2">
          <span className="label">{FIELD_LABELS[k]}</span>
          <Confidence value={invoice.field_confidence[k]} uncertain={uncertain} />
        </span>
        <input
          className={`field ${opts.mono ? "num" : ""} ${issue === 2 ? "!border-bad/60 !bg-bad-soft/40" : issue === 1 || uncertain ? "!border-warn/60 !bg-warn-soft/40" : ""} ${changed ? "!border-info !bg-info-soft/40" : ""}`}
          value={form[k]}
          placeholder={opts.placeholder ?? "Not found"}
          onChange={(e) => setForm({ ...form, [k]: e.target.value })}
          disabled={locked || saving}
          inputMode={MONEY_FIELDS.includes(k) ? "decimal" : undefined}
        />
      </label>
    );
  }

  return (
    <article className="card rise @container overflow-hidden">
      <div className="flex flex-wrap items-center gap-3 border-b border-line bg-paper/50 px-5 py-3.5">
        <div className="font-display text-lg">{invoice.invoice_number || "Untitled invoice"}</div>
        {invoice.needs_review ? (
          <span className="rounded-full bg-warn-soft px-2.5 py-0.5 text-xs font-bold text-warn">Needs review</span>
        ) : (
          <span className="flex items-center gap-1 rounded-full bg-ok-soft px-2.5 py-0.5 text-xs font-bold text-ok">
            <BadgeCheck className="h-3.5 w-3.5" /> {invoice.reviewed_at ? "Approved" : "Verified"}
          </span>
        )}
        {invoice.is_corrected && <span className="rounded-full bg-info-soft px-2.5 py-0.5 text-xs font-bold text-info">Corrected</span>}
        <span className="ml-auto flex items-center gap-1.5 text-xs font-semibold text-muted">
          <Sparkles className="h-3.5 w-3.5" />
          {METHOD_LABEL[invoice.extraction_method] ?? invoice.extraction_method}
          {invoice.source_sheet
            ? ` · sheet "${invoice.source_sheet}"`
            : invoice.source_pages.length
              ? ` · page${invoice.source_pages.length > 1 ? "s" : ""} ${invoice.source_pages[0]}${invoice.source_pages.length > 1 ? `–${invoice.source_pages[invoice.source_pages.length - 1]}` : ""}`
              : ""}
        </span>
      </div>

      <div className="grid gap-6 p-5 @3xl:grid-cols-[1fr_280px]">
        <div className="space-y-5">
          <div className="grid gap-4 @md:grid-cols-2">
            {TEXT_FIELDS.map((k) => (
              <div key={k}>{fieldBox(k, { mono: k === "invoice_number" || k === "invoice_date", placeholder: k === "invoice_date" ? "YYYY-MM-DD" : undefined })}</div>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-4 @xl:grid-cols-4">
            {MONEY_FIELDS.map((k) => (
              <div key={k}>{fieldBox(k, { mono: true })}</div>
            ))}
            <div>{fieldBox("currency", { mono: true, placeholder: "e.g. USD" })}</div>
          </div>

          <div>
            <div className="mb-2 flex items-center justify-between">
              <span className="label">Line items</span>
              {!locked && (
                <button
                  className="flex items-center gap-1 text-xs font-bold text-accent-ink hover:underline"
                  onClick={() => setRows([...rows, { description: "", quantity: "", unit_price: "", amount: "" }])}
                >
                  <Plus className="h-3.5 w-3.5" /> Add line
                </button>
              )}
            </div>
            {rows.length ? (
              <div className="overflow-x-auto rounded-xl border border-line">
                <table className="w-full min-w-[520px] text-sm">
                  <thead className="bg-paper/60">
                    <tr className="text-left">
                      <th className="label px-3 py-2">Description</th>
                      <th className="label w-20 px-2 py-2 text-right">Qty</th>
                      <th className="label w-28 px-2 py-2 text-right">Unit price</th>
                      <th className="label w-28 px-2 py-2 text-right">Amount</th>
                      <th className="w-8" />
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i} className="border-t border-line">
                        {(["description", "quantity", "unit_price", "amount"] as (keyof Row)[]).map((c) => (
                          <td key={c} className="px-1 py-1">
                            <input
                              aria-label={`Line ${i + 1} ${c}`}
                              className={`w-full rounded-md bg-transparent px-2 py-1.5 outline-none focus:bg-surface focus:ring-2 focus:ring-accent-soft ${c === "description" ? "" : "num text-right"}`}
                              value={r[c]}
                              disabled={locked || saving}
                              onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, [c]: e.target.value } : x)))}
                            />
                          </td>
                        ))}
                        <td className="pr-2">
                          {!locked && (
                            <button aria-label={`Remove line ${i + 1}`} className="rounded p-1 text-muted hover:text-bad" onClick={() => setRows(rows.filter((_, j) => j !== i))}>
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-line-2 px-4 py-3 text-sm text-muted">No line items were found.</div>
            )}
          </div>

          <div className="flex flex-wrap gap-2 rounded-xl bg-paper px-4 py-3 text-xs">
            <span className="label mr-1 self-center">Math check</span>
            <Check ok={linesOk} name="Line items = subtotal" detail={`${money(lineSum, null)} vs ${money(sub, null)}`} />
            <Check
              ok={totalOk}
              name="Subtotal + tax = total"
              detail={`${money(expectedTotal, null)} vs ${money(total !== null && !Number.isNaN(total) ? total : null, null)}`}
            />
          </div>
        </div>

        <aside className="space-y-3">
          <div className="label">Validation</div>
          {invoice.issues.length ? (
            <ul className="space-y-2">
              {invoice.issues.map((i) => (
                <IssueRow key={i.id} issue={i} />
              ))}
            </ul>
          ) : (
            <AllClear />
          )}
          {invoice.extraction_notes && <p className="rounded-lg bg-paper px-3 py-2 text-xs text-ink-2">{invoice.extraction_notes}</p>}
          {invoice.corrections && invoice.corrections.length > 0 && (
            <div>
              <button className="flex items-center gap-1.5 text-xs font-bold text-ink-2 hover:text-ink" onClick={() => setShowHistory(!showHistory)}>
                <History className="h-3.5 w-3.5" /> {showHistory ? "Hide" : "Show"} edit history ({invoice.corrections.length})
              </button>
              {showHistory && (
                <ol className="mt-2 space-y-1.5 border-l-2 border-line pl-3 text-xs">
                  {invoice.corrections.map((c) => (
                    <li key={c.id}>
                      <span className="font-semibold">{FIELD_LABELS[c.field] ?? c.field}</span>:{" "}
                      <span className="text-muted line-through">{c.old_value ?? "empty"}</span> → <span className="font-semibold">{c.new_value ?? "empty"}</span>
                      <div className="text-muted">{relativeTime(c.created_at)}</div>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          )}
        </aside>
      </div>

      {!locked && (
        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-paper/40 px-5 py-3">
          {dirty && (
            <>
              <span className="mr-auto text-xs font-semibold text-info">Unsaved changes</span>
              <button
                className="btn btn-ghost"
                onClick={() => {
                  setForm(original);
                  setRows(JSON.parse(originalRows));
                }}
                disabled={saving}
              >
                <Undo2 className="h-4 w-4" /> Discard
              </button>
              <button className="btn btn-dark" onClick={() => save(false)} disabled={saving}>
                <Save className="h-4 w-4" /> {saving ? "Saving…" : "Save & re-validate"}
              </button>
            </>
          )}
          {!dirty && invoice.needs_review && (
            <button
              className="btn btn-primary"
              onClick={() => save(true)}
              disabled={saving || hasErrors}
              title={hasErrors ? "Fix the errors above before approving" : "Approve this invoice"}
            >
              <BadgeCheck className="h-4 w-4" /> Approve
            </button>
          )}
        </div>
      )}
    </article>
  );
}

function Check({ ok, name, detail }: { ok: boolean | null; name: string; detail: string }) {
  if (ok === null) {
    return <span className="rounded-full bg-paper-2 px-2.5 py-1 font-semibold text-muted">{name}: not enough data</span>;
  }
  return (
    <span className={`rounded-full px-2.5 py-1 font-semibold ${ok ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad"}`}>
      {ok ? "✓" : "✗"} {name} <span className="num opacity-75">({detail})</span>
    </span>
  );
}
