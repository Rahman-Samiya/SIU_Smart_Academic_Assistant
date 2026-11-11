import {
  ArrowLeft, CalendarX2, Check, ChevronLeft, ChevronRight, Clock, Download, Expand, ListChecks, MapPin, Minimize2, Plus,
  QrCode, Search, Trash2, UserCheck, Users,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { errorMessage } from "@/api/client";
import {
  dayText, isoDay, pct, STATUS_LABEL, STATUS_TONE, useAction, useOfferingReport, useQr, useSession,
  useTeacherAttendanceCourses, useTeacherDay, type ClassMeeting, type Counts, type Mark, type QrState, type SessionDetail,
} from "@/api/engagement";
import { downloadFile, hhmm } from "@/api/routine";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, inputClass, Select } from "@/components/ui/form";
import { Button, ConfirmDialog, Modal, toast } from "@/components/ui/overlay";
import { DataTable, Tabs } from "@/components/ui/table";

export default function AttendancePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Class"
        title="Attendance"
        description="Take attendance from a checklist or let students check in with a QR code. Students below the minimum are told automatically."
      />
      <Tabs tabs={[{ key: "take", label: "Take attendance" }, { key: "reports", label: "Reports" }]}>
        {(tab) => (tab === "take" ? <TakeTab /> : <ReportsTab />)}
      </Tabs>
    </div>
  );
}

/* --------------------------------------------------------------- Take tab --- */

function shiftDay(iso: string, by: number) {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() + by);
  return isoDay(d);
}

function TakeTab() {
  const [params, setParams] = useSearchParams();
  const today = isoDay(new Date());
  const day = params.get("day") ?? today;
  const sessionId = params.get("session") ? Number(params.get("session")) : null;
  const q = useTeacherDay(day);
  const [extra, setExtra] = useState(false);
  const open = useAction<{ offering_id: number; class_date: string; time_slot_id: number }, SessionDetail>("post", () => "/teacher/attendance/sessions");

  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) (v === null ? next.delete(k) : next.set(k, v));
    setParams(next, { replace: false });
  };

  async function start(m: { offering_id: number; slot_id: number }, qr = false) {
    try {
      const s = await open.mutateAsync({ offering_id: m.offering_id, class_date: day, time_slot_id: m.slot_id });
      set({ session: String(s.id), mode: qr ? "qr" : null });
    } catch (e) { toast.error(errorMessage(e)); }
  }

  if (sessionId) return <SessionView id={sessionId} qrFirst={params.get("mode") === "qr"} onBack={() => set({ session: null, mode: null })} />;
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const data = q.data;
  const future = day > today;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex items-center rounded-lg border border-line bg-surface">
          <button className="rounded-l-lg p-2 text-muted hover:bg-sunken hover:text-ink" aria-label="Previous day" onClick={() => set({ day: shiftDay(day, -1) })}>
            <ChevronLeft size={18} />
          </button>
          <input type="date" aria-label="Class date" value={day} max={today} onChange={(e) => e.target.value && set({ day: e.target.value })}
                 className="h-9 border-x border-line bg-transparent px-2 font-mono text-sm outline-none" />
          <button className="rounded-r-lg p-2 text-muted hover:bg-sunken hover:text-ink disabled:opacity-40" aria-label="Next day"
                  disabled={day >= today} onClick={() => set({ day: shiftDay(day, 1) })}>
            <ChevronRight size={18} />
          </button>
        </div>
        {day !== today && <Button variant="ghost" size="sm" onClick={() => set({ day: null })}>Today</Button>}
        <span className="font-display text-lg font-bold">{dayText(day, { weekday: "long", day: "numeric", month: "long" })}</span>
        <Button variant="secondary" size="sm" className="ml-auto" onClick={() => setExtra(true)} disabled={!data || future}>
          <Plus size={15} /> Another class
        </Button>
      </div>

      {data?.closed && (
        <div className="flex items-center gap-3 rounded-xl border border-line bg-sunken/60 px-4 py-3 text-sm">
          <CalendarX2 size={18} className="text-muted" /> No classes: <strong>{data.closed}</strong>. Use “Another class” for a make-up class.
        </div>
      )}

      {!data ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2"><Skeleton className="h-40" /><Skeleton className="h-40" /></div>
      ) : data.meetings.length === 0 ? (
        !data.closed && (
          <EmptyState icon={<ListChecks size={28} />} title={data.semester ? "No classes on this day" : "No current semester"}>
            {data.semester ? "Your published routine has no classes on this day. Pick another day, or add an extra class." : "Ask the academic office to mark a semester as current."}
          </EmptyState>
        )
      ) : (
        <ul className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {data.meetings.map((m) => (
            <MeetingCard key={`${m.offering_id}-${m.slot_id}-${m.kind}`} m={m} isToday={day === data.today} busy={open.isPending}
                         onOpen={() => (m.session_id ? set({ session: String(m.session_id) }) : start(m))}
                         onQr={() => (m.session_id ? set({ session: String(m.session_id), mode: "qr" }) : start(m, true))} />
          ))}
        </ul>
      )}

      {data && (
        <ExtraClassDialog open={extra} onClose={() => setExtra(false)} day={day} data={data}
                          onPick={(offering_id, slot_id) => { setExtra(false); void start({ offering_id, slot_id }); }} />
      )}
    </div>
  );
}

