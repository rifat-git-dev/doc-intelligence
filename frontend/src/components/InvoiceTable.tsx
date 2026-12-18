"use client";

import Link from "next/link";
import { AlertTriangle, BadgeCheck, Pencil } from "lucide-react";
import { money } from "@/lib/format";
import type { InvoiceListItem } from "@/lib/types";

export function InvoiceTable({ items }: { items: InvoiceListItem[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[600px] text-sm xl:min-w-[820px]">
        <thead>
          <tr className="border-b border-line bg-paper/60 text-left">
            <th className="label px-5 py-3">Invoice</th>
            <th className="label px-3 py-3">Supplier → Customer</th>
            <th className="label hidden px-3 py-3 xl:table-cell">Date</th>
            <th className="label px-3 py-3 text-right">Total</th>
            <th className="label px-5 py-3">Status</th>
          </tr>
        </thead>
        <tbody>
          {items.map((i) => (
            <tr key={i.id} className="border-b border-line last:border-0 hover:bg-paper/70">
              <td className="px-5 py-3">
                <Link href={`/documents/${i.document_id}`} className="block">
                  <div className="num font-semibold text-ink hover:text-accent-ink">{i.invoice_number ?? "—"}</div>
                  <div className="max-w-[220px] truncate text-xs text-muted">{i.document_filename}</div>
                </Link>
              </td>
              <td className="px-3 py-3">
                <div className="max-w-[200px] truncate font-medium xl:max-w-[260px]">{i.supplier_name ?? <span className="text-muted">Unknown supplier</span>}</div>
                <div className="max-w-[200px] truncate text-xs xl:max-w-[260px] text-muted">{i.customer_name ?? "—"}</div>
              </td>
              <td className="num hidden whitespace-nowrap px-3 py-3 text-ink-2 xl:table-cell">{i.invoice_date ?? "—"}</td>
              <td className="num whitespace-nowrap px-3 py-3 text-right">
                <div className="font-semibold">{money(i.total, i.currency)}</div>
                <div className="text-xs text-muted xl:hidden">{i.invoice_date ?? "—"}</div>
              </td>
              <td className="px-5 py-3">
                <div className="flex flex-wrap items-center gap-1.5">
                  {i.needs_review ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-warn-soft px-2 py-0.5 text-xs font-bold text-warn">
                      <AlertTriangle className="h-3 w-3" /> {i.issue_count} issue{i.issue_count === 1 ? "" : "s"}
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-ok-soft px-2 py-0.5 text-xs font-bold text-ok">
                      <BadgeCheck className="h-3 w-3" /> OK
                    </span>
                  )}
                  {i.is_corrected && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-info-soft px-2 py-0.5 text-xs font-bold text-info">
                      <Pencil className="h-3 w-3" /> Edited
                    </span>
                  )}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
