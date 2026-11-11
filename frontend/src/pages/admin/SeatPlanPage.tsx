import { Armchair, Check, Download, FileBadge2, UserCheck, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useLookup } from "@/api/admin";
import { errorMessage } from "@/api/client";
import {
  dayLabel, useExamDetail, useExamSchedules, useSeatMap, useUnavailableRequests, type Duty,
  type ExamDetail, type ExamSlot, type Unavailable,
} from "@/api/exam";
import { downloadFile, hhmm, useRoutineAction } from "@/api/routine";
import { SeatMap } from "@/components/exam/SeatMap";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Select } from "@/components/ui/form";
import { Button, toast } from "@/components/ui/overlay";
import { Tabs } from "@/components/ui/table";
import { shortDate } from "@/lib/format";

export default function SeatPlanPage() {
  const schedules = useExamSchedules();
  const [params, setParams] = useSearchParams();
  const requested = Number(params.get("schedule")) || null;
  const rows = schedules.data ?? [];
  const fallback = rows.find((r) => r.status === "published") ?? rows.find((r) => r.status !== "archived") ?? rows[0];
  const id = rows.some((r) => r.id === requested) ? requested : fallback?.id ?? null;
  const detail = useExamDetail(id);
  const d = detail.data && detail.data.schedule.id === id ? detail.data : undefined;

  if (schedules.error) return <ErrorState error={schedules.error} onRetry={() => schedules.refetch()} />;
  const choose = (v: string) => { const p = new URLSearchParams(params); p.set("schedule", v); setParams(p, { replace: true }); };

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Scheduling"
        title="Seat plan & duty"
        description="Every student's room and seat, invigilator duties, admit cards and teachers' leave requests."
        actions={rows.length > 0 && (
          <Select id="sched" aria-label="Exam schedule" value={id ?? ""} onChange={choose} className="sm:w-80"
                  options={rows.map((r) => ({ value: r.id, label: `${r.title} · ${r.status}` }))} />
        )}
      />
      {schedules.isLoading ? <Skeleton className="h-96" /> : rows.length === 0 ? (
        <>
          <EmptyState icon={<Armchair size={28} />} title="No exam schedule yet">
            Generate one under <Link to="/admin/exam-routine" className="font-semibold text-brand-sky hover:underline">Exam routine</Link>; seats and duties are made with it.
          </EmptyState>
          <Panel title="Leave requests"><LeaveRequests /></Panel>
        </>
      ) : (
        <Tabs tabs={[{ key: "seats", label: "Rooms & seats" }, { key: "duty", label: "Invigilators" },
                     { key: "admit", label: "Admit cards" }, { key: "leave", label: "Leave requests" }]}>
          {(tab) => {
            if (tab === "leave") return <Panel title="Leave requests" meta="Approved dates are kept free of duties"><LeaveRequests /></Panel>;
            if (detail.error) return <ErrorState error={detail.error} onRetry={() => detail.refetch()} />;
            if (!d) return <Skeleton className="h-96" />;
            if (tab === "seats") return <RoomsAndSeats d={d} />;
            if (tab === "duty") return <Invigilators d={d} />;
            return <AdmitCards d={d} />;
          }}
        </Tabs>
      )}
    </div>
  );
}

/* -------------------------------------------------------- Rooms & seats --- */