function CountsBar({ c }: { c: Counts }) {
  const total = Math.max(1, c.total);
  const seg = (n: number, cls: string, label: string) =>
    n > 0 && <span className={`${cls} h-full`} style={{ width: `${(n / total) * 100}%` }} title={`${label}: ${n}`} />;
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex h-2 w-full gap-[2px] overflow-hidden rounded-full bg-sunken" aria-hidden>
        {seg(c.present, "bg-brand-green", "Present")}
        {seg(c.late, "bg-brand-sun", "Late")}
        {seg(c.absent, "bg-danger/80", "Absent")}
      </div>
      <div className="flex flex-wrap gap-x-3 font-mono text-xs text-muted">
        <span><b className="text-ink">{c.present}</b> present</span>
        {c.late > 0 && <span><b className="text-ink">{c.late}</b> late</span>}
        <span><b className="text-ink">{c.absent}</b> absent</span>
        {c.unmarked > 0 && <span>{c.unmarked} not marked</span>}
      </div>
    </div>
  );
}

function MeetingCard({ m, isToday, busy, onOpen, onQr }: { m: ClassMeeting; isToday: boolean; busy: boolean; onOpen: () => void; onQr: () => void }) {
  const cancelled = m.kind === "cancelled";
  return (
    <li className={`card relative flex flex-col gap-3 overflow-hidden p-5 ${cancelled ? "opacity-60" : ""}`}>
      <span className={`absolute inset-y-0 left-0 w-1.5 ${m.session_id ? "bg-brand-green" : cancelled ? "bg-line" : "bg-brand-sky"}`} />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-lg font-bold">{m.course_code}</span>
            <Badge>{m.section}</Badge>
            {m.course_type === "lab" && <Badge tone="green">Lab</Badge>}
            {m.kind === "makeup" && <Badge tone="sky">Make-up</Badge>}
            {m.kind === "extra" && <Badge tone="sky">Extra</Badge>}
            {cancelled && <Badge tone="danger">Cancelled</Badge>}
            {m.qr_open && <Badge tone="sun">QR open</Badge>}
          </div>
          <div className="truncate text-muted">{m.course_title}</div>
        </div>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
        <span className="inline-flex items-center gap-1"><Clock size={14} /> {hhmm(m.start)}–{hhmm(m.end)}</span>
        {m.room_code && <span className="inline-flex items-center gap-1"><MapPin size={14} /> Room {m.room_code}</span>}
        {m.note && <span>{m.note}</span>}
      </div>
      {m.counts ? <CountsBar c={m.counts} /> : !cancelled && <p className="text-sm text-muted">Not taken yet.</p>}
      {!cancelled && (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant={m.session_id ? "secondary" : "primary"} onClick={onOpen} disabled={busy}>
            <UserCheck size={15} /> {m.session_id ? "Open checklist" : "Take by checklist"}
          </Button>
          {isToday && (
            <Button size="sm" variant="secondary" onClick={onQr} disabled={busy}>
              <QrCode size={15} /> {m.qr_open ? "Show QR" : "QR check-in"}
            </Button>
          )}
        </div>
      )}
    </li>
  );
}

