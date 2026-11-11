import { CalendarDays, CalendarPlus, CalendarX2, Download, MoveRight } from "lucide-react";
import { useMemo, useState } from "react";
import { errorMessage } from "@/api/client";
import {
  downloadFile, slotText, useMyRoutine, useRoutineAction, type ClassException, type Entry, type MyRoutine, type RescheduleOption,
} from "@/api/routine";
import { api } from "@/api/client";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, inputClass, Select } from "@/components/ui/form";
import { Button, Modal, toast } from "@/components/ui/overlay";
import { TimetableGrid } from "./TimetableGrid";

const fmtDate = (iso: string) => new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" }).format(new Date(`${iso}T06:00:00Z`));

/** The signed-in teacher's or student's weekly routine with downloads and upcoming changes. */
export function PersonalRoutine({ role }: { role: "teacher" | "student" }) {
  const q = useMyRoutine(role);
  const [acting, setActing] = useState<Entry | null>(null);
  const r = q.data;
  const todayDay = r ? (new Date(`${r.today}T06:00:00Z`).getUTCDay() + 6) % 7 : undefined; // JS Sunday=0 -> Python Monday=0

  const cancelledThisWeek = useMemo(() => {
    const m = new Map<number, string>();
    if (!r) return m;
    const today = new Date(`${r.today}T06:00:00Z`).getTime();
    for (const x of r.exceptions) {
      const t = new Date(`${x.class_date}T06:00:00Z`).getTime();
      if (t >= today - 86400000 && t < today + 7 * 86400000) m.set(x.entry_id, `${x.kind === "cancel" ? "Cancelled" : "Moved"} ${fmtDate(x.class_date)}`);
    }
    return m;
  }, [r]);

  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!r) return <Skeleton className="h-[60vh]" />;

  const todays = r.entries.filter((e) => e.day === todayDay).sort((a, b) => a.start_index - b.start_index);
  const download = (ext: "pdf" | "ics") =>
    downloadFile(`/${role}/routine.${ext}`, `routine.${ext}`).catch((e) => toast.error(errorMessage(e)));

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={r.semester ?? "Schedule"}
        title={role === "teacher" ? "My routine" : "Class routine"}
        description={r.routine_id
          ? role === "teacher" ? "Your weekly classes. Click a class to cancel or reschedule one date; students are notified." : "Your weekly classes, including any retake courses."
          : undefined}
        actions={r.routine_id ? (
          <>
            <Button variant="secondary" onClick={() => download("pdf")}><Download size={16} /> PDF</Button>
            <Button variant="secondary" onClick={() => download("ics")} title="Import into Google Calendar, Outlook or your phone">
              <CalendarPlus size={16} /> Add to calendar
            </Button>
          </>
        ) : undefined}
      />

      {!r.routine_id ? (
        <div className="card p-6">
          <EmptyState icon={<CalendarDays size={28} />} title="The class routine isn't published yet">
            You'll get a notification as soon as the academic office publishes it.
          </EmptyState>
        </div>
      ) : (
        <>
          <div className="hidden sm:block">
            <TimetableGrid days={r.days} slots={r.slots} entries={r.entries} view={role === "teacher" ? "teacher" : "section"}
                           highlightDay={todayDay} cancelled={cancelledThisWeek} onSelect={role === "teacher" ? setActing : undefined} />
          </div>
          <Agenda routine={r} todayDay={todayDay} cancelled={cancelledThisWeek} onSelect={role === "teacher" ? setActing : undefined} />
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Panel title="Today" meta={`${todays.length} class${todays.length === 1 ? "" : "es"}`}>
              <TodayList routine={r} items={todays} cancelled={cancelledThisWeek} />
            </Panel>
            <Panel title="Changes in the next 3 weeks" meta={`${r.exceptions.length}`}>
              <ChangeList items={r.exceptions} routine={r} />
            </Panel>
          </div>
        </>
      )}
      {role === "teacher" && <ClassActionDialog entry={acting} routine={r} onClose={() => setActing(null)} />}
    </div>
  );
}

