import type { ReactNode } from "react";

import { Button } from "./Button";

export interface Column<T> {
  key: string;
  header: ReactNode;
  cell: (row: T) => ReactNode;
  className?: string;
}

/**
 * A table on wide screens; on phones each row becomes a card with its column
 * names beside the values, so nothing is hidden off the side of the screen.
 *
 * The roles repeat what the elements mean because Safari drops table semantics
 * once CSS changes their `display`.
 */
/* eslint-disable jsx-a11y/no-redundant-roles, jsx-a11y/no-interactive-element-to-noninteractive-role */
export function DataTable<T extends { id: number }>({ columns, rows, caption }: { columns: Column<T>[]; rows: T[]; caption: string }) {
  return (
    // `relative` keeps the visually hidden labels inside the scroll area; without it they widen the page on phones.
    <div className="relative overflow-x-auto">
      <table role="table" className="block w-full border-collapse text-left text-sm sm:table sm:min-w-[640px]">
        <caption className="sr-only">{caption}</caption>
        <thead role="rowgroup" className="sr-only sm:not-sr-only sm:table-header-group">
          <tr role="row" className="border-b border-line bg-canvas/60">
            {columns.map((c) => (
              <th key={c.key} role="columnheader" scope="col" className={`px-4 py-2.5 text-xs font-semibold tracking-wide text-muted uppercase ${c.className ?? ""}`}>
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody role="rowgroup" className="block sm:table-row-group">
          {rows.map((row) => (
            <tr key={row.id} role="row" className="block border-b border-line px-4 py-3 last:border-0 hover:bg-brand-50/40 sm:table-row sm:p-0">
              {columns.map((c, index) => (
                <td key={c.key} role="cell" className={`align-middle sm:px-4 sm:py-3 ${cellClass(c, index)}`}>
                  {index > 0 && typeof c.header === "string" && (
                    <span aria-hidden className="w-24 shrink-0 pt-0.5 text-xs font-medium text-muted sm:hidden">
                      {c.header}
                    </span>
                  )}
                  {c.cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
/* eslint-enable jsx-a11y/no-redundant-roles, jsx-a11y/no-interactive-element-to-noninteractive-role */

/** Secondary columns are marked `hidden md:table-cell` and stay hidden on phones too. */
function cellClass<T>({ className = "" }: Column<T>, index: number): string {
  if (className.split(" ").includes("hidden")) return className;
  return `${index === 0 ? "block pb-1" : "flex items-start gap-3 py-1"} sm:table-cell ${className}`;
}

export function Pagination({ page, pageSize, count, onPage }: { page: number; pageSize: number; count: number; onPage: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(count / pageSize));
  if (count === 0) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(count, page * pageSize);
  return (
    <nav aria-label="Pagination" className="flex items-center justify-between gap-3 border-t border-line px-4 py-3 text-sm">
      <p className="text-muted tabular">
        {from}–{to} of {count}
      </p>
      <div className="flex items-center gap-2">
        <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          Previous
        </Button>
        <span className="text-muted tabular" aria-current="page">
          Page {page} of {pages}
        </span>
        <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next
        </Button>
      </div>
    </nav>
  );
}