function ExtraClassDialog({ open, onClose, day, data, onPick }: {
  open: boolean; onClose: () => void; day: string; data: NonNullable<ReturnType<typeof useTeacherDay>["data"]>;
  onPick: (offering: number, slot: number) => void;
}) {
  const [off, setOff] = useState("");
  const [slot, setSlot] = useState("");
  return (
    <Modal open={open} onClose={onClose} title="Another class" description={`An extra or make-up class on ${dayText(day)} that isn't in the routine.`}
           footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
             <Button disabled={!off || !slot} onClick={() => onPick(Number(off), Number(slot))}>Open checklist</Button></>}>
      <div className="flex flex-col gap-4">
        <Field id="x-off" label="Course section" required>
          <Select id="x-off" value={off} onChange={setOff} placeholder="Choose…"
                  options={data.offerings.map((o) => ({ value: o.offering_id, label: `${o.course_code} · ${o.section} (${o.students} students)` }))} />
        </Field>
        <Field id="x-slot" label="Time slot" required>
          <Select id="x-slot" value={slot} onChange={setSlot} placeholder="Choose…"
                  options={data.slots.map((s) => ({ value: s.id, label: `${s.label} · ${hhmm(s.start)}–${hhmm(s.end)}` }))} />
        </Field>
      </div>
    </Modal>
  );
}

/* ----------------------------------------------------------- Session view --- */

const MARKS: { key: Mark; label: string; short: string; on: string }[] = [
  { key: "present", label: "Present", short: "P", on: "bg-brand-green text-white" },
  { key: "late", label: "Late", short: "L", on: "bg-brand-sun text-[#0E2341]" },
  { key: "absent", label: "Absent", short: "A", on: "bg-danger text-white" },
];