function RoomsAndSeats({ d }: { d: ExamDetail }) {
  const used = useMemo(() => d.slots.filter((s) => d.entries.some((e) => e.slot_id === s.id)), [d]);
  const [slotId, setSlotId] = useState<number | null>(null);
  const [roomId, setRoomId] = useState<number | null>(null);
  const slot = used.find((s) => s.id === slotId) ?? used[0];
  const rooms = useMemo(() => roomsIn(d, slot), [d, slot]);
  const room = rooms.find((r) => r.id === roomId) ?? rooms[0];
  useEffect(() => setRoomId(null), [slotId]);
  const map = useSeatMap("admin", d.schedule.id, slot?.id ?? null, room?.id ?? null);
  const dl = (q: string) => downloadFile(`/admin/exam-routines/${d.schedule.id}/seat-plan.pdf${q}`, "seat-plan.pdf").catch((e) => toast.error(errorMessage(e)));

  if (!slot) return <EmptyState icon={<Armchair size={28} />} title="No exams are scheduled" />;
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[15rem_1fr]">
      <Panel title="Exam slots" meta={`${used.length}`}>
        <ul className="-mx-2 flex max-h-[34rem] flex-col gap-0.5 overflow-y-auto xl:max-h-none">
          {used.map((s) => {
            const items = d.entries.filter((e) => e.slot_id === s.id);
            const active = s.id === slot.id;
            return (
              <li key={s.id}>
                <button onClick={() => setSlotId(s.id)} aria-current={active}
                        className={`flex w-full flex-col rounded-lg px-3 py-2 text-left ${active ? "bg-soft-sky" : "hover:bg-sunken"}`}>
                  <span className="text-sm font-semibold">{dayLabel(s.day)} · {hhmm(s.start)}</span>
                  <span className="truncate font-mono text-[0.7rem] text-muted">{items.map((e) => e.course_code).join(", ")}</span>
                </button>
              </li>
            );
          })}
        </ul>
      </Panel>
      <div className="flex min-w-0 flex-col gap-6">
        <Panel title={`${dayLabel(slot.day, { weekday: "long", day: "numeric", month: "long" })} · ${hhmm(slot.start)}–${hhmm(slot.end)}`}
               meta={`${rooms.length} rooms · ${rooms.reduce((a, r) => a + r.seated, 0)} seated`}>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => dl(`?slot_id=${slot.id}`)}><Download size={14} /> This slot's seat plans</Button>
            <Button size="sm" variant="ghost" onClick={() => dl("")}><Download size={14} /> All rooms, all days</Button>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {rooms.map((r) => (
              <button key={r.id} onClick={() => setRoomId(r.id)} aria-pressed={room?.id === r.id}
                      className={`flex flex-col gap-1.5 rounded-lg border p-3 text-left transition ${room?.id === r.id ? "border-brand-sky bg-soft-sky/60" : "border-line hover:bg-sunken"}`}>
                <span className="flex items-center justify-between">
                  <span className="font-display font-bold">Room {r.code}</span>
                  <span className="font-mono text-xs text-muted">{r.seated}/{r.seats}</span>
                </span>
                <span className="h-1.5 overflow-hidden rounded-full bg-sunken">
                  <span className="block h-full rounded-full bg-brand-green" style={{ width: `${Math.min(100, (r.seated / Math.max(1, r.seats)) * 100)}%` }} />
                </span>
                <span className="font-mono text-xs">{r.courses.join(" + ")}</span>
                <span className="truncate text-xs text-muted">{r.staff.length ? r.staff.join(", ") : "No invigilator"}</span>
              </button>
            ))}
          </div>
        </Panel>
        <Panel title="Seat map">
          {map.isLoading || !map.data ? <Skeleton className="h-80" /> : map.error ? <ErrorState error={map.error} /> : <SeatMap map={map.data} />}
        </Panel>
      </div>
    </div>
  );
}

function roomsIn(d: ExamDetail, slot?: ExamSlot) {
  if (!slot) return [];
  const byRoom = new Map<number, { id: number; code: string; seats: number; seated: number; courses: string[]; staff: string[] }>();
  const info = new Map(d.rooms.map((r) => [r.id, r]));
  for (const e of d.entries.filter((x) => x.slot_id === slot.id)) {
    for (const a of e.rooms) {
      const r = byRoom.get(a.room_id) ?? { id: a.room_id, code: a.room_code, seats: info.get(a.room_id)?.seats ?? a.seats, seated: 0, courses: [], staff: [] };
      r.seated += a.seats;
      r.courses.push(e.course_code);
      byRoom.set(a.room_id, r);
    }
  }
  for (const du of d.duties.filter((x) => x.slot_id === slot.id)) {
    byRoom.get(du.room_id)?.staff.push(du.role === "chief" ? `${du.teacher_name} (chief)` : du.teacher_name);
  }
  return [...byRoom.values()].sort((a, b) => a.code.localeCompare(b.code));
}

/* --------------------------------------------------------- Invigilators --- */

