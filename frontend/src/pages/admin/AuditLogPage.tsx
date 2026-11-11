import { ChevronDown, ChevronRight, ScrollText } from "lucide-react";
import { Fragment, useState } from "react";
import { useAdminList, useAuditFacets, type AuditEntry } from "@/api/admin";
import { Badge, EmptyState, ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { inputClass, Select } from "@/components/ui/form";
import { Pagination } from "@/components/ui/table";

const ACTION_TONE: Record<string, "green" | "sky" | "sun" | "danger" | "neutral"> = {
  create: "green", import: "green", generate: "green", enroll: "green",
  update: "sky", assign_teacher: "sky",
  delete: "danger", unenroll: "danger",
  reset_password: "sun",
};

const humanize = (s: string) => s.replace(/_/g, " ");

function when(iso: string) {
  const d = new Date(/[zZ]$/.test(iso) ? iso : `${iso}Z`);
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Dhaka",
  }).format(d);
}

function show(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "—";
  if (typeof v === "boolean") return v ? "yes" : "no";
  return String(v);
}

export default function AuditLogPage() {
  const [entity, setEntity] = useState("");
  const [action, setAction] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const facets = useAuditFacets();
  const list = useAdminList<AuditEntry>("audit-logs", { entity_type: entity, action, date_from: from, date_to: to, page, page_size: 30 });
  const reset = <T,>(fn: (v: T) => void) => (v: T) => { fn(v); setPage(1); };

  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Insights" title="Audit log"
                  description="Every change made in the admin panel: who made it, when, and what it was before and after." />

      <div className="flex flex-wrap items-center gap-3">
        <Select id="au-entity" aria-label="Record type" value={entity} onChange={reset(setEntity)} className="sm:w-44" placeholder="All record types"
                options={(facets.data?.entity_types ?? []).map((e) => ({ value: e, label: humanize(e) }))} />
        <Select id="au-action" aria-label="Action" value={action} onChange={reset(setAction)} className="sm:w-40" placeholder="All actions"
                options={(facets.data?.actions ?? []).map((a) => ({ value: a, label: humanize(a) }))} />
        <input type="date" aria-label="From date" value={from} onChange={(e) => reset(setFrom)(e.target.value)} className={`${inputClass} sm:w-40`} />
        <span className="text-muted">to</span>
        <input type="date" aria-label="To date" value={to} onChange={(e) => reset(setTo)(e.target.value)} className={`${inputClass} sm:w-40`} />
      </div>

      {list.error ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : (
        <div className="card flex flex-col gap-3 px-5 pb-4 pt-4">
          <div className="-mx-5 overflow-x-auto">
            <table className="w-full min-w-[680px] text-sm">
              <thead>
                <tr className="border-b border-line text-left">
                  {["", "When", "Who", "Action", "Record"].map((h, i) => <th key={i} className="eyebrow px-5 pb-2 font-semibold">{h}</th>)}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {list.isLoading && !list.data && (
                  <tr><td colSpan={5} className="px-5 py-3"><Skeleton className="h-40" /></td></tr>
                )}
                {list.data?.items.map((a) => {
                  const expanded = open === a.id;
                  const hasDetail = Boolean(a.before || a.after);
                  return (
                    <Fragment key={a.id}>
                      <tr className={`${hasDetail ? "cursor-pointer" : ""} hover:bg-sunken/50`}
                          onClick={() => hasDetail && setOpen(expanded ? null : a.id)}>
                        <td className="w-8 pl-5 text-muted">
                          {hasDetail && (
                            <button aria-expanded={expanded} aria-label={expanded ? "Hide details" : "Show details"}
                                    onClick={(e) => { e.stopPropagation(); setOpen(expanded ? null : a.id); }}>
                              {expanded ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                            </button>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-5 py-3 font-mono text-xs">{when(a.created_at)}</td>
                        <td className="px-5 py-3">{a.actor_name ?? <span className="text-muted">System</span>}</td>
                        <td className="px-5 py-3"><Badge tone={ACTION_TONE[a.action] ?? "neutral"}>{humanize(a.action)}</Badge></td>
                        <td className="px-5 py-3">
                          <span className="text-muted">{humanize(a.entity_type)}</span>
                          {a.summary && <span className="ml-2 font-mono font-semibold">{a.summary}</span>}
                        </td>
                      </tr>
                      {expanded && (
                        <tr className="bg-sunken/40">
                          <td />
                          <td colSpan={4} className="px-5 py-3"><Diff entry={a} /></td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
            {list.data && list.data.items.length === 0 && (
              <div className="px-5 py-8">
                <EmptyState icon={<ScrollText size={28} />} title="No changes match these filters" />
              </div>
            )}
          </div>
          {list.data && <Pagination page={page} pageSize={30} total={list.data.total} onPage={setPage} />}
        </div>
      )}
    </div>
  );
}

function Diff({ entry }: { entry: AuditEntry }) {
  const keys = [...new Set([...Object.keys(entry.before ?? {}), ...Object.keys(entry.after ?? {})])];
  return (
    <div className="flex flex-col gap-2">
      <table className="text-sm">
        <thead>
          <tr className="text-left"><th className="eyebrow pr-6">Field</th><th className="eyebrow pr-6">Before</th><th className="eyebrow">After</th></tr>
        </thead>
        <tbody>
          {keys.map((k) => {
            const b = entry.before ? show(entry.before[k]) : "—";
            const a = entry.after ? show(entry.after[k]) : "—";
            const same = entry.before && entry.after && b === a; // context, e.g. the record's label
            return (
              <tr key={k}>
                <td className="py-1 pr-6 font-mono text-xs text-muted">{humanize(k)}</td>
                <td className={`py-1 pr-6 ${same ? "text-muted" : "text-danger/90 line-through decoration-danger/40"}`}>{b}</td>
                <td className={`py-1 ${same ? "text-muted" : "font-semibold text-ink"}`}>{a}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {entry.ip && <p className="font-mono text-xs text-muted">From {entry.ip}</p>}
    </div>
  );
}
