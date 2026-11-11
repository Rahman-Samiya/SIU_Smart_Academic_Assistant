import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Save } from "lucide-react";
import { Fragment, useEffect, useState } from "react";
import { api, errorMessage } from "@/api/client";
import { hhmm, useAvailability, type AvailabilitySaved, type AvailabilityStatus } from "@/api/routine";
import { ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { Button, toast } from "@/components/ui/overlay";

const NEXT: Record<AvailabilityStatus, AvailabilityStatus> = { available: "preferred", preferred: "unavailable", unavailable: "available" };
const STYLE: Record<AvailabilityStatus, string> = {
  available: "border-line bg-surface text-muted",
  preferred: "border-brand-green/60 bg-soft-green text-ink",
  unavailable: "border-danger/50 bg-danger/10 text-danger",
};
const LABEL: Record<AvailabilityStatus, string> = { available: "Available", preferred: "Preferred", unavailable: "Unavailable" };

export default function AvailabilityPage() {
  const q = useAvailability();
  const qc = useQueryClient();
  const [cells, setCells] = useState<Map<string, AvailabilityStatus>>(new Map());
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<AvailabilitySaved | null>(null);

  useEffect(() => {
    if (q.data && !dirty) setCells(new Map(q.data.cells.map((c) => [`${c.day}:${c.slot_id}`, c.status])));
  }, [q.data, dirty]);

  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Skeleton className="h-96" />;
  const days = q.data.days.filter((d) => d.working);
  const slots = q.data.slots;
  const status = (k: string): AvailabilityStatus => cells.get(k) ?? "available";
  const toggle = (k: string) => {
    setCells((m) => { const n = new Map(m); n.set(k, NEXT[status(k)]); return n; });
    setDirty(true);
    setResult(null);
  };
  const counts = { preferred: 0, unavailable: 0 };
  cells.forEach((v) => { if (v !== "available") counts[v] += 1; });

  async function save() {
    setBusy(true);
    try {
      const body = { cells: [...cells.entries()].filter(([, v]) => v !== "available").map(([k, v]) => {
        const [day, slot] = k.split(":").map(Number);
        return { day, slot_id: slot, status: v };
      }) };
      const { data } = await api.put<AvailabilitySaved>("/teacher/availability", body, { timeout: 60_000 });
      setResult(data);
      setDirty(false);
      void qc.invalidateQueries({ queryKey: ["teacher"] });
      if (data.clashes.length === 0) toast.success(data.message);
    } catch (e) { toast.error(errorMessage(e)); }
    finally { setBusy(false); }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={q.data.semester ?? "Schedule"}
        title="Availability"
        description="Click a cell to cycle Available → Preferred → Unavailable. The routine generator never books you in an unavailable slot and tries to use your preferred ones."
        actions={<Button onClick={save} disabled={!dirty || busy}><Save size={16} /> {busy ? "Saving…" : "Save availability"}</Button>}
      />

      {result && result.clashes.length > 0 && (
        <div className="card flex items-start gap-3 border-brand-sun/60 bg-soft-sun p-4" role="status">
          <AlertTriangle size={20} className="mt-0.5 shrink-0 text-ink" />
          <div className="flex flex-col gap-1 text-sm">
            <span className="font-semibold">{result.message}</span>
            {result.clashes.map((c) => <span key={c.message} className="text-muted">{c.message}</span>)}
          </div>
        </div>
      )}

      <div className="flex flex-wrap gap-4 text-sm">
        {(["available", "preferred", "unavailable"] as const).map((s) => (
          <span key={s} className="flex items-center gap-2">
            <span className={`inline-block h-4 w-4 rounded border ${STYLE[s]}`} /> {LABEL[s]}
            {s !== "available" && <span className="font-mono text-xs text-muted">{counts[s]}</span>}
          </span>
        ))}
      </div>

      <div className="relative overflow-x-auto rounded-xl border border-line bg-surface p-3">
        <div className="grid min-w-[44rem] gap-1.5" style={{ gridTemplateColumns: `6.5rem repeat(${slots.length}, minmax(5.5rem, 1fr))` }}>
          <div />
          {slots.map((s) => (
            <div key={s.id} className="pb-1 text-center">
              <div className="text-xs font-semibold">{s.label}</div>
              <div className="font-mono text-[0.68rem] text-muted">{hhmm(s.start)}–{hhmm(s.end)}</div>
            </div>
          ))}
          {days.map((d) => (
            <Fragment key={d.day}>
              <div className="flex items-center text-sm font-semibold">{d.name}</div>
              {slots.map((s) => {
                const k = `${d.day}:${s.id}`;
                const st = status(k);
                return (
                  <button key={k} onClick={() => toggle(k)} aria-label={`${d.name} ${s.label}: ${LABEL[st]}`}
                          className={`h-12 rounded-lg border text-xs font-semibold transition hover:brightness-95 ${STYLE[st]}`}>
                    {st === "available" ? "" : LABEL[st]}
                  </button>
                );
              })}
            </Fragment>
          ))}
        </div>
      </div>
    </div>
  );
}