function Invigilators({ d }: { d: ExamDetail }) {
  const change = useRoutineAction<{ duty: number; teacher: number }, ExamDetail>("patch", (b) => `/admin/exam-routines/${d.schedule.id}/duties/${b.duty}`, { body: (b) => ({ teacher_id: b.teacher }) });
  const live = d.schedule.status !== "archived";
  const max = Math.max(1, ...d.teachers.map((t) => t.duties));
  const slotById = new Map(d.slots.map((s) => [s.id, s]));
  const bySlot = new Map<number, Duty[]>();
  for (const du of d.duties) bySlot.set(du.slot_id, [...(bySlot.get(du.slot_id) ?? []), du]);
  const order = [...bySlot.keys()].sort((a, b) => (slotById.get(a)!.day + slotById.get(a)!.start).localeCompare(slotById.get(b)!.day + slotById.get(b)!.start));
  const courses = (slot: number, room: number) => d.entries.filter((e) => e.slot_id === slot && e.rooms.some((r) => r.room_id === room)).map((e) => e.course_code).join(" + ");

  async function swap(duty: Duty, teacher: number) {
    try {
      await change.mutateAsync({ duty: duty.id, teacher });
      toast.success(`${duty.room_code}: ${d.teachers.find((t) => t.id === teacher)?.name} now invigilates${d.schedule.status === "published" ? " (both teachers notified)" : ""}.`);
    } catch (err) { toast.error(errorMessage(err)); }
  }

  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[20rem_1fr]">
      <Panel title="Duties per teacher" meta={`${d.duties.length} duties`}>
        <ul className="flex flex-col gap-2.5">
          {[...d.teachers].sort((a, b) => b.duties - a.duties || a.name.localeCompare(b.name)).map((t) => (
            <li key={t.id} className="flex flex-col gap-1">
              <span className="flex items-center justify-between text-sm">
                <span className="truncate">{t.name}</span>
                <span className="font-mono text-xs text-muted">{t.duties}</span>
              </span>
              <span className="h-1.5 overflow-hidden rounded-full bg-sunken">
                <span className="block h-full rounded-full bg-brand-sky" style={{ width: `${(t.duties / max) * 100}%` }} />
              </span>
              {t.unavailable.length > 0 && <span className="text-[0.7rem] text-muted">On leave: {t.unavailable.map((x) => dayLabel(x)).join(", ")}</span>}
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title="Roster" meta={live ? "Pick a name to swap an invigilator" : "Archived: read-only"}>
        <Button size="sm" variant="secondary" className="self-start"
                onClick={() => downloadFile(`/admin/exam-routines/${d.schedule.id}/duties.pdf`, "invigilation.pdf").catch((e) => toast.error(errorMessage(e)))}>
          <Download size={14} /> Roster PDF
        </Button>
        {order.length === 0 ? <p className="text-sm text-muted">No duties.</p> : (
          <div className="relative -mx-5 overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead>
                <tr className="border-b border-line text-left">
                  {["When", "Room", "Courses", "Role", "Invigilator"].map((h) => <th key={h} className="eyebrow px-3 pb-2 font-semibold first:pl-5">{h}</th>)}
                </tr>
              </thead>
              <tbody>
                {order.map((sid) => {
                  const s = slotById.get(sid)!;
                  const list = [...bySlot.get(sid)!].sort((a, b) => a.room_code.localeCompare(b.room_code) || (a.role === "chief" ? -1 : 1));
                  const busy = new Set(list.map((x) => x.teacher_id));
                  return list.map((du, i) => (
                    <tr key={du.id} className={i === 0 ? "border-t-2 border-line" : "border-t border-line/60"}>
                      <td className="whitespace-nowrap px-3 py-2 pl-5 font-semibold">{i === 0 ? `${dayLabel(s.day)} ${hhmm(s.start)}` : ""}</td>
                      <td className="px-3 py-2 font-mono">{du.room_code}</td>
                      <td className="px-3 py-2 font-mono text-xs">{courses(sid, du.room_id)}</td>
                      <td className="px-3 py-2">{du.role === "chief" ? <Badge tone="sun">Chief</Badge> : <Badge>Assistant</Badge>}</td>
                      <td className="px-3 py-1.5">
                        {live ? (
                          <Select id={`duty-${du.id}`} aria-label={`Invigilator for ${du.room_code}`} value={du.teacher_id} disabled={change.isPending}
                                  onChange={(v) => swap(du, Number(v))} className="h-9 min-w-[12rem]"
                                  options={d.teachers.filter((t) => t.id === du.teacher_id || (!busy.has(t.id) && !t.unavailable.includes(s.day)))
                                    .map((t) => ({ value: t.id, label: `${t.name} (${t.duties})` }))} />
                        ) : du.teacher_name}
                      </td>
                    </tr>
                  ));
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}

/* --------------------------------------------------------- Admit cards --- */

interface SectionRow { id: number; label: string; students: number; batch_code: string }

function AdmitCards({ d }: { d: ExamDetail }) {
  const sections = useLookup<SectionRow>("sections");
  const issued = Boolean(d.schedule.published_at);
  const dl = (q: string, name: string) => downloadFile(`/admin/exam-routines/${d.schedule.id}/admit-cards.pdf${q}`, name).catch((e) => toast.error(errorMessage(e)));
  const batches = new Set(d.entries.flatMap((e) => e.batches));
  return (
    <Panel title="Admit cards" meta={issued ? `Issued ${shortDate(d.schedule.published_at)}` : "Not issued yet"}>
      {!issued ? (
        <EmptyState icon={<FileBadge2 size={28} />} title="Admit cards are issued when you publish">
          Each card lists the student's exams with date, time, room and seat, and carries a QR code anyone can scan to check it's genuine.
        </EmptyState>
      ) : (
        <div className="flex flex-col gap-4">
          <p className="max-w-[70ch] text-sm text-muted">
            One A4 page per student with every exam, room and seat, and a QR code that opens a public check page.
            Students can also download their own card from the portal.
          </p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {sections.rows.filter((s) => batches.has(s.batch_code)).map((s) => (
              <button key={s.id} onClick={() => dl(`?section_id=${s.id}`, `admit-${s.label}.pdf`)}
                      className="flex items-center justify-between gap-2 rounded-lg border border-line px-3 py-2.5 text-left hover:bg-sunken">
                <span className="flex flex-col">
                  <span className="font-semibold">{s.label}</span>
                  <span className="font-mono text-xs text-muted">{s.students} students</span>
                </span>
                <Download size={16} className="text-muted" />
              </button>
            ))}
          </div>
          <Button variant="secondary" className="self-start" onClick={() => dl("", "admit-cards.pdf")}><Download size={16} /> All admit cards</Button>
        </div>
      )}
    </Panel>
  );
}

/* --------------------------------------------------------- Leave requests --- */

const LEAVE_TONE = { pending: "sun", approved: "green", rejected: "neutral" } as const;

function LeaveRequests() {
  const q = useUnavailableRequests();
  const review = useRoutineAction<{ id: number; status: "approved" | "rejected" }, { message: string }>("patch", (b) => `/admin/unavailable-dates/${b.id}`, { body: (b) => ({ status: b.status }) });
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Skeleton className="h-40" />;
  if (q.data.length === 0) {
    return <EmptyState icon={<UserCheck size={28} />} title="No leave requests">Teachers ask for dates they can't invigilate from their Exam duty page.</EmptyState>;
  }
  async function decide(r: Unavailable, status: "approved" | "rejected") {
    try { toast.success((await review.mutateAsync({ id: r.id, status })).message); } catch (err) { toast.error(errorMessage(err)); }
  }
  return (
    <ul className="flex flex-col divide-y divide-line">
      {q.data.map((r) => (
        <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold">{r.teacher_name}</span>
              <Badge tone={LEAVE_TONE[r.status]}>{r.status}</Badge>
              {r.status === "pending" && r.affected_duties > 0 && <Badge tone="danger">{r.affected_duties} duty to reassign</Badge>}
            </div>
            <div className="text-sm text-muted">{dayLabel(r.day, { weekday: "long", day: "numeric", month: "long", year: "numeric" })} · {r.reason}</div>
          </div>
          {r.status === "pending" && (
            <div className="flex gap-2">
              <Button size="sm" variant="ghost" disabled={review.isPending} onClick={() => decide(r, "rejected")}><X size={14} /> Decline</Button>
              <Button size="sm" disabled={review.isPending} onClick={() => decide(r, "approved")}><Check size={14} /> Approve</Button>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}
