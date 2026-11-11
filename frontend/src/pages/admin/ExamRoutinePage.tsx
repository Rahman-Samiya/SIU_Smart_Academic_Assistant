import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CalendarRange, CheckCircle2, Cpu, Plus, Trash2, Users, Wand2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "@/api/client";
import {
  dayLabel, EXAM_TYPE_LABEL, useExamSchedules, useExamSetup, type ExamCheck, type ExamConfig, type ExamSetup,
  type ExamSummary, type ExamType,
} from "@/api/exam";
import { hhmm, useRoutineAction } from "@/api/routine";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, inputClass } from "@/components/ui/form";
import { Button, toast } from "@/components/ui/overlay";
import { shortDate } from "@/lib/format";
import { STATUS_TONE } from "./ClassRoutinePage";

const WEEK = [5, 6, 0, 1, 2, 3, 4];
const DAY = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

function initialConfig(s: ExamSetup): ExamConfig {
  return {
    title: `${s.semester} Mid-term`, exam_type: "mid", start_date: s.defaults.start_date, end_date: s.defaults.end_date,
    department_ids: [], slot_times: s.defaults.slot_times.map((t) => ({ start: hhmm(t.start), end: hhmm(t.end) })),
    weekly_off_days: s.defaults.weekly_off_days, min_gap_days: s.defaults.min_gap_days,
    max_exams_per_day: s.defaults.max_exams_per_day, allow_shared_rooms: true, seat_strategy: "roll", include_labs: false,
  };
}

export default function ExamRoutinePage() {
  const setup = useExamSetup();
  const schedules = useExamSchedules();
  const [cfg, setCfg] = useState<ExamConfig | null>(null);
  const [alternatives, setAlternatives] = useState(2);
  const [seconds, setSeconds] = useState(10);
  useEffect(() => { if (setup.data && !cfg) setCfg(initialConfig(setup.data)); }, [setup.data, cfg]);

  const debounced = useDebounced(cfg, 450);
  const check = useQuery({
    queryKey: ["admin", "exam-check", debounced],
    queryFn: async () => (await api.post<ExamCheck>("/admin/exam-routines/check", debounced)).data,
    enabled: Boolean(debounced && debounced.title.length >= 3 && debounced.start_date && debounced.end_date),
    retry: false,
  });
  const generate = useRoutineAction<void, ExamSummary[]>("post", () => "/admin/exam-routines/generate", {
    timeout: 8 * 60_000, body: () => ({ ...cfg, alternatives, time_limit: seconds }),
  });

  if (setup.error) return <ErrorState error={setup.error} onRetry={() => setup.refetch()} />;
  const s = setup.data;
  const set = <K extends keyof ExamConfig>(k: K, v: ExamConfig[K]) => setCfg((c) => (c ? { ...c, [k]: v } : c));
  const errors = check.data?.issues.filter((i) => i.severity === "error") ?? [];

  async function run() {
    try {
      const made = await generate.mutateAsync();
      toast.success(`${made.length} exam schedule${made.length > 1 ? "s" : ""} generated. Compare them below.`);
    } catch (err) { toast.error(errorMessage(err)); }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={`Scheduling · ${s?.semester ?? ""}`}
        title="Exam routine"
        description="Pick the exam period and rules. The generator keeps every student clash-free (retakes included), splits big courses across rooms, seats everyone and assigns invigilators."
        actions={s && s.pending_unavailable > 0 && (
          <Link to="/admin/seat-plan?tab=leave" className="text-sm font-semibold text-brand-sky hover:underline">
            {s.pending_unavailable} leave request{s.pending_unavailable > 1 ? "s" : ""} to review
          </Link>
        )}
      />

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[1fr_400px]">
        <Panel title="Exam period & rules" meta={s ? `${s.rooms.length} rooms · ${s.total_seats} seats · ${s.teachers} invigilators` : undefined}>
          {!s || !cfg ? <Skeleton className="h-96" /> : <ConfigForm s={s} cfg={cfg} set={set} />}
        </Panel>

        <Panel title="Check & generate" meta="OR-Tools CP-SAT">
          {!cfg ? <Skeleton className="h-64" /> : (
            <div className="flex flex-col gap-4">
              <CheckSummary check={check.data} loading={check.isFetching} error={check.error} />
              {errors.length === 0 && check.data && (
                <>
                  <div className="flex flex-col gap-1.5">
                    <span className="text-sm font-semibold">Alternatives to compare</span>
                    <Segmented label="Alternatives" value={alternatives} options={[1, 2, 3]} onChange={setAlternatives} />
                  </div>
                  <label className="flex flex-col gap-1.5 text-sm font-semibold" htmlFor="ex-time">
                    Time to search each one
                    <select id="ex-time" value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} className={inputClass}>
                      {[5, 10, 20, 40].map((n) => <option key={n} value={n}>{n} seconds</option>)}
                    </select>
                  </label>
                  <Button onClick={run} disabled={generate.isPending || check.isFetching}>
                    <Wand2 size={17} /> {generate.isPending ? "Generating…" : "Generate exam schedules"}
                  </Button>
                </>
              )}
            </div>
          )}
        </Panel>
      </div>

      <Panel title="Exam schedules" meta={schedules.data ? `${schedules.data.length} saved` : undefined}>
        {schedules.isLoading ? <Skeleton className="h-40" /> : schedules.data && schedules.data.length > 0 ? (
          <CompareTable rows={schedules.data} />
        ) : (
          <EmptyState icon={<CalendarRange size={28} />} title="No exam schedules yet">
            Generate one above. Students see nothing until you publish, and admit cards are issued then.
          </EmptyState>
        )}
      </Panel>
      {generate.isPending && <SolvingOverlay seconds={alternatives * (seconds + 4)} />}
    </div>
  );
}

