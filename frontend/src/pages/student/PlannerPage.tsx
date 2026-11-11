import {
  AlertTriangle, BookOpen, CalendarCheck, CheckCircle2, Coffee, ExternalLink, FileText, GraduationCap, ListChecks,
  NotebookPen, RefreshCw, Target, Trash2,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { errorMessage } from "@/api/client";
import {
  dayText, minutesText, useAction, usePlanner, type PlanDay, type PlannerOverview, type PlanTask, type StudyPlan, type TaskKind,
} from "@/api/engagement";
import { hhmm } from "@/api/routine";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, inputClass } from "@/components/ui/form";
import { Button, ConfirmDialog, Modal, toast } from "@/components/ui/overlay";

// Bangladesh week order, Saturday first. Values are Python weekday numbers (0 = Monday).
const WEEK = [[5, "Sat"], [6, "Sun"], [0, "Mon"], [1, "Tue"], [2, "Wed"], [3, "Thu"], [4, "Fri"]] as const;
const KIND_ICON: Record<TaskKind, typeof BookOpen> = {
  study: BookOpen, practice: Target, revise: RefreshCw, paper: FileText, exam: GraduationCap, check: ListChecks,
};

export default function PlannerPage() {
  const q = usePlanner();
  const [setup, setSetup] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const remove = useAction<void>("delete", () => "/student/planner");
  const data = q.data;
  const plan = data?.plan;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Study"
        title="Study planner"
        description="A day-by-day plan to your last exam. Weak topics from your quizzes come first, and the day before each exam is for revision."
        actions={plan && (
          <>
            <Button variant="secondary" onClick={() => setSetup(true)}><RefreshCw size={16} /> Rebuild</Button>
            <Button variant="ghost" aria-label="Delete plan" onClick={() => setConfirmDelete(true)}><Trash2 size={16} /></Button>
          </>
        )}
      />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !data ? <Skeleton className="h-80" /> : plan ? (
        <PlanView plan={plan} today={data.today} onRebuild={() => setSetup(true)} />
      ) : (
        <Panel title="Make your plan">
          <SetupForm data={data} onDone={() => undefined} />
        </Panel>
      )}
      {data && (
        <Modal open={setup} onClose={() => setSetup(false)} title="Rebuild your plan" size="lg"
               description="Your ticked tasks start over in the new plan.">
          <SetupForm data={data} onDone={() => setSetup(false)} />
        </Modal>
      )}
      <ConfirmDialog open={confirmDelete} title="Delete your study plan?" confirmLabel="Delete" tone="danger" busy={remove.isPending}
                     message="You can make a new one at any time." onCancel={() => setConfirmDelete(false)}
                     onConfirm={() => remove.mutate(undefined, { onSuccess: () => { setConfirmDelete(false); toast.success("Plan deleted."); }, onError: (e) => toast.error(errorMessage(e)) })} />
    </div>
  );
}

/* ------------------------------------------------------------------ Setup --- */