function SessionView({ id, qrFirst, onBack }: { id: number; qrFirst: boolean; onBack: () => void }) {
  const q = useSession(id);
  const s = q.data;
  const [draft, setDraft] = useState<Record<number, Mark>>({});
  const [filter, setFilter] = useState("");
  const [qrMode, setQrMode] = useState(qrFirst);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const save = useAction<{ marks: { student_id: number; status: Mark }[]; rest?: Mark }, SessionDetail>("put", () => `/teacher/attendance/sessions/${id}/marks`);
  const remove = useAction<void>("delete", () => `/teacher/attendance/sessions/${id}`);

  useEffect(() => { setDraft({}); }, [id]);
  useEffect(() => { if (s?.qr_open) setQrMode(true); }, [s?.qr_open]);

  const changed = useMemo(() => (s ? s.students.filter((r) => draft[r.student_id] && draft[r.student_id] !== r.status) : []), [s, draft]);
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!s) return <Skeleton className="h-96" />;

  const status = (sid: number, saved: Mark | null) => draft[sid] ?? saved;
  const unmarked = s.students.filter((r) => !status(r.student_id, r.status));
  const shown = s.students.filter((r) => !filter || `${r.name} ${r.student_no} ${r.roll_no}`.toLowerCase().includes(filter.toLowerCase()));

  async function submit(rest?: Mark) {
    try {
      await save.mutateAsync({ marks: changed.map((r) => ({ student_id: r.student_id, status: draft[r.student_id] })), rest });
      setDraft({});
      toast.success("Attendance saved.");
    } catch (e) { toast.error(errorMessage(e)); }
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="ghost" size="sm" onClick={onBack}><ArrowLeft size={16} /> All classes</Button>
        <div className="min-w-0">
          <div className="font-display text-xl font-bold">{s.course_code} · {s.section}</div>
          <div className="text-sm text-muted">{s.course_title} · {dayText(s.class_date, { weekday: "long", day: "numeric", month: "short" })} · {s.slot_text}</div>
        </div>
        <div className="ml-auto flex flex-wrap gap-2">
          {!qrMode && s.editable && s.class_date === isoDay(new Date()) && (
            <Button variant="secondary" onClick={() => setQrMode(true)}><QrCode size={16} /> QR check-in</Button>
          )}
          {s.editable && (
            <Button variant="ghost" aria-label="Delete this attendance" onClick={() => setConfirmDelete(true)}><Trash2 size={16} /></Button>
          )}
        </div>
      </div>

      {qrMode && <QrPanel session={s} onTick={() => void q.refetch()} onClosed={() => { setQrMode(false); void q.refetch(); }} />}

      <Panel title="Checklist" meta={`${s.counts.total} students · minimum ${s.threshold}%`}>
        <CountsBar c={{ ...s.counts }} />
        {!s.editable && <p className="text-sm text-muted">This class is more than two weeks old, so its attendance can't be changed.</p>}
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-full sm:w-64">
            <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
            <input type="search" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Find a student"
                   aria-label="Find a student" className={`${inputClass} h-9 pl-9`} />
          </div>
          {s.editable && unmarked.length > 0 && (
            <Button size="sm" variant="secondary" onClick={() => setDraft((d) => ({ ...d, ...Object.fromEntries(unmarked.map((r) => [r.student_id, "present"])) }))}>
              <Check size={15} /> Mark {unmarked.length} not marked present
            </Button>
          )}
        </div>
        <ul className="-mx-5 divide-y divide-line">
          {shown.map((r) => {
            const st = status(r.student_id, r.status);
            const dirty = draft[r.student_id] && draft[r.student_id] !== r.status;
            return (
              <li key={r.student_id} className={`flex flex-wrap items-center gap-3 px-5 py-2.5 ${dirty ? "bg-soft-sky/40" : ""}`}>
                <span className="w-8 shrink-0 text-right font-mono text-sm text-muted">{r.roll_no}</span>
                <div className="min-w-0 flex-1">
                  <div className="truncate font-semibold">{r.name}</div>
                  <div className="flex flex-wrap gap-x-2 font-mono text-xs text-muted">
                    <span>{r.student_no}</span>
                    {r.enroll_type !== "regular" && <span>{r.enroll_type} · {r.section}</span>}
                    {r.source === "qr" && <span className="text-brand-sky">checked in by QR</span>}
                    {r.percent !== null && (
                      <span className={r.percent < s.threshold ? "font-semibold text-danger" : ""}>{pct(r.percent)} overall</span>
                    )}
                  </div>
                </div>
                <div role="radiogroup" aria-label={`Attendance for ${r.name}`} className="flex overflow-hidden rounded-lg border border-line">
                  {MARKS.map((m) => (
                    <button key={m.key} role="radio" aria-checked={st === m.key} aria-label={m.label} title={m.label}
                            disabled={!s.editable}
                            onClick={() => setDraft((d) => ({ ...d, [r.student_id]: m.key }))}
                            className={`h-9 w-10 font-mono text-sm font-bold transition-colors disabled:cursor-not-allowed ${
                              st === m.key ? m.on : "bg-surface text-muted hover:bg-sunken"}`}>
                      {m.short}
                    </button>
                  ))}
                </div>
              </li>
            );
          })}
        </ul>
        {s.editable && (
          <div className="sticky bottom-3 z-10 -mx-2 flex flex-wrap items-center justify-end gap-2 rounded-xl border border-line bg-surface/95 p-2 shadow-window backdrop-blur">
            <span className="mr-auto px-2 text-sm text-muted">
              {changed.length ? `${changed.length} change${changed.length > 1 ? "s" : ""} not saved` : unmarked.length ? `${unmarked.length} not marked` : "All marked"}
            </span>
            {unmarked.length > 0 && (
              <Button variant="secondary" disabled={save.isPending} onClick={() => submit("absent")}>Save, rest absent</Button>
            )}
            <Button disabled={save.isPending || changed.length === 0} onClick={() => submit()}>{save.isPending ? "Saving…" : "Save"}</Button>
          </div>
        )}
      </Panel>

      <ConfirmDialog open={confirmDelete} title="Delete this attendance?" tone="danger" confirmLabel="Delete" busy={remove.isPending}
                     message="Every mark for this class is removed and the students' percentages change."
                     onCancel={() => setConfirmDelete(false)}
                     onConfirm={() => remove.mutate(undefined, { onSuccess: () => { toast.success("Deleted."); onBack(); }, onError: (e) => toast.error(errorMessage(e)) })} />
    </div>
  );
}

