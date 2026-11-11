import { AlertTriangle, CalendarDays, CheckCircle2, Clock3, Cpu, Plus, Trash2, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { errorMessage } from "@/api/client";
import {
  hhmm, slotText, useRoutineAction, useRoutines, useRoutineSetup, type RoutineSummary, type Slot,
} from "@/api/routine";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { inputClass } from "@/components/ui/form";
import { Button, Modal, toast } from "@/components/ui/overlay";
import { shortDate } from "@/lib/format";

export const STATUS_TONE = { draft: "neutral", approved: "sky", published: "green", archived: "neutral" } as const;

export default function ClassRoutinePage() {
  const setup = useRoutineSetup();
  const routines = useRoutines();
  const [alternatives, setAlternatives] = useState(3);
  const [seconds, setSeconds] = useState(15);
  const [editingSlots, setEditingSlots] = useState(false);
  const generate = useRoutineAction<void, RoutineSummary[]>("post", () => "/admin/routines/generate", {
    timeout: 6 * 60_000, body: () => ({ alternatives, time_limit: seconds }),
  });
  const setDays = useRoutineAction<number[]>("put", () => "/admin/routine-setup/days", { body: (d) => ({ working_days: d }) });

  if (setup.error) return <ErrorState error={setup.error} onRetry={() => setup.refetch()} />;
  const s = setup.data;
  const errors = s?.issues.filter((i) => i.severity === "error") ?? [];
  const working = s?.days.filter((d) => d.working).map((d) => d.day) ?? [];

  async function run() {
    try {
      const made = await generate.mutateAsync();
      toast.success(`${made.length} routine${made.length > 1 ? "s" : ""} generated. Compare them below.`);
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={`Scheduling · ${s?.semester ?? ""}`}
        title="Class routine"
        description="Generate clash-free weekly routines, compare them, fix anything by hand, then publish to students and teachers."
      />

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[1fr_380px]">
        <Panel title="Week & time slots" meta={s ? `${working.length} days × ${s.slots.length} slots` : undefined}>
          {!s ? <Skeleton className="h-32" /> : (
            <div className="flex flex-col gap-5">
              <div className="flex flex-col gap-2">
                <span className="text-sm font-semibold">Working days</span>
                <div className="flex flex-wrap gap-2" role="group" aria-label="Working days">
                  {s.days.map((d) => {
                    const on = d.working;
                    return (
                      <button key={d.day} aria-pressed={on} disabled={setDays.isPending}
                              onClick={() => {
                                const next = on ? working.filter((x) => x !== d.day) : [...working, d.day];
                                if (next.length === 0) return;
                                setDays.mutate(next, { onError: (e) => toast.error(errorMessage(e)) });
                              }}
                              className={`rounded-full border px-3 py-1 text-sm transition ${on
                                ? "border-brand-green/50 bg-soft-green font-semibold" : "border-line text-muted line-through decoration-muted/50"}`}>
                        {d.name.slice(0, 3)}
                      </button>
                    );
                  })}
                </div>
              </div>
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold">Class time slots</span>
                  <Button size="sm" variant="secondary" onClick={() => setEditingSlots(true)}><Clock3 size={14} /> Edit slots</Button>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {s.slots.map((sl) => (
                    <span key={sl.id} className="flex items-center gap-1.5">
                      <span className="rounded-md bg-sunken px-2 py-1 font-mono text-xs">{slotText(sl)}</span>
                      {sl.break_after && <span className="font-mono text-[0.65rem] uppercase text-muted">break</span>}
                    </span>
                  ))}
                </div>
                <p className="text-xs text-muted">A lab only runs in back-to-back slots, never across a break.</p>
              </div>
            </div>
          )}
        </Panel>

        <Panel title="Generate" meta="OR-Tools CP-SAT">
          {!s ? <Skeleton className="h-40" /> : (
            <div className="flex flex-col gap-4">
              <dl className="grid grid-cols-3 gap-2 text-center">
                {[["Course sections", s.offerings], ["Classes / week", s.meetings], ["Rooms", Object.values(s.rooms).reduce((a, b) => a + b, 0)]].map(([k, v]) => (
                  <div key={k} className="rounded-lg bg-sunken px-2 py-2">
                    <dd className="font-display text-xl font-bold tabular-nums">{v}</dd>
                    <dt className="text-[0.7rem] text-muted">{k}</dt>
                  </div>
                ))}
              </dl>
              {errors.length > 0 ? (
                <div className="flex flex-col gap-1.5 rounded-lg bg-danger/10 p-3 text-sm" role="alert">
                  <span className="flex items-center gap-2 font-semibold text-danger"><AlertTriangle size={16} /> Fix these first</span>
                  {errors.slice(0, 4).map((i) => <span key={i.message}>{i.message}</span>)}
                  {s.unassigned > 0 && <Link to="/admin/assignments" className="font-semibold text-brand-sky hover:underline">Go to course assignment</Link>}
                </div>
              ) : (
                <>
                  <div className="flex flex-col gap-1.5">
                    <span className="text-sm font-semibold">Alternatives to compare</span>
                    <div className="grid grid-cols-3 gap-1 rounded-lg bg-sunken p-1" role="radiogroup" aria-label="Alternatives">
                      {[1, 2, 3].map((n) => (
                        <button key={n} role="radio" aria-checked={alternatives === n} onClick={() => setAlternatives(n)}
                                className={`rounded-md py-1.5 text-sm font-semibold ${alternatives === n ? "bg-surface shadow" : "text-muted"}`}>{n}</button>
                      ))}
                    </div>
                  </div>
                  <label className="flex flex-col gap-1.5 text-sm font-semibold" htmlFor="gen-time">
                    Time to search each one
                    <select id="gen-time" value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} className={inputClass}>
                      {[10, 15, 30, 60].map((n) => <option key={n} value={n}>{n} seconds</option>)}
                    </select>
                  </label>
                  <Button onClick={run} disabled={generate.isPending}>
                    <Wand2 size={17} /> {generate.isPending ? `Solving… up to ${alternatives * seconds}s` : "Generate routines"}
                  </Button>
                </>
              )}
            </div>
          )}
        </Panel>
      </div>

      <Panel title="Routines" meta={routines.data ? `${routines.data.length} saved` : undefined}>
        {routines.isLoading ? <Skeleton className="h-40" /> : routines.data && routines.data.length > 0 ? (
          <CompareTable rows={routines.data} />
        ) : (
          <EmptyState icon={<CalendarDays size={28} />} title="No routines yet">
            Generate one above. Nothing is visible to students until you publish.
          </EmptyState>
        )}
      </Panel>

      {s && <SlotsDialog open={editingSlots} onClose={() => setEditingSlots(false)} slots={s.slots} />}
      {generate.isPending && <SolvingOverlay seconds={alternatives * seconds} />}
    </div>
  );
}

function SolvingOverlay({ seconds }: { seconds: number }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setElapsed((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="fixed inset-x-0 bottom-6 z-40 mx-auto flex w-[min(92vw,420px)] items-center gap-3 rounded-xl border border-line bg-surface px-4 py-3 shadow-window" role="status">
      <Cpu size={20} className="animate-pulse text-brand-sky" />
      <div className="flex-1">
        <div className="text-sm font-semibold">Searching for clash-free routines…</div>
        <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-sunken">
          <div className="h-full rounded-full bg-brand-sky transition-all" style={{ width: `${Math.min(100, (elapsed / seconds) * 100)}%` }} />
        </div>
      </div>
      <span className="font-mono text-xs text-muted">{elapsed}s</span>
    </div>
  );
}

const pct = (v?: number | null) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`);

function CompareTable({ rows }: { rows: RoutineSummary[] }) {
  const live = rows.filter((r) => r.status !== "archived");
  const best = (key: keyof RoutineSummary["stats"], dir: "min" | "max") => {
    const vals = live.map((r) => r.stats[key]).filter((v): v is number => typeof v === "number");
    if (vals.length < 2) return undefined;
    return dir === "min" ? Math.min(...vals) : Math.max(...vals);
  };
  const bests = {
    student_gaps: best("student_gaps", "min"), max_daily_load: best("max_daily_load", "min"),
    teacher_gaps: best("teacher_gaps", "min"), preferred_hit_rate: best("preferred_hit_rate", "max"),
  };
  const mark = (r: RoutineSummary, key: keyof typeof bests) =>
    r.status !== "archived" && bests[key] !== undefined && r.stats[key] === bests[key] ? "font-semibold text-brand-green" : "";
  return (
    <div className="relative -mx-5 overflow-x-auto">
      <table className="w-full min-w-[860px] text-sm">
        <thead>
          <tr className="border-b border-line text-left">
            {["Routine", "Status", "Clashes", "Student gaps", "Max classes / day", "Teacher gaps", "Preferred slots", "Exam halls used", "Solved in", ""].map((h) => (
              <th key={h} className="eyebrow whitespace-nowrap px-4 pb-2 font-semibold first:pl-5">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r) => (
            <tr key={r.id} className={r.status === "archived" ? "text-muted" : ""}>
              <td className="min-w-[15rem] px-4 py-3 pl-5">
                <Link to={`/admin/class-routine/${r.id}`} className="font-semibold hover:text-brand-sky hover:underline">{r.name}</Link>
                <div className="text-xs text-muted">{shortDate(r.created_at)}{r.stats.moved !== undefined && ` · ${r.stats.moved} class(es) moved by repair`}{r.stats.edited && " · edited by hand"}</div>
              </td>
              <td className="px-4 py-3"><Badge tone={STATUS_TONE[r.status]}>{r.status}</Badge></td>
              <td className="px-4 py-3">
                {r.errors > 0
                  ? <span className="inline-flex items-center gap-1 font-semibold text-danger"><AlertTriangle size={14} />{r.errors}</span>
                  : <span className="inline-flex items-center gap-1 text-brand-green"><CheckCircle2 size={14} />None</span>}
              </td>
              <td className={`px-4 py-3 font-mono tabular-nums ${mark(r, "student_gaps")}`}>{r.stats.student_gaps ?? "—"}</td>
              <td className={`px-4 py-3 font-mono tabular-nums ${mark(r, "max_daily_load")}`}>{r.stats.max_daily_load ?? "—"}</td>
              <td className={`px-4 py-3 font-mono tabular-nums ${mark(r, "teacher_gaps")}`}>{r.stats.teacher_gaps ?? "—"}</td>
              <td className={`px-4 py-3 font-mono tabular-nums ${mark(r, "preferred_hit_rate")}`}>{pct(r.stats.preferred_hit_rate)}</td>
              <td className="px-4 py-3 font-mono tabular-nums">{r.stats.hall_classes ?? "—"}</td>
              <td className="px-4 py-3 font-mono tabular-nums text-muted">{r.stats.seconds !== undefined ? `${r.stats.seconds}s` : "—"}</td>
              <td className="px-4 py-3 text-right">
                <Link to={`/admin/class-routine/${r.id}`} className="whitespace-nowrap text-sm font-semibold text-brand-sky hover:underline">
                  {r.status === "draft" || r.status === "approved" ? "Review & edit" : "View"}
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="px-5 pt-3 text-xs text-muted">Best value in each column is shown in green. Lower is better, except preferred slots.</p>
    </div>
  );
}

function SlotsDialog({ open, onClose, slots }: { open: boolean; onClose: () => void; slots: Slot[] }) {
  const [rows, setRows] = useState(slots.map((s) => ({ label: s.label, start: hhmm(s.start), end: hhmm(s.end) })));
  const save = useRoutineAction<typeof rows>("put", () => "/admin/time-slots", { body: (r) => ({ slots: r }) });
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) { setRows(slots.map((s) => ({ label: s.label, start: hhmm(s.start), end: hhmm(s.end) }))); setError(null); }
  }, [open, slots]);
  const set = (i: number, k: "label" | "start" | "end", v: string) => setRows((r) => r.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  return (
    <Modal open={open} onClose={onClose} title="Class time slots"
           description="A gap longer than 15 minutes between two slots counts as a break; labs can't run across it."
           footer={<>
             <Button variant="ghost" onClick={onClose}>Cancel</Button>
             <Button disabled={save.isPending} onClick={async () => {
               setError(null);
               try { await save.mutateAsync(rows); toast.success("Time slots saved."); onClose(); }
               catch (e) { setError(errorMessage(e)); }
             }}>{save.isPending ? "Saving…" : "Save slots"}</Button>
           </>}>
      <div className="flex flex-col gap-3">
        {error && <p className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">{error}</p>}
        {rows.map((r, i) => (
          <div key={i} className="grid grid-cols-[1fr_7rem_7rem_auto] items-center gap-2">
            <input aria-label={`Slot ${i + 1} name`} className={inputClass} value={r.label} onChange={(e) => set(i, "label", e.target.value)} />
            <input aria-label={`Slot ${i + 1} start`} type="time" className={inputClass} value={r.start} onChange={(e) => set(i, "start", e.target.value)} />
            <input aria-label={`Slot ${i + 1} end`} type="time" className={inputClass} value={r.end} onChange={(e) => set(i, "end", e.target.value)} />
            <button className="rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger disabled:opacity-30" disabled={rows.length === 1}
                    aria-label={`Remove slot ${i + 1}`} onClick={() => setRows((x) => x.filter((_, j) => j !== i))}><Trash2 size={16} /></button>
          </div>
        ))}
        <Button variant="secondary" size="sm" className="self-start" onClick={() => {
          // New slot: 10 minutes after the last one ends, 50 minutes long.
          const toMin = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
          const fmt = (m: number) => `${String(Math.floor(m / 60) % 24).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
          const start = toMin(rows[rows.length - 1]?.end ?? "08:50") + 10;
          setRows((x) => [...x, { label: `Slot ${x.length + 1}`, start: fmt(start), end: fmt(start + 50) }]);
        }}><Plus size={15} /> Add slot</Button>
      </div>
    </Modal>
  );
}
