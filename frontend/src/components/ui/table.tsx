import { ChevronLeft, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { Skeleton } from "./index";

export interface Column<T> {
  key: string;
  header: ReactNode;
  render: (row: T) => ReactNode;
  className?: string;
  headerClassName?: string;
}

export function DataTable<T>(props: {
  columns: Column<T>[];
  rows: T[] | undefined;
  rowKey: (row: T) => string | number;
  loading?: boolean;
  empty: ReactNode;
  minWidth?: number;
  rowClassName?: (row: T) => string;
}) {
  const { columns, rows, loading } = props;
  return (
    // `relative` keeps absolutely positioned children (e.g. sr-only headers) inside the
    // scroll box; otherwise they widen the whole page on phones.
    <div className="relative -mx-5 overflow-x-auto">
      <table className="w-full text-sm" style={{ minWidth: props.minWidth ?? 640 }}>
        <thead>
          <tr className="border-b border-line text-left">
            {columns.map((c) => (
              <th key={c.key} scope="col" className={`eyebrow whitespace-nowrap px-5 pb-2 font-semibold ${c.headerClassName ?? ""}`}>
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {loading && !rows
            ? Array.from({ length: 5 }, (_, i) => (
                <tr key={i}>
                  <td colSpan={columns.length} className="px-5 py-3"><Skeleton className="h-6" /></td>
                </tr>
              ))
            : rows?.map((row) => (
                <tr key={props.rowKey(row)} className={`align-top transition-colors hover:bg-sunken/50 ${props.rowClassName?.(row) ?? ""}`}>
                  {columns.map((c) => (
                    <td key={c.key} className={`px-5 py-3 ${c.className ?? ""}`}>{c.render(row)}</td>
                  ))}
                </tr>
              ))}
        </tbody>
      </table>
      {!loading && rows && rows.length === 0 && <div className="px-5 py-8">{props.empty}</div>}
    </div>
  );
}

export function Pagination(props: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(props.total / props.pageSize));
  if (props.total <= props.pageSize) {
    return <p className="font-mono text-xs text-muted">{props.total} {props.total === 1 ? "record" : "records"}</p>;
  }
  const from = (props.page - 1) * props.pageSize + 1;
  const to = Math.min(props.total, props.page * props.pageSize);
  return (
    <div className="flex items-center justify-between gap-3">
      <p className="font-mono text-xs text-muted">{from}–{to} of {props.total}</p>
      <div className="flex items-center gap-1">
        <button className="rounded-lg p-1.5 text-muted hover:bg-sunken hover:text-ink disabled:opacity-40"
                disabled={props.page <= 1} onClick={() => props.onPage(props.page - 1)} aria-label="Previous page">
          <ChevronLeft size={18} />
        </button>
        <span className="font-mono text-xs">{props.page} / {pages}</span>
        <button className="rounded-lg p-1.5 text-muted hover:bg-sunken hover:text-ink disabled:opacity-40"
                disabled={props.page >= pages} onClick={() => props.onPage(props.page + 1)} aria-label="Next page">
          <ChevronRight size={18} />
        </button>
      </div>
    </div>
  );
}

/** Tabs kept in the URL (?tab=), so a tab can be linked and survives reload. */
export function Tabs<K extends string>(props: { tabs: { key: K; label: string }[]; children: (active: K) => ReactNode }) {
  const [params, setParams] = useSearchParams();
  const requested = params.get("tab") as K | null;
  const active = props.tabs.some((t) => t.key === requested) ? (requested as K) : props.tabs[0].key;
  return (
    <div className="flex flex-col gap-5">
      <div role="tablist" className="-mx-1 flex gap-1 overflow-x-auto border-b border-line px-1">
        {props.tabs.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={t.key === active}
            onClick={() => { const next = new URLSearchParams(params); next.set("tab", t.key); setParams(next, { replace: true }); }}
            className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-semibold transition-colors ${
              t.key === active ? "border-brand-sun text-ink" : "border-transparent text-muted hover:text-ink"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" key={active}>{props.children(active)}</div>
    </div>
  );
}