/** Phone layout: the week as a list of days instead of a wide grid. */
function Agenda({ routine, todayDay, cancelled, onSelect }: {
  routine: MyRoutine; todayDay?: number; cancelled: Map<number, string>; onSelect?: (e: Entry) => void;
}) {
  return (
    <div className="flex flex-col gap-4 sm:hidden">
      {routine.days.filter((d) => d.working).map((d) => {
        const items = routine.entries.filter((e) => e.day === d.day).sort((a, b) => a.start_index - b.start_index);
        return (
          <section key={d.day} className={`card flex flex-col gap-3 p-4 ${d.day === todayDay ? "ring-2 ring-brand-sun/60" : ""}`}>
            <h2 className="flex items-center justify-between text-sm font-bold">
              {d.name}
              {d.day === todayDay && <span className="font-mono text-[0.65rem] uppercase text-muted">Today</span>}
            </h2>
            {items.length === 0 ? <p className="text-sm text-muted">No classes.</p> : (
              <div onClick={(ev) => {
                const id = Number((ev.target as HTMLElement).closest("[data-entry]")?.getAttribute("data-entry"));
                const e = items.find((x) => x.id === id);
                if (e && onSelect) onSelect(e);
              }}>
                <TodayList routine={routine} items={items} cancelled={cancelled} />
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}

export function TodayList({ routine, items, cancelled }: { routine: MyRoutine; items: Entry[]; cancelled?: Map<number, string> }) {
  if (items.length === 0) return <p className="text-sm text-muted">No classes today.</p>;
  return (
    <ul className="flex flex-col divide-y divide-line">
      {items.map((e) => {
        const s = routine.slots[e.start_index];
        const end = routine.slots[e.start_index + e.span - 1];
        const off = cancelled?.get(e.id);
        return (
          <li key={e.id} data-entry={e.id} className={`flex items-center gap-4 py-2.5 first:pt-0 last:pb-0 ${off ? "opacity-60" : ""}`}>
            <span className="w-24 shrink-0 font-mono text-xs text-muted">{s?.start.slice(0, 5)}–{end?.end.slice(0, 5)}</span>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className={`whitespace-nowrap font-mono font-semibold ${off ? "line-through" : ""}`}>{e.course_code}</span>
                {e.course_type === "lab" && <Badge tone="green">Lab</Badge>}
                {off && <Badge tone="danger">{off}</Badge>}
              </div>
              <div className="truncate text-sm text-muted">{e.course_title}</div>
            </div>
            <span className="shrink-0 whitespace-nowrap font-mono text-sm">{e.room_code}</span>
          </li>
        );
      })}
    </ul>
  );
}

function ChangeList({ items, routine }: { items: ClassException[]; routine: MyRoutine }) {
  if (items.length === 0) return <p className="text-sm text-muted">No cancelled or moved classes.</p>;
  return (
    <ul className="flex flex-col gap-2">
      {items.map((x) => {
        const slot = routine.slots.find((s) => s.id === x.new_slot_id);
        return (
          <li key={x.id} className="flex items-start gap-3 rounded-lg border border-line px-3 py-2 text-sm">
            {x.kind === "cancel" ? <CalendarX2 size={18} className="mt-0.5 shrink-0 text-danger" /> : <MoveRight size={18} className="mt-0.5 shrink-0 text-brand-sky" />}
            <div>
              <div className="font-semibold">
                <span className="font-mono">{x.course_code}</span> · {x.section_label}
              </div>
              <div className="text-muted">
                {x.kind === "cancel"
                  ? `Cancelled on ${fmtDate(x.class_date)}`
                  : `${fmtDate(x.class_date)} → ${x.new_date ? fmtDate(x.new_date) : ""} ${slot ? slotText(slot) : ""}, room ${x.new_room_code}`}
                {x.reason && ` · ${x.reason}`}
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/** Next few dates this class meets (within the next 5 weeks). */
function upcomingDates(entry: Entry, todayIso: string, count = 5): string[] {
  const out: string[] = [];
  const d = new Date(`${todayIso}T06:00:00Z`);
  for (let i = 0; i < 40 && out.length < count; i++) {
    const day = (d.getUTCDay() + 6) % 7;
    if (day === entry.day) out.push(d.toISOString().slice(0, 10));
    d.setUTCDate(d.getUTCDate() + 1);
  }
  return out;
}

function ClassActionDialog({ entry, routine, onClose }: { entry: Entry | null; routine?: MyRoutine; onClose: () => void }) {
  const [classDate, setClassDate] = useState("");
  const [kind, setKind] = useState<"cancel" | "reschedule">("cancel");
  const [newDate, setNewDate] = useState("");
  const [options, setOptions] = useState<RescheduleOption[] | null>(null);
  const [slotId, setSlotId] = useState("");
  const [roomId, setRoomId] = useState("");
  const [reason, setReason] = useState("");
  const save = useRoutineAction<object>("post", () => `/teacher/classes/${entry?.id}/exceptions`);
  if (!entry || !routine) return null;
  const dates = upcomingDates(entry, routine.today);
  const chosenDate = classDate || dates[0];
  const close = () => { setClassDate(""); setKind("cancel"); setNewDate(""); setOptions(null); setSlotId(""); setRoomId(""); setReason(""); onClose(); };

  async function loadOptions(d: string) {
    setNewDate(d); setOptions(null); setSlotId(""); setRoomId("");
    if (!d) return;
    try {
      const { data } = await api.get<RescheduleOption[]>(`/teacher/classes/${entry!.id}/reschedule-options`, { params: { date: d } });
      setOptions(data);
    } catch (e) { toast.error(errorMessage(e)); }
  }
  const slotOpt = options?.find((o) => String(o.slot_id) === slotId);

  async function submit() {
    try {
      await save.mutateAsync(kind === "cancel"
        ? { class_date: chosenDate, kind, reason: reason || null }
        : { class_date: chosenDate, kind, new_date: newDate, new_slot_id: Number(slotId), new_room_id: Number(roomId), reason: reason || null });
      toast.success(kind === "cancel" ? `${entry!.course_code} on ${fmtDate(chosenDate)} cancelled. Students were notified.` : `${entry!.course_code} moved. Students were notified.`);
      close();
    } catch (e) { toast.error(errorMessage(e)); }
  }

  return (
    <Modal open onClose={close} title={`${entry.course_code} · ${entry.section_label}`}
           description={`${routine.days.find((d) => d.day === entry.day)?.name}s ${slotText(routine.slots[entry.start_index])} · Room ${entry.room_code} · ${entry.students} students`}
           footer={<>
             <Button variant="ghost" onClick={close}>Close</Button>
             <Button variant={kind === "cancel" ? "danger" : "primary"} onClick={submit}
                     disabled={save.isPending || (kind === "reschedule" && !(newDate && slotId && roomId))}>
               {save.isPending ? "Saving…" : kind === "cancel" ? "Cancel this class" : "Move this class"}
             </Button>
           </>}>
      <div className="flex flex-col gap-4">
        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-semibold">Which date?</span>
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Class date">
            {dates.map((d) => (
              <button key={d} role="radio" aria-checked={chosenDate === d} onClick={() => setClassDate(d)}
                      className={`rounded-full border px-3 py-1 text-sm ${chosenDate === d ? "border-brand-sky bg-soft-sky font-semibold" : "border-line"}`}>{fmtDate(d)}</button>
            ))}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-1 rounded-lg bg-sunken p-1" role="radiogroup" aria-label="Action">
          {(["cancel", "reschedule"] as const).map((k) => (
            <button key={k} role="radio" aria-checked={kind === k} onClick={() => setKind(k)}
                    className={`rounded-md py-1.5 text-sm font-semibold ${kind === k ? "bg-surface shadow" : "text-muted"}`}>{k === "cancel" ? "Cancel" : "Reschedule"}</button>
          ))}
        </div>
        {kind === "reschedule" && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field id="new-date" label="New date" className="sm:col-span-2">
              <input id="new-date" type="date" className={inputClass} value={newDate} min={routine.today} onChange={(e) => loadOptions(e.target.value)} />
            </Field>
            {options && options.length === 0 && <p className="text-sm text-danger sm:col-span-2">No free time that day for you, the section and a suitable room. Try another date.</p>}
            {options && options.length > 0 && (
              <>
                <Field id="new-slot" label="Free time">
                  <Select id="new-slot" value={slotId} onChange={(v) => { setSlotId(v); setRoomId(""); }} placeholder="Choose a time"
                          options={options.map((o) => ({ value: o.slot_id, label: o.slot_text }))} />
                </Field>
                <Field id="new-room" label="Free room">
                  <Select id="new-room" value={roomId} onChange={setRoomId} placeholder="Choose a room" disabled={!slotOpt}
                          options={(slotOpt?.rooms ?? []).map((r) => ({ value: r.id, label: `${r.code} · ${r.capacity} seats` }))} />
                </Field>
              </>
            )}
          </div>
        )}
        <Field id="reason" label="Reason (shown to students)">
          <input id="reason" className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Faculty meeting" maxLength={255} />
        </Field>
      </div>
    </Modal>
  );
}