function QrPanel({ session, onClosed, onTick }: { session: SessionDetail; onClosed: () => void; onTick: () => void }) {
  const [minutes, setMinutes] = useState("10");
  const [big, setBig] = useState(false);
  const q = useQr(session.id, true);
  const start = useAction<{ minutes: number }, QrState>("post", () => `/teacher/attendance/sessions/${session.id}/qr`);
  const stop = useAction<void, SessionDetail>("delete", () => `/teacher/attendance/sessions/${session.id}/qr`);
  const st = q.data;
  const checkedIn = st ? st.counts.present + st.counts.late : 0;
  useEffect(() => { if (checkedIn) onTick(); }, [checkedIn]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!big) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setBig(false);
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [big]);

  if (!st?.open) {
    return (
      <Panel title="QR check-in">
        <p className="max-w-[60ch] text-sm text-muted">
          Show a QR code on the projector. Students scan it with their phone camera while signed in, or type the six-digit code
          on their Attendance page. The code changes every few seconds, so a photo sent to a friend stops working.
          When you close the check-in, everyone who didn't check in is marked absent.
        </p>
        <div className="flex flex-wrap items-end gap-3">
          <Field id="qr-min" label="Open for">
            <Select id="qr-min" value={minutes} onChange={setMinutes}
                    options={[3, 5, 10, 15, 20, 30].map((m) => ({ value: m, label: `${m} minutes` }))} />
          </Field>
          <Button disabled={start.isPending} onClick={() => start.mutate({ minutes: Number(minutes) }, { onSuccess: () => void q.refetch(), onError: (e) => toast.error(errorMessage(e)) })}>
            <QrCode size={16} /> {start.isPending ? "Starting…" : "Start check-in"}
          </Button>
          <Button variant="ghost" onClick={onClosed}>Use the checklist only</Button>
        </div>
      </Panel>
    );
  }

  const checked = checkedIn;
  const body = (
    <div className={`flex flex-col items-center gap-5 md:flex-row md:items-stretch ${big ? "h-full justify-center" : ""}`}>
      <div className={`aspect-square shrink-0 rounded-2xl bg-white p-3 shadow-sm ring-1 ring-line ${big ? "w-[min(70vh,90vw)]" : "w-full max-w-[300px]"}`}
           aria-label="QR code for attendance check-in" role="img"
           dangerouslySetInnerHTML={{ __html: st.svg!.replace("<svg", '<svg width="100%" height="100%"') }} />
      <div className="flex min-w-0 flex-1 flex-col justify-center gap-4 text-center md:text-left">
        <div>
          <div className="eyebrow">Or type this code</div>
          <div className={`font-mono font-extrabold tracking-[0.2em] ${big ? "text-7xl" : "text-5xl"}`} aria-live="polite">
            {st.code!.slice(0, 3)} {st.code!.slice(3)}
          </div>
          <RefreshBar key={st.code} seconds={st.refresh_in} total={st.step_seconds} />
        </div>
        <div className="flex items-baseline justify-center gap-2 md:justify-start">
          <span className="font-display text-4xl font-extrabold tabular-nums">{checked}</span>
          <span className="text-muted">of {st.counts.total} checked in</span>
        </div>
        {st.recent.length > 0 && (
          <div className="flex flex-wrap justify-center gap-1.5 md:justify-start">
            {st.recent.map((n) => <span key={n} className="rounded-full bg-soft-green px-2.5 py-0.5 text-xs font-semibold">{n}</span>)}
          </div>
        )}
        <div className="text-sm text-muted">{session.course_code} · {session.section} · closes at {st.ends_at ? new Date(`${st.ends_at}Z`).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : ""}</div>
        <div className="flex flex-wrap justify-center gap-2 md:justify-start">
          <Button variant="secondary" onClick={() => setBig((b) => !b)}>{big ? <><Minimize2 size={16} /> Smaller</> : <><Expand size={16} /> Full screen</>}</Button>
          <Button variant="danger" disabled={stop.isPending}
                  onClick={() => stop.mutate(undefined, { onSuccess: () => { toast.success("Check-in closed. Everyone else is marked absent."); onClosed(); }, onError: (e) => toast.error(errorMessage(e)) })}>
            Close check-in
          </Button>
        </div>
      </div>
    </div>
  );
  return big ? <div className="fixed inset-0 z-50 overflow-auto bg-bg p-6 sm:p-10">{body}</div> : <Panel title="QR check-in" meta="open">{body}</Panel>;
}