function SetupForm({ data, onDone }: { data: PlannerOverview; onDone: () => void }) {
  const fromRoutine = data.schedule_id !== null;
  const [useRoutine, setUseRoutine] = useState(fromRoutine);
  const [hours, setHours] = useState(data.plan?.hours_per_day ?? 3);
  const [rest, setRest] = useState<number[]>(data.plan?.rest_days ?? [4]);
  const [dates, setDates] = useState<Record<number, string>>({});
  const make = useAction<object, StudyPlan>("post", () => "/student/planner");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const exams = Object.entries(dates).filter(([, d]) => d).map(([id, d]) => ({ course_id: Number(id), day: d }));
    try {
      await make.mutateAsync({ hours_per_day: hours, rest_days: rest, exams: useRoutine ? null : exams });
      toast.success("Your study plan is ready.");
      onDone();
    } catch (err) { toast.error(errorMessage(err)); }
  }

  const ownCount = Object.values(dates).filter(Boolean).length;
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-semibold">Exam dates</legend>
        {fromRoutine && (
          <label className={`flex cursor-pointer gap-3 rounded-lg border p-3 ${useRoutine ? "border-brand-sky bg-soft-sky/40" : "border-line"}`}>
            <input type="radio" name="src" checked={useRoutine} onChange={() => setUseRoutine(true)} className="mt-1" />
            <span className="flex flex-col gap-1">
              <span className="font-semibold">{data.schedule_title} (published)</span>
              <span className="flex flex-wrap gap-1.5">
                {data.upcoming.map((x) => <Badge key={x.course_id} tone="sky">{x.course_code} · {dayText(x.day, { day: "numeric", month: "short" })}</Badge>)}
              </span>
            </span>
          </label>
        )}
        <label className={`flex cursor-pointer gap-3 rounded-lg border p-3 ${!useRoutine ? "border-brand-sky bg-soft-sky/40" : "border-line"}`}>
          <input type="radio" name="src" checked={!useRoutine} onChange={() => setUseRoutine(false)} className="mt-1" />
          <span className="flex min-w-0 flex-1 flex-col gap-2">
            <span className="font-semibold">My own exam dates{!fromRoutine && " (no exam routine is published yet)"}</span>
            {!useRoutine && (
              <ul className="flex flex-col gap-2">
                {data.courses.map((c) => (
                  <li key={c.course_id} className="flex flex-wrap items-center gap-2">
                    <span className="w-24 font-mono text-sm font-semibold">{c.course_code}</span>
                    <input type="date" min={data.today} aria-label={`${c.course_code} exam date`} className={`${inputClass} h-9 w-44`}
                           value={dates[c.course_id] ?? ""} onChange={(e) => setDates((d) => ({ ...d, [c.course_id]: e.target.value }))} />
                    <span className="min-w-0 flex-1 truncate text-sm text-muted">{c.course_title}</span>
                  </li>
                ))}
              </ul>
            )}
          </span>
        </label>
      </fieldset>

      <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
        <Field id="pl-hours" label={`Study time a day: ${minutesText(Math.round(hours * 60))}`}>
          <input id="pl-hours" type="range" min={0.5} max={10} step={0.5} value={hours} onChange={(e) => setHours(Number(e.target.value))}
                 className="accent-[rgb(var(--sky))]" />
        </Field>
        <fieldset>
          <legend className="mb-1.5 text-sm font-semibold">Rest days</legend>
          <div className="flex flex-wrap gap-1.5">
            {WEEK.map(([d, label]) => {
              const on = rest.includes(d);
              return (
                <button type="button" key={d} aria-pressed={on} onClick={() => setRest((r) => (on ? r.filter((x) => x !== d) : [...r, d]))}
                        className={`h-9 w-12 rounded-lg border text-sm font-semibold ${on ? "border-brand-sun bg-soft-sun" : "border-line text-muted hover:bg-sunken"}`}>
                  {label}
                </button>
              );
            })}
          </div>
        </fieldset>
      </div>
      <Button type="submit" className="self-start" disabled={make.isPending || (!useRoutine && ownCount === 0)}>
        <NotebookPen size={16} /> {make.isPending ? "Planning…" : "Make my plan"}
      </Button>
    </form>
  );
}

/* ------------------------------------------------------------------- Plan --- */