function Segmented<T extends string | number>(p: { label: string; value: T; options: T[]; onChange: (v: T) => void; render?: (v: T) => string }) {
  return (
    <div className={`grid gap-1 rounded-lg bg-sunken p-1`} style={{ gridTemplateColumns: `repeat(${p.options.length}, minmax(0, 1fr))` }} role="radiogroup" aria-label={p.label}>
      {p.options.map((o) => (
        <button key={String(o)} type="button" role="radio" aria-checked={p.value === o} onClick={() => p.onChange(o)}
                className={`rounded-md px-2 py-1.5 text-sm font-semibold ${p.value === o ? "bg-surface shadow" : "text-muted hover:text-ink"}`}>
          {p.render ? p.render(o) : String(o)}
        </button>
      ))}
    </div>
  );
}

function Toggle(p: { checked: boolean; onChange: (v: boolean) => void; title: string; hint: string }) {
  return (
    <label className="flex items-start gap-3 rounded-lg border border-line px-3 py-2.5">
      <input type="checkbox" checked={p.checked} onChange={(e) => p.onChange(e.target.checked)} className="mt-1 h-4 w-4 accent-[rgb(var(--green))]" />
      <span className="flex flex-col">
        <span className="text-sm font-semibold">{p.title}</span>
        <span className="text-xs text-muted">{p.hint}</span>
      </span>
    </label>
  );
}

