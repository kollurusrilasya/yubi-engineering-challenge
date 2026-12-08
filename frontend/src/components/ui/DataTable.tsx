import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

export interface Col<T> {
  key: string; header: string; render: (r: T) => ReactNode; sortKey?: string; align?: "right"; className?: string;
}

export function DataTable<T>({ cols, rows, rowKey, sort, desc, onSort, onRowClick, empty }: {
  cols: Col<T>[]; rows: T[]; rowKey: (r: T) => string; sort?: string; desc?: boolean;
  onSort?: (key: string) => void; onRowClick?: (r: T) => void; empty?: ReactNode;
}) {
  if (!rows.length) return <div className="py-10 text-center text-sm text-muted">{empty ?? "No rows match."}</div>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-line bg-raised/50">
            {cols.map((c) => {
              const active = sort && c.sortKey === sort;
              return (
                <th key={c.key} scope="col" aria-sort={active ? (desc ? "descending" : "ascending") : undefined}
                  className={`whitespace-nowrap px-4 py-2.5 text-[11px] font-medium uppercase tracking-wider text-faint ${c.align === "right" ? "text-right" : ""}`}>
                  {c.sortKey && onSort ? (
                    <button className="inline-flex items-center gap-1 uppercase hover:text-fg" onClick={() => onSort(c.sortKey!)}>
                      {c.header}{active && (desc ? <ArrowDown className="h-3 w-3" /> : <ArrowUp className="h-3 w-3" />)}
                    </button>
                  ) : c.header}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={rowKey(r)} onClick={onRowClick ? () => onRowClick(r) : undefined}
              onKeyDown={onRowClick ? (e) => e.key === "Enter" && onRowClick(r) : undefined} tabIndex={onRowClick ? 0 : undefined}
              className={`border-b border-line/60 last:border-0 ${onRowClick ? "cursor-pointer hover:bg-raised/60" : ""}`}>
              {cols.map((c) => (
                <td key={c.key} className={`whitespace-nowrap px-4 py-2.5 ${c.align === "right" ? "num text-right" : ""} ${c.className ?? ""}`}>{c.render(r)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total ? (page - 1) * pageSize + 1 : 0;
  return (
    <div className="flex items-center justify-between border-t border-line px-4 py-3 text-xs text-muted">
      <span className="num">{from}–{Math.min(page * pageSize, total)} of {total.toLocaleString("en-IN")}</span>
      <div className="flex items-center gap-1">
        <button className="btn !px-2 !py-1" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page"><ChevronLeft className="h-4 w-4" /></button>
        <span className="num px-2">{page} / {pages}</span>
        <button className="btn !px-2 !py-1" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page"><ChevronRight className="h-4 w-4" /></button>
      </div>
    </div>
  );
}

export const inputCls = "rounded-lg border border-line bg-raised px-3 py-2 text-sm text-fg placeholder:text-faint focus:border-brand focus:outline-none";
