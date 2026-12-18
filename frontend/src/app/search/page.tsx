"use client";

import Link from "next/link";
import { useState } from "react";
import { Brain, Filter, Search as SearchIcon, SlidersHorizontal } from "lucide-react";
import { api, qs } from "@/lib/api";
import type { InvoiceList, SemanticHit } from "@/lib/types";
import { InvoiceTable } from "@/components/InvoiceTable";
import { useToast } from "@/components/Toast";
import { Empty, PageHeader, Segmented } from "@/components/ui";

type Mode = "keyword" | "semantic";
const EMPTY_FILTERS = {
  q: "",
  supplier: "",
  customer: "",
  invoice_number: "",
  currency: "",
  date_from: "",
  date_to: "",
  min_total: "",
  max_total: "",
  needs_review: "",
};

const EXAMPLES = ["cleaning services invoices", "medical equipment rental", "IT support billed to a clinic", "office furniture"];

export default function SearchPage() {
  const toast = useToast();
  const [mode, setMode] = useState<Mode>("keyword");
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [showMore, setShowMore] = useState(false);
  const [keyword, setKeyword] = useState<InvoiceList | null>(null);
  const [semanticQ, setSemanticQ] = useState("");
  const [semantic, setSemantic] = useState<{ hits: SemanticHit[]; embedding_backend: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function runKeyword(e?: React.FormEvent) {
    e?.preventDefault();
    setBusy(true);
    try {
      setKeyword(await api<InvoiceList>(`/invoices${qs({ ...filters, currency: filters.currency.toUpperCase(), limit: 100 })}`));
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Search failed");
    } finally {
      setBusy(false);
    }
  }

  async function runSemantic(q: string) {
    if (q.trim().length < 2) return;
    setSemanticQ(q);
    setBusy(true);
    try {
      setSemantic(await api(`/search/semantic${qs({ q: q.trim(), limit: 15 })}`));
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Search failed");
    } finally {
      setBusy(false);
    }
  }

  const set = (k: keyof typeof EMPTY_FILTERS) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setFilters({ ...filters, [k]: e.target.value });

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Search">
        Filter invoices by exact fields, or describe what you are looking for and let semantic search find documents
        by meaning.
      </PageHeader>

      <Segmented
        id="search-mode"
        label="Search mode"
        className="mb-6"
        value={mode}
        onChange={setMode}
        items={[
          { value: "keyword", label: "Keyword & filters", icon: Filter },
          { value: "semantic", label: "Semantic", icon: Brain },
        ]}
      />

      {mode === "keyword" ? (
        <>
          <form onSubmit={runKeyword} className="card p-5">
            <div className="flex flex-col gap-3 sm:flex-row">
              <div className="relative flex-1">
                <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
                <input className="field !py-2.5 !pl-9" placeholder="Invoice number, supplier, customer, or any text in the document" value={filters.q} onChange={set("q")} maxLength={200} />
              </div>
              <button type="button" className="btn btn-ghost" onClick={() => setShowMore(!showMore)} aria-expanded={showMore}>
                <SlidersHorizontal className="h-4 w-4" /> Filters
              </button>
              <button className="btn btn-primary" disabled={busy}>
                Search
              </button>
            </div>
            {showMore && (
              <div className="rise mt-4 grid gap-3 border-t border-line pt-4 sm:grid-cols-2 lg:grid-cols-4">
                <label>
                  <span className="label">Supplier</span>
                  <input className="field mt-1" value={filters.supplier} onChange={set("supplier")} maxLength={200} />
                </label>
                <label>
                  <span className="label">Customer</span>
                  <input className="field mt-1" value={filters.customer} onChange={set("customer")} maxLength={200} />
                </label>
                <label>
                  <span className="label">Invoice number</span>
                  <input className="field num mt-1" value={filters.invoice_number} onChange={set("invoice_number")} maxLength={100} />
                </label>
                <label>
                  <span className="label">Currency</span>
                  <input className="field num mt-1" placeholder="USD" value={filters.currency} onChange={set("currency")} maxLength={3} />
                </label>
                <label>
                  <span className="label">Date from</span>
                  <input type="date" className="field mt-1" value={filters.date_from} onChange={set("date_from")} />
                </label>
                <label>
                  <span className="label">Date to</span>
                  <input type="date" className="field mt-1" value={filters.date_to} onChange={set("date_to")} />
                </label>
                <label>
                  <span className="label">Total between</span>
                  <div className="mt-1 flex gap-2">
                    <input className="field num" placeholder="min" inputMode="decimal" value={filters.min_total} onChange={set("min_total")} />
                    <input className="field num" placeholder="max" inputMode="decimal" value={filters.max_total} onChange={set("max_total")} />
                  </div>
                </label>
                <label>
                  <span className="label">Review status</span>
                  <select className="field mt-1" value={filters.needs_review} onChange={set("needs_review")}>
                    <option value="">Any</option>
                    <option value="true">Needs review</option>
                    <option value="false">Verified</option>
                  </select>
                </label>
                <div className="flex items-end sm:col-span-2 lg:col-span-4">
                  <button type="button" className="text-xs font-bold text-muted hover:text-ink" onClick={() => setFilters(EMPTY_FILTERS)}>
                    Reset filters
                  </button>
                </div>
              </div>
            )}
          </form>
          <div className="card mt-6 overflow-hidden">
            {keyword === null ? (
              <div className="p-6">
                <Empty icon={SearchIcon} title="Search your invoices">
                  Leave the box empty and press Search to list everything.
                </Empty>
              </div>
            ) : keyword.items.length ? (
              <>
                <div className="border-b border-line px-5 py-3 text-sm text-muted">
                  <span className="num font-semibold text-ink">{keyword.total}</span> result{keyword.total === 1 ? "" : "s"}
                  {keyword.total > keyword.items.length && ` (showing first ${keyword.items.length})`}
                </div>
                <InvoiceTable items={keyword.items} />
              </>
            ) : (
              <div className="p-6">
                <Empty icon={SearchIcon} title="No matches">Try fewer filters or a shorter search term.</Empty>
              </div>
            )}
          </div>
        </>
      ) : (
        <>
          <form
            className="card p-5"
            onSubmit={(e) => {
              e.preventDefault();
              void runSemantic(semanticQ);
            }}
          >
            <div className="flex flex-col gap-3 sm:flex-row">
              <div className="relative flex-1">
                <Brain className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
                <input className="field !py-2.5 !pl-9" placeholder="Describe what you are looking for…" value={semanticQ} onChange={(e) => setSemanticQ(e.target.value)} maxLength={500} />
              </div>
              <button className="btn btn-primary" disabled={busy || semanticQ.trim().length < 2}>
                Search by meaning
              </button>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              {EXAMPLES.map((ex) => (
                <button type="button" key={ex} className="rounded-full border border-line-2 px-3 py-1 text-xs font-semibold text-ink-2 hover:border-accent hover:text-accent-ink" onClick={() => void runSemantic(ex)}>
                  {ex}
                </button>
              ))}
            </div>
          </form>
          <div className="mt-6 space-y-3">
            {semantic === null ? null : semantic.hits.length ? (
              <>
                {semantic.embedding_backend === "hash" && (
                  <p className="text-xs text-warn">The embedding model is unavailable, so results are ranked by word overlap rather than meaning.</p>
                )}
                {semantic.hits.map((h, i) => (
                  <Link
                    key={`${h.document_id}-${i}`}
                    href={`/documents/${h.document_id}`}
                    className="card rise block p-4 transition hover:-translate-y-0.5 hover:border-accent/40"
                    style={{ animationDelay: `${i * 30}ms` }}
                  >
                    <div className="mb-1.5 flex items-center gap-3">
                      <span className="truncate text-sm font-bold">{h.document_filename}</span>
                      <span className="rounded bg-paper-2 px-1.5 py-0.5 text-[10px] font-bold uppercase text-muted">
                        {h.kind === "invoice" ? "invoice summary" : h.page_number ? `page ${h.page_number}` : "text"}
                      </span>
                      <span className="ml-auto flex items-center gap-2">
                        <span className="h-1.5 w-16 overflow-hidden rounded-full bg-paper-2">
                          <span className="block h-full bg-accent" style={{ width: `${Math.max(0, Math.min(1, h.score)) * 100}%` }} />
                        </span>
                        <span className="num text-xs text-muted">{h.score.toFixed(2)}</span>
                      </span>
                    </div>
                    <p className="line-clamp-3 text-sm text-ink-2">{h.snippet}</p>
                  </Link>
                ))}
              </>
            ) : (
              <Empty icon={Brain} title="Nothing similar found" />
            )}
          </div>
        </>
      )}
    </div>
  );
}
