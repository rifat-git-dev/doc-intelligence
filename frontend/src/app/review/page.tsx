"use client";

import { useState } from "react";
import { ChevronLeft, ChevronRight, PartyPopper } from "lucide-react";
import { qs, useApi } from "@/lib/api";
import type { InvoiceList } from "@/lib/types";
import { InvoiceTable } from "@/components/InvoiceTable";
import { Empty, ErrorBox, PageHeader, Skeleton } from "@/components/ui";

const PAGE = 25;

export default function ReviewPage() {
  const [offset, setOffset] = useState(0);
  const { data, error, loading, reload } = useApi<InvoiceList>(`/invoices${qs({ needs_review: true, limit: PAGE, offset })}`, {
    interval: 10000,
  });

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Review queue">
        Missing fields, totals that do not add up, possible duplicates and low-confidence readings land here. Open an
        invoice to correct it; it is re-validated on save.
      </PageHeader>
      {error && <ErrorBox message={error.message} onRetry={reload} />}
      <div className="card overflow-hidden">
        {loading && !data ? (
          <div className="space-y-2 p-5">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        ) : data && data.items.length ? (
          <InvoiceTable items={data.items} />
        ) : (
          <div className="p-6">
            <Empty icon={PartyPopper} title="Queue is clear">
              Nothing needs review right now.
            </Empty>
          </div>
        )}
      </div>
      {data && data.total > PAGE && (
        <div className="mt-4 flex items-center justify-end gap-3 text-sm">
          <span className="num text-muted">
            {offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}
          </span>
          <button className="btn btn-ghost !p-2" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)} aria-label="Previous page">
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