function RefreshBar({ seconds, total }: { seconds: number; total: number }) {
  const [left, setLeft] = useState(seconds);
  useEffect(() => {
    const t = setInterval(() => setLeft((l) => Math.max(0, l - 0.25)), 250);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="mt-2 h-1 w-full max-w-[260px] overflow-hidden rounded-full bg-sunken md:mx-0 mx-auto" aria-hidden>
      <div className="h-full bg-brand-sky transition-[width] duration-200" style={{ width: `${(left / total) * 100}%` }} />
    </div>
  );
}

/* ------------------------------------------------------------ Reports tab --- */

function ReportsTab() {
  const courses = useTeacherAttendanceCourses();
  const [params, setParams] = useSearchParams();
  const selected = params.get("offering") ? Number(params.get("offering")) : courses.data?.[0]?.offering_id ?? null;
  const report = useOfferingReport(selected);
  if (courses.error) return <ErrorState error={courses.error} onRetry={() => courses.refetch()} />;
  if (!courses.data) return <Skeleton className="h-60" />;
  if (courses.data.length === 0) {
    return <EmptyState icon={<Users size={28} />} title="No course sections this semester" />;
  }
  const r = report.data;
  return (
    <div className="flex flex-col gap-5">
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {courses.data.map((c) => (
          <li key={c.offering_id}>
            <button onClick={() => { const n = new URLSearchParams(params); n.set("offering", String(c.offering_id)); setParams(n, { replace: true }); }}
                    className={`card flex w-full flex-col gap-1 p-4 text-left transition hover:border-brand-sky/60 ${selected === c.offering_id ? "border-brand-sky ring-2 ring-brand-sky/20" : ""}`}>
              <span className="font-mono font-bold">{c.course_code} · {c.section}</span>
              <span className="font-display text-2xl font-extrabold tabular-nums">{pct(c.average)}</span>
              <span className="text-xs text-muted">{c.sessions} classes · {c.students} students
                {c.at_risk > 0 && <span className="font-semibold text-danger"> · {c.at_risk} below minimum</span>}</span>
            </button>
          </li>
        ))}
      </ul>
      <Panel title={r ? `${r.course_code} ${r.course_title} · ${r.section}` : "Report"} meta={r ? `minimum ${r.threshold}%` : undefined}>
        {!r ? <Skeleton className="h-60" /> : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" size="sm"
                      onClick={() => downloadFile(`/teacher/attendance/report.csv?offering_id=${r.offering_id}`, "attendance.csv").catch((e) => toast.error(errorMessage(e)))}>
                <Download size={15} /> Download CSV
              </Button>
              <span className="text-sm text-muted">{r.sessions.length} classes taken · average {pct(r.average)}</span>
            </div>
            <DataTable
              rows={r.students} rowKey={(x) => x.student_id} minWidth={620}
              empty={<p className="text-sm text-muted">No students enrolled.</p>}
              rowClassName={(x) => (x.status === "low" ? "bg-danger/5" : "")}
              columns={[
                { key: "roll", header: "Roll", render: (x) => <span className="font-mono">{x.roll_no}</span> },
                { key: "name", header: "Student", render: (x) => <div><div className="font-semibold">{x.name}</div><div className="font-mono text-xs text-muted">{x.student_no}</div></div> },
                { key: "p", header: "Present", render: (x) => <span className="font-mono">{x.present}</span>, className: "text-right", headerClassName: "text-right" },
                { key: "l", header: "Late", render: (x) => <span className="font-mono">{x.late}</span>, className: "text-right", headerClassName: "text-right" },
                { key: "a", header: "Absent", render: (x) => <span className="font-mono">{x.absent}</span>, className: "text-right", headerClassName: "text-right" },
                { key: "pct", header: "Attendance", render: (x) => <PercentBar value={x.percent} threshold={r.threshold} /> },
                { key: "st", header: "Status", render: (x) => <Badge tone={STATUS_TONE[x.status]}>{STATUS_LABEL[x.status]}</Badge> },
              ]}
            />
            {r.sessions.length > 0 && (
              <details className="text-sm">
                <summary className="cursor-pointer font-semibold">Classes taken ({r.sessions.length})</summary>
                <ul className="mt-3 flex flex-col divide-y divide-line">
                  {r.sessions.map((s) => (
                    <li key={s.id} className="flex flex-wrap items-center gap-3 py-2">
                      <span className="w-36 font-mono text-xs">{dayText(s.class_date)} · {s.slot_text}</span>
                      {s.method === "qr" && <Badge tone="sky">QR</Badge>}
                      <span className="text-muted">{s.counts.present + s.counts.late} of {s.counts.total} attended</span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </>
        )}
      </Panel>
    </div>
  );
}

export function PercentBar({ value, threshold }: { value: number | null; threshold: number }) {
  if (value === null) return <span className="text-sm text-muted">—</span>;
  const tone = value < threshold ? "bg-danger" : value < threshold + 5 ? "bg-brand-sun" : "bg-brand-green";
  return (
    <div className="flex items-center gap-2">
      <div className="relative h-1.5 w-24 rounded-full bg-sunken" aria-hidden>
        <div className={`h-full rounded-full ${tone}`} style={{ width: `${Math.min(100, value)}%` }} />
        <div className="absolute -top-1 h-3.5 w-0.5 bg-ink/50" style={{ left: `${threshold}%` }} title={`Minimum ${threshold}%`} />
      </div>
      <span className="w-10 text-right font-mono text-sm font-semibold tabular-nums">{Math.round(value)}%</span>
    </div>
  );
}