function ConfigForm({ s, cfg, set }: { s: ExamSetup; cfg: ExamConfig; set: <K extends keyof ExamConfig>(k: K, v: ExamConfig[K]) => void }) {
  const holidays = s.holidays.filter((h) => h.day >= cfg.start_date && h.day <= cfg.end_date);
  const setSlot = (i: number, k: "start" | "end", v: string) => set("slot_times", cfg.slot_times.map((t, j) => (j === i ? { ...t, [k]: v } : t)));
  return (
    <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
      <Field id="ex-title" label="Title" required className="md:col-span-2">
        <input id="ex-title" className={inputClass} value={cfg.title} maxLength={150} onChange={(e) => set("title", e.target.value)} />
      </Field>
      <div className="flex flex-col gap-1.5 md:col-span-2">
        <span className="text-sm font-semibold">Exam</span>
        <Segmented<ExamType> label="Exam type" value={cfg.exam_type} options={["ct", "mid", "final"]} render={(v) => EXAM_TYPE_LABEL[v]}
                             onChange={(v) => set("exam_type", v)} />
      </div>
      <Field id="ex-start" label="First day" required>
        <input id="ex-start" type="date" className={inputClass} value={cfg.start_date} onChange={(e) => set("start_date", e.target.value)} />
      </Field>
      <Field id="ex-end" label="Last day" required>
        <input id="ex-end" type="date" className={inputClass} value={cfg.end_date} min={cfg.start_date} onChange={(e) => set("end_date", e.target.value)} />
      </Field>
      {holidays.length > 0 && (
        <p className="-mt-2 flex flex-wrap gap-1.5 text-xs text-muted md:col-span-2">
          Holidays in this period (no exams):
          {holidays.map((h) => <Badge key={h.day} tone="sun">{dayLabel(h.day)} · {h.title}</Badge>)}
        </p>
      )}

      <div className="flex flex-col gap-2 md:col-span-2">
        <span className="text-sm font-semibold">Departments</span>
        <div className="flex flex-wrap gap-2">
          {s.departments.map((d) => {
            const on = cfg.department_ids.length === 0 || cfg.department_ids.includes(d.id);
            return (
              <button key={d.id} type="button" aria-pressed={on}
                      onClick={() => {
                        const current = cfg.department_ids.length === 0 ? s.departments.map((x) => x.id) : cfg.department_ids;
                        const next = on ? current.filter((x) => x !== d.id) : [...current, d.id];
                        if (next.length === 0) return;
                        set("department_ids", next.length === s.departments.length ? [] : next);
                      }}
                      className={`flex flex-col rounded-lg border px-3 py-2 text-left transition ${on ? "border-brand-green/50 bg-soft-green" : "border-line text-muted"}`}>
                <span className="text-sm font-semibold">{d.code}</span>
                <span className="font-mono text-[0.7rem]">{d.courses} exams · {d.students} students</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex flex-col gap-2 md:col-span-2">
        <span className="text-sm font-semibold">Exam slots each day</span>
        <div className="flex flex-col gap-2">
          {cfg.slot_times.map((t, i) => (
            <div key={i} className="flex items-center gap-2">
              <span className="w-16 font-mono text-xs text-muted">Slot {i + 1}</span>
              <input aria-label={`Slot ${i + 1} start`} type="time" className={`${inputClass} w-32`} value={t.start} onChange={(e) => setSlot(i, "start", e.target.value)} />
              <span className="text-muted">–</span>
              <input aria-label={`Slot ${i + 1} end`} type="time" className={`${inputClass} w-32`} value={t.end} onChange={(e) => setSlot(i, "end", e.target.value)} />
              <button type="button" className="rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger disabled:opacity-30" disabled={cfg.slot_times.length === 1}
                      aria-label={`Remove slot ${i + 1}`} onClick={() => set("slot_times", cfg.slot_times.filter((_, j) => j !== i))}><Trash2 size={16} /></button>
            </div>
          ))}
          {cfg.slot_times.length < 4 && (
            <Button variant="secondary" size="sm" className="self-start" onClick={() => {
              const last = cfg.slot_times[cfg.slot_times.length - 1];
              const h = Math.min(20, Number((last?.end ?? "08:00").slice(0, 2)) + 1);
              set("slot_times", [...cfg.slot_times, { start: `${String(h).padStart(2, "0")}:00`, end: `${String(Math.min(23, h + 2)).padStart(2, "0")}:00` }]);
            }}><Plus size={15} /> Add slot</Button>
          )}
        </div>
      </div>

      <div className="flex flex-col gap-2 md:col-span-2">
        <span className="text-sm font-semibold">Weekly off-days</span>
        <div className="flex flex-wrap gap-2">
          {WEEK.map((d) => {
            const off = cfg.weekly_off_days.includes(d);
            return (
              <button key={d} type="button" aria-pressed={off}
                      onClick={() => set("weekly_off_days", off ? cfg.weekly_off_days.filter((x) => x !== d) : [...cfg.weekly_off_days, d])}
                      className={`rounded-full border px-3 py-1 text-sm transition ${off ? "border-line text-muted line-through decoration-muted/50" : "border-brand-green/50 bg-soft-green font-semibold"}`}>
                {DAY[d]}
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex flex-col gap-1.5">
        <span className="text-sm font-semibold">Free days between a student's exams</span>
        <Segmented label="Minimum gap" value={cfg.min_gap_days} options={[0, 1, 2, 3]} onChange={(v) => set("min_gap_days", v)} />
        <span className="text-xs text-muted">Off-days and holidays count as free days. Core courses get one extra when possible.</span>
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-sm font-semibold">Exams per student per day</span>
        <Segmented label="Exams per day" value={cfg.max_exams_per_day} options={[1, 2]} onChange={(v) => set("max_exams_per_day", v)} />
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-sm font-semibold">Seat order</span>
        <Segmented<"roll" | "random"> label="Seat order" value={cfg.seat_strategy} options={["roll", "random"]}
                                     render={(v) => (v === "roll" ? "By student ID" : "Shuffled")} onChange={(v) => set("seat_strategy", v)} />
      </div>
      <div className="flex flex-col gap-2 md:col-span-2 md:grid md:grid-cols-2">
        <Toggle checked={cfg.allow_shared_rooms} onChange={(v) => set("allow_shared_rooms", v)} title="Mix two courses in a room"
                hint="Alternate columns, so neighbours sit a different paper." />
        <Toggle checked={cfg.include_labs} onChange={(v) => set("include_labs", v)} title="Include lab courses"
                hint="Usually labs have practical exams in the lab instead." />
      </div>
    </div>
  );
}

function CheckSummary({ check, loading, error }: { check?: ExamCheck; loading: boolean; error: unknown }) {
  if (error) return <p className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">{errorMessage(error)}</p>;
  if (!check) return <Skeleton className="h-40" />;
  const errors = check.issues.filter((i) => i.severity === "error");
  const warnings = check.issues.filter((i) => i.severity === "warning");
  const retake = check.groups.filter((g) => g.label.includes("+"));
  return (
    <div className={`flex flex-col gap-4 transition-opacity ${loading ? "opacity-60" : ""}`}>
      <dl className="grid grid-cols-2 gap-2 text-center sm:grid-cols-4 xl:grid-cols-2">
        {[["Exams", check.courses], ["Students", check.students], ["Exam days", check.exam_days], ["Seats / slot", check.seats]].map(([k, v]) => (
          <div key={k} className="rounded-lg bg-sunken px-2 py-2">
            <dd className="font-display text-xl font-bold tabular-nums">{v}</dd>
            <dt className="text-[0.7rem] text-muted">{k}</dt>
          </div>
        ))}
      </dl>
      <div className="flex flex-col gap-1.5">
        <span className="flex items-center gap-1.5 text-sm font-semibold"><Users size={15} /> Student groups</span>
        <ul className="flex flex-col gap-1 text-sm">
          {check.groups.slice(0, 8).map((g) => (
            <li key={g.label} className="flex items-center justify-between gap-2">
              <span className={g.label.includes("+") ? "text-brand-sky" : ""}>{g.label}</span>
              <span className="font-mono text-xs text-muted">{g.size} · {g.course_ids.length} exams</span>
            </li>
          ))}
        </ul>
        {retake.length > 0 && <p className="text-xs text-muted">Groups with “+” are retake students: their extra exam never clashes with their own batch's exams.</p>}
      </div>
      {errors.length > 0 ? (
        <div className="flex flex-col gap-1.5 rounded-lg bg-danger/10 p-3 text-sm" role="alert">
          <span className="flex items-center gap-2 font-semibold text-danger"><AlertTriangle size={16} /> This can't be scheduled yet</span>
          {errors.slice(0, 4).map((i) => <span key={i.message}>{i.message}</span>)}
        </div>
      ) : (
        <p className="flex items-center gap-2 text-sm text-brand-green"><CheckCircle2 size={16} /> Looks schedulable.</p>
      )}
      {warnings.map((w) => <p key={w.message} className="text-xs text-muted">{w.message}</p>)}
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
    <div className="fixed inset-x-0 bottom-6 z-40 mx-auto flex w-[min(92vw,440px)] items-center gap-3 rounded-xl border border-line bg-surface px-4 py-3 shadow-window" role="status">
      <Cpu size={20} className="animate-pulse text-brand-sky" />
      <div className="flex-1">
        <div className="text-sm font-semibold">Scheduling exams, rooms, seats and invigilators…</div>
        <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-sunken">
          <div className="h-full rounded-full bg-brand-sky transition-all" style={{ width: `${Math.min(100, (elapsed / seconds) * 100)}%` }} />
        </div>
      </div>
      <span className="font-mono text-xs text-muted">{elapsed}s</span>
    </div>
  );
}

const pct = (v?: number | null) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`);

function CompareTable({ rows }: { rows: ExamSummary[] }) {
  const live = rows.filter((r) => r.status !== "archived");
  const best = useMemo(() => {
    const pick = (key: keyof ExamSummary["stats"], dir: "min" | "max") => {
      const vals = live.map((r) => r.stats[key]).filter((v): v is number => typeof v === "number");
      if (vals.length < 2) return undefined;
      return dir === "min" ? Math.min(...vals) : Math.max(...vals);
    };
    return { avg_gap_days: pick("avg_gap_days", "max"), exam_days: pick("exam_days", "min"), room_uses: pick("room_uses", "min"), seat_fill: pick("seat_fill", "max") };
  }, [live]);
  const mark = (r: ExamSummary, key: keyof typeof best) =>
    r.status !== "archived" && best[key] !== undefined && r.stats[key] === best[key] ? "font-semibold text-brand-green" : "";
  return (
    <div className="relative -mx-5 overflow-x-auto">
      <table className="w-full min-w-[980px] text-sm">
        <thead>
          <tr className="border-b border-line text-left">
            {["Schedule", "Status", "Clashes", "Exam days", "Avg. free days", "Core prep.", "Rooms used", "Seat fill", "Duties / teacher", ""].map((h) => (
              <th key={h} className="eyebrow whitespace-nowrap px-4 pb-2 font-semibold first:pl-5">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r) => (
            <tr key={r.id} className={r.status === "archived" ? "text-muted" : ""}>
              <td className="min-w-[16rem] px-4 py-3 pl-5">
                <Link to={`/admin/exam-routine/${r.id}`} className="font-semibold hover:text-brand-sky hover:underline">{r.title}</Link>
                <div className="text-xs text-muted">
                  {EXAM_TYPE_LABEL[r.exam_type]} · {shortDate(r.start_date)} – {shortDate(r.end_date)} · {r.departments.join(", ")}
                  {r.stats.edited && " · edited by hand"}{r.stats.repaired && ` · repaired (${r.stats.moved} moved)`}
                </div>
              </td>
              <td className="px-4 py-3"><Badge tone={STATUS_TONE[r.status]}>{r.status}</Badge></td>
              <td className="px-4 py-3">
                {r.errors > 0
                  ? <span className="inline-flex items-center gap-1 font-semibold text-danger"><AlertTriangle size={14} />{r.errors}</span>
                  : <span className="inline-flex items-center gap-1 text-brand-green"><CheckCircle2 size={14} />None</span>}
              </td>
              <td className={`px-4 py-3 font-mono tabular-nums ${mark(r, "exam_days")}`}>{r.stats.exam_days ?? "—"}</td>
              <td className={`px-4 py-3 font-mono tabular-nums ${mark(r, "avg_gap_days")}`}>{r.stats.avg_gap_days ?? "—"}</td>
              <td className="px-4 py-3 font-mono tabular-nums">{pct(r.stats.core_prep_rate)}</td>
              <td className={`px-4 py-3 font-mono tabular-nums ${mark(r, "room_uses")}`}>{r.stats.room_uses ?? "—"}</td>
              <td className={`px-4 py-3 font-mono tabular-nums ${mark(r, "seat_fill")}`}>{pct(r.stats.seat_fill)}</td>
              <td className="px-4 py-3 font-mono tabular-nums">
                {r.stats.duties_min ?? "—"}–{r.stats.duties_max ?? "—"}
                {(r.stats.invigilators_short ?? 0) > 0 && <span className="ml-1 text-danger">({r.stats.invigilators_short} short)</span>}
              </td>
              <td className="px-4 py-3 text-right">
                <Link to={`/admin/exam-routine/${r.id}`} className="whitespace-nowrap text-sm font-semibold text-brand-sky hover:underline">
                  {r.status === "draft" || r.status === "approved" ? "Review & edit" : "View"}
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="px-5 pt-3 text-xs text-muted">Best value in each column is green. More free days between exams and fuller rooms are better; fewer exam days and rooms are better.</p>
    </div>
  );
}
