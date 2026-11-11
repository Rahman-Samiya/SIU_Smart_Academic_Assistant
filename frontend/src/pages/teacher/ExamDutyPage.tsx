import { CalendarOff, ClipboardCheck, Clock, Download, MapPin, Trash2, Users } from "lucide-react";
import { useState } from "react";
import { errorMessage } from "@/api/client";
import { dayLabel, daysBetween, useMyDuties, type MyDuty, type Unavailable } from "@/api/exam";
import { downloadFile, hhmm, useRoutineAction } from "@/api/routine";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, inputClass } from "@/components/ui/form";
import { Button, toast } from "@/components/ui/overlay";

const LEAVE_TONE = { pending: "sun", approved: "green", rejected: "neutral" } as const;

export function whenText(days: number): string {
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days < 0) return "Done";
  return `In ${days} days`;
}

export default function ExamDutyPage() {
  const q = useMyDuties();
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const data = q.data;
  const upcoming = data?.duties.filter((d) => d.day >= data.today) ?? [];
  const past = data?.duties.filter((d) => d.day < data.today) ?? [];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Schedule"
        title="Exam duty"
        description="Your invigilation duties in the published exam routine. Ask for a day off before the exam and the office reassigns your duty."
        actions={data && data.duties.length > 0 && (
          <Button variant="secondary" onClick={() => downloadFile("/teacher/exam-duties.pdf", "duties.pdf").catch((e) => toast.error(errorMessage(e)))}>
            <Download size={16} /> Duty sheet PDF
          </Button>
        )}
      />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.5fr_1fr]">
        <Panel title="Upcoming duties" meta={data ? `${upcoming.length} upcoming` : undefined}>
          {!data ? <Skeleton className="h-60" /> : upcoming.length === 0 ? (
            <EmptyState icon={<ClipboardCheck size={28} />} title="No upcoming invigilation duty">
              When the academic office publishes an exam routine, your rooms and times show here.
            </EmptyState>
          ) : (
            <ol className="flex flex-col gap-3">
              {upcoming.map((d, i) => <DutyCard key={d.id} d={d} today={data.today} next={i === 0} />)}
            </ol>
          )}
          {past.length > 0 && (
            <details className="text-sm">
              <summary className="cursor-pointer text-muted">{past.length} past dut{past.length === 1 ? "y" : "ies"}</summary>
              <ol className="mt-3 flex flex-col gap-2 opacity-70">{past.map((d) => <DutyCard key={d.id} d={d} today={data!.today} />)}</ol>
            </details>
          )}
        </Panel>
        <Panel title="Days I can't invigilate">
          {!data ? <Skeleton className="h-40" /> : <Leave rows={data.unavailable} today={data.today} />}
        </Panel>
      </div>
    </div>
  );
}

function DutyCard({ d, today, next = false }: { d: MyDuty; today: string; next?: boolean }) {
  const days = daysBetween(today, d.day);
  return (
    <li className={`flex gap-4 rounded-xl border p-4 ${next ? "border-brand-sky/50 bg-soft-sky/50" : "border-line"}`}>
      <div className="flex w-16 shrink-0 flex-col items-center justify-center rounded-lg bg-surface py-2 shadow-sm ring-1 ring-line">
        <span className="font-mono text-[0.65rem] uppercase text-muted">{dayLabel(d.day, { month: "short" })}</span>
        <span className="font-display text-2xl font-extrabold leading-none">{dayLabel(d.day, { day: "numeric" })}</span>
        <span className="font-mono text-[0.65rem] uppercase text-muted">{dayLabel(d.day, { weekday: "short" })}</span>
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-display text-lg font-bold">Room {d.room_code}</span>
          {d.role === "chief" ? <Badge tone="sun">Chief invigilator</Badge> : <Badge>Assistant</Badge>}
          <span className="ml-auto font-mono text-xs font-semibold text-brand-sky">{whenText(days)}</span>
        </div>
        <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-sm text-muted">
          <span className="inline-flex items-center gap-1"><Clock size={13} /> {hhmm(d.start)}–{hhmm(d.end)}</span>
          <span className="inline-flex items-center gap-1"><MapPin size={13} /> {d.building} · floor {d.floor}</span>
          <span className="inline-flex items-center gap-1"><Users size={13} /> {d.students} students</span>
        </div>
        <div className="text-sm"><span className="font-mono">{d.courses.join(" · ")}</span></div>
        {d.co_invigilators.length > 0 && <div className="text-xs text-muted">With {d.co_invigilators.join(", ")}</div>}
        <div className="text-xs text-muted">{d.schedule_title}</div>
      </div>
    </li>
  );
}

function Leave({ rows, today }: { rows: Unavailable[]; today: string }) {
  const [day, setDay] = useState("");
  const [reason, setReason] = useState("");
  const add = useRoutineAction<void, Unavailable>("post", () => "/teacher/unavailable-dates", { body: () => ({ day, reason }) });
  const withdraw = useRoutineAction<number>("delete", (id) => `/teacher/unavailable-dates/${id}`);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      const r = await add.mutateAsync();
      toast.success(r.affected_duties ? `Sent. The office will reassign ${r.affected_duties} duty on that day once approved.` : "Sent to the academic office.");
      setDay(""); setReason("");
    } catch (err) { toast.error(errorMessage(err)); }
  }
  return (
    <div className="flex flex-col gap-5">
      <form onSubmit={submit} className="flex flex-col gap-3">
        <Field id="lv-day" label="Date" required>
          <input id="lv-day" type="date" min={today} required className={inputClass} value={day} onChange={(e) => setDay(e.target.value)} />
        </Field>
        <Field id="lv-reason" label="Reason" required>
          <input id="lv-reason" required minLength={3} maxLength={255} className={inputClass} placeholder="e.g. External exam board meeting"
                 value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
        <Button type="submit" className="self-start" disabled={add.isPending || !day || reason.trim().length < 3}>
          <CalendarOff size={16} /> {add.isPending ? "Sending…" : "Ask for the day off"}
        </Button>
      </form>
      {rows.length > 0 && (
        <ul className="flex flex-col divide-y divide-line">
          {rows.map((r) => (
            <li key={r.id} className="flex items-center justify-between gap-3 py-2.5">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="font-semibold">{dayLabel(r.day, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}</span>
                  <Badge tone={LEAVE_TONE[r.status]}>{r.status}</Badge>
                </div>
                <div className="truncate text-sm text-muted">{r.reason}</div>
              </div>
              {r.status === "pending" && (
                <button className="rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger" aria-label={`Withdraw request for ${r.day}`}
                        onClick={() => withdraw.mutate(r.id, { onSuccess: () => toast.success("Request withdrawn."), onError: (e) => toast.error(errorMessage(e)) })}>
                  <Trash2 size={16} />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
