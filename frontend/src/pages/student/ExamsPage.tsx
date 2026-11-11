import { Armchair, CalendarRange, Clock, Download, MapPin, QrCode } from "lucide-react";
import { Fragment, useState } from "react";
import { errorMessage } from "@/api/client";
import { dayLabel, daysBetween, EXAM_TYPE_LABEL, useMyExams, useSeatMap, type MyExam, type MyExamSchedule } from "@/api/exam";
import { downloadFile, hhmm } from "@/api/routine";
import { SeatMap } from "@/components/exam/SeatMap";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Button, Modal, toast } from "@/components/ui/overlay";
import { whenText } from "@/pages/teacher/ExamDutyPage";

export default function ExamsPage() {
  const q = useMyExams();
  const [seat, setSeat] = useState<{ schedule: number; exam: MyExam } | null>(null);
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const data = q.data;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Schedule" title="Exams & seat"
                  description="Your exam dates, rooms and seats from the published exam routine. Seats can change between exams; check each one." />
      {!data ? <Skeleton className="h-96" /> : data.schedules.length === 0 ? (
        <EmptyState icon={<CalendarRange size={28} />} title="No exam routine published yet">
          When the academic office publishes the exam routine, your dates, room, seat and admit card appear here.
        </EmptyState>
      ) : data.schedules.map((s) => (
        <Schedule key={s.id} s={s} today={data.today} onSeat={(exam) => setSeat({ schedule: s.id, exam })} />
      ))}
      {seat && <SeatDialog schedule={seat.schedule} exam={seat.exam} onClose={() => setSeat(null)} />}
    </div>
  );
}

function Schedule({ s, today, onSeat }: { s: MyExamSchedule; today: string; onSeat: (e: MyExam) => void }) {
  const next = s.exams.find((e) => e.day >= today);
  const admit = () => downloadFile(`/student/exams/${s.id}/admit-card.pdf`, "admit-card.pdf").catch((e) => toast.error(errorMessage(e)));
  return (
    <section className="flex flex-col gap-6">
      {next && (
        <div className="card relative overflow-hidden p-0">
          <div className="absolute inset-y-0 left-0 w-1.5 bg-brand-sun" />
          <div className="grid grid-cols-1 gap-5 p-5 pl-7 md:grid-cols-[1fr_auto] md:items-center">
            <div className="flex flex-col gap-1">
              <span className="eyebrow">Next exam · {whenText(daysBetween(today, next.day))}</span>
              <span className="font-display text-2xl font-extrabold tracking-tight">{next.course_code} · {next.course_title}</span>
              <span className="flex flex-wrap gap-x-4 gap-y-1 text-muted">
                <span className="inline-flex items-center gap-1.5"><CalendarRange size={15} /> {dayLabel(next.day, { weekday: "long", day: "numeric", month: "long" })}</span>
                <span className="inline-flex items-center gap-1.5"><Clock size={15} /> {hhmm(next.start)}–{hhmm(next.end)}</span>
                {next.building && <span className="inline-flex items-center gap-1.5"><MapPin size={15} /> {next.building} · floor {next.floor}</span>}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <div className="flex flex-col items-center rounded-xl bg-brand-navy px-5 py-3 text-white dark:bg-sunken">
                <span className="font-mono text-[0.65rem] uppercase tracking-wider opacity-70">Room</span>
                <span className="font-display text-2xl font-extrabold">{next.room_code ?? "—"}</span>
              </div>
              <div className="flex flex-col items-center rounded-xl bg-brand-sun px-5 py-3 text-[#06101c]">
                <span className="font-mono text-[0.65rem] uppercase tracking-wider opacity-70">Seat</span>
                <span className="font-display text-2xl font-extrabold">{next.seat_no ?? "—"}</span>
              </div>
            </div>
          </div>
        </div>
      )}

      <Panel title={s.title} meta={`${EXAM_TYPE_LABEL[s.exam_type]} · ${s.exams.length} exams`}>
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={admit}><Download size={16} /> Admit card</Button>
          {s.admit_card_serial && (
            <span className="inline-flex items-center gap-1.5 font-mono text-xs text-muted"><QrCode size={14} /> {s.admit_card_serial}</span>
          )}
        </div>
        <ol className="flex flex-col">
          {s.exams.map((e, i) => {
            const prev = s.exams[i - 1];
            const free = prev ? daysBetween(prev.day, e.day) - 1 : null;
            const done = e.day < today;
            return (
              <Fragment key={e.entry_id}>
                {free !== null && free > 0 && (
                  <li className="ml-[2.2rem] border-l-2 border-dashed border-line py-1.5 pl-5 font-mono text-[0.7rem] text-muted">
                    {free} free day{free > 1 ? "s" : ""} to prepare
                  </li>
                )}
                <li className={`flex items-center gap-4 rounded-xl border border-line p-3 ${done ? "opacity-55" : ""} ${e === s.exams.find((x) => x.day >= today) ? "border-brand-sun/60 bg-soft-sun/40" : ""}`}>
                  <div className="flex w-14 shrink-0 flex-col items-center">
                    <span className="font-mono text-[0.62rem] uppercase text-muted">{dayLabel(e.day, { weekday: "short" })}</span>
                    <span className="font-display text-xl font-extrabold leading-tight">{dayLabel(e.day, { day: "numeric" })}</span>
                    <span className="font-mono text-[0.62rem] uppercase text-muted">{dayLabel(e.day, { month: "short" })}</span>
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-semibold">{e.course_code}</span>
                      <span className="truncate text-muted">{e.course_title}</span>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-sm">
                      <span className="font-mono text-xs text-muted">{hhmm(e.start)}–{hhmm(e.end)}</span>
                      <Badge tone="sky">Room {e.room_code}</Badge>
                      <Badge tone="sun">Seat {e.seat_no}</Badge>
                    </div>
                  </div>
                  {e.room_id && (
                    <Button size="sm" variant="ghost" onClick={() => onSeat(e)} aria-label={`Seat map for ${e.course_code}`}>
                      <Armchair size={15} /> <span className="hidden sm:inline">Seat map</span>
                    </Button>
                  )}
                </li>
              </Fragment>
            );
          })}
        </ol>
      </Panel>
    </section>
  );
}

function SeatDialog({ schedule, exam, onClose }: { schedule: number; exam: MyExam; onClose: () => void }) {
  const q = useSeatMap("student", schedule, exam.slot_id, exam.room_id);
  return (
    <Modal open onClose={onClose} size="lg" title={`${exam.course_code} · seat ${exam.seat_no}`}
           description="Your seat is highlighted. Students next to you sit a different paper when two courses share the room.">
      {q.error ? <ErrorState error={q.error} /> : !q.data ? <Skeleton className="h-72" /> : <SeatMap map={q.data} compact />}
    </Modal>
  );
}