function PlanView({ plan, today, onRebuild }: { plan: StudyPlan; today: string; onRebuild: () => void }) {
  const tick = useAction<{ id: string; done: boolean }, StudyPlan>("patch", (b) => `/student/planner/tasks/${b.id}`,
    { body: (b) => ({ done: b.done }), refresh: [["student", "planner"], ["dashboard"]] });
  const [showPast, setShowPast] = useState(false);
  const upcoming = useMemo(() => plan.days.filter((d) => d.date >= today), [plan, today]);
  const past = plan.days.filter((d) => d.date < today);
  const progress = plan.total_tasks ? Math.round((plan.done_tasks / plan.total_tasks) * 100) : 0;
  const nextExams = plan.exams.filter((e) => e.day >= today);

  return (
    <div className="flex flex-col gap-5">
      {plan.stale && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-brand-sun/60 bg-soft-sun/50 px-4 py-3 text-sm">
          <AlertTriangle size={18} /> The exam routine changed after this plan was made.
          <Button size="sm" variant="secondary" className="ml-auto" onClick={onRebuild}>Rebuild the plan</Button>
        </div>
      )}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_1.4fr]">
        <div className="card flex flex-col gap-3 p-5">
          <span className="eyebrow">{plan.title}</span>
          <div className="flex items-baseline gap-2">
            <span className="font-display text-4xl font-extrabold tabular-nums">{progress}%</span>
            <span className="text-muted">{plan.done_tasks} of {plan.total_tasks} tasks done</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-sunken"><div className="h-full rounded-full bg-brand-green" style={{ width: `${progress}%` }} /></div>
          <span className="text-sm text-muted">{minutesText(Math.round(plan.hours_per_day * 60))} a day
            {plan.rest_days.length > 0 && ` · rest on ${WEEK.filter(([d]) => plan.rest_days.includes(d)).map(([, l]) => l).join(", ")}`}</span>
        </div>
        <div className="card flex flex-col gap-2 p-5">
          <span className="eyebrow">Exams</span>
          {nextExams.length === 0 ? <p className="text-sm text-muted">All the exams in this plan are over. Well done!</p> : (
            <ul className="flex flex-wrap gap-2">
              {nextExams.map((e) => {
                const days = Math.round((new Date(`${e.day}T00:00:00`).getTime() - new Date(`${today}T00:00:00`).getTime()) / 86400000);
                return (
                  <li key={e.course_id} className="flex flex-col rounded-lg border border-line px-3 py-2">
                    <span className="font-mono text-sm font-bold">{e.course_code}</span>
                    <span className="text-xs text-muted">{dayText(e.day)}{e.start ? ` · ${hhmm(e.start)}` : ""}</span>
                    <span className="text-xs font-semibold text-brand-sky">{days === 0 ? "Today" : days === 1 ? "Tomorrow" : `In ${days} days`}</span>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
      {plan.warnings.length > 0 && (
        <ul className="flex flex-col gap-1.5">
          {plan.warnings.map((w) => <li key={w} className="flex gap-2 text-sm text-muted"><AlertTriangle size={15} className="mt-0.5 shrink-0 text-brand-sun" /> {w}</li>)}
        </ul>
      )}

      {upcoming.length === 0 && <EmptyState icon={<CalendarCheck size={28} />} title="This plan is finished">Rebuild it for your next exams.</EmptyState>}
      <ol className="flex flex-col gap-3">
        {upcoming.map((d) => <DayCard key={d.date} d={d} today={today} busy={tick.isPending}
                                       onTick={(t) => tick.mutate({ id: t.id, done: !t.done }, { onError: (e) => toast.error(errorMessage(e)) })} />)}
      </ol>
      {past.length > 0 && (
        <div>
          <Button variant="ghost" size="sm" onClick={() => setShowPast((s) => !s)}>{showPast ? "Hide" : "Show"} {past.length} past day{past.length > 1 ? "s" : ""}</Button>
          {showPast && <ol className="mt-3 flex flex-col gap-3 opacity-75">{past.map((d) => <DayCard key={d.date} d={d} today={today} busy={tick.isPending}
            onTick={(t) => tick.mutate({ id: t.id, done: !t.done })} />)}</ol>}
        </div>
      )}
    </div>
  );
}

function DayCard({ d, today, busy, onTick }: { d: PlanDay; today: string; busy: boolean; onTick: (t: PlanTask) => void }) {
  const isToday = d.date === today;
  const work = d.tasks.filter((t) => t.kind !== "exam");
  const minutes = work.reduce((n, t) => n + t.minutes, 0);
  const done = work.filter((t) => t.done).length;
  return (
    <li className={`card flex flex-col gap-3 p-4 sm:flex-row sm:gap-5 ${isToday ? "border-brand-sky ring-2 ring-brand-sky/20" : ""}`}>
      <div className="flex shrink-0 items-center gap-3 sm:w-36 sm:flex-col sm:items-start sm:gap-1">
        <span className="font-display text-lg font-bold">{dayText(d.date, { weekday: "short", day: "numeric", month: "short" })}</span>
        <div className="flex flex-wrap gap-1">
          {isToday && <Badge tone="sky">Today</Badge>}
          {d.exams.length > 0 && <Badge tone="sun">Exam</Badge>}
        </div>
        {work.length > 0 && <span className="font-mono text-xs text-muted">{done}/{work.length} · {minutesText(minutes)}</span>}
      </div>
      {d.rest ? (
        <p className="flex items-center gap-2 text-muted"><Coffee size={16} /> Rest day. Recharge.</p>
      ) : (
        <ul className="flex min-w-0 flex-1 flex-col gap-2">
          {d.tasks.map((t) => {
            const Icon = KIND_ICON[t.kind];
            if (t.kind === "exam") {
              return (
                <li key={t.id} className="flex items-start gap-3 rounded-lg bg-soft-sun/60 px-3 py-2">
                  <GraduationCap size={18} className="mt-0.5 shrink-0" />
                  <div><div className="font-semibold">{t.title}</div>{t.detail && <div className="text-sm text-muted">{t.detail}</div>}</div>
                </li>
              );
            }
            return (
              <li key={t.id} className="flex items-start gap-3">
                <button role="checkbox" aria-checked={t.done} aria-label={`Done: ${t.title}`} disabled={busy} onClick={() => onTick(t)}
                        className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-md border transition ${t.done ? "border-brand-green bg-brand-green text-white" : "border-line hover:border-brand-sky"}`}>
                  {t.done && <CheckCircle2 size={14} />}
                </button>
                <div className={`min-w-0 flex-1 ${t.done ? "text-muted line-through decoration-1" : ""}`}>
                  <div className="flex flex-wrap items-center gap-x-2">
                    <Icon size={14} className="shrink-0 text-muted" />
                    <span className="font-semibold">{t.title}</span>
                    <span className="font-mono text-xs text-muted">{minutesText(t.minutes)}</span>
                  </div>
                  {t.detail && <div className="text-sm text-muted">{t.detail}</div>}
                </div>
                {t.link && !t.done && (
                  <Link to={t.link} className="shrink-0 rounded-lg p-1.5 text-muted hover:bg-sunken hover:text-ink" aria-label={`Open for: ${t.title}`}>
                    <ExternalLink size={15} />
                  </Link>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </li>
  );
}
