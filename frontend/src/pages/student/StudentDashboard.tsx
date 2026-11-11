import { Armchair, BookOpen, CalendarDays, NotebookPen } from "lucide-react";
import { useStudentDashboard } from "@/api/dashboard";
import { dayLabel, daysBetween, useMyExams } from "@/api/exam";
import { hhmm } from "@/api/routine";
import { whenText } from "@/pages/teacher/ExamDutyPage";
import { useMyRoutine } from "@/api/routine";
import { TodayList } from "@/components/routine/PersonalRoutine";
import { Link } from "react-router-dom";
import { Badge, EmptyState, ErrorState, NoticeList, PageHeader, Panel } from "@/components/ui";
import { firstName, greeting } from "@/lib/format";
import { DashboardSkeleton } from "@/pages/admin/AdminDashboard";
import { PercentBar } from "@/pages/teacher/AttendancePage";
import { minutesText } from "@/api/engagement";
import { useAuth } from "@/store/auth";

export default function StudentDashboard() {
  const user = useAuth((s) => s.user)!;
  const s = user.student;
  const { data, isLoading, error, refetch } = useStudentDashboard();
  const routine = useMyRoutine("student");
  const exams = useMyExams();
  const nextExam = exams.data?.schedules.flatMap((x) => x.exams).filter((e) => e.day >= exams.data!.today)
    .sort((a, b) => (a.day + a.start).localeCompare(b.day + b.start))[0];
  const r = routine.data;
  const todayDay = r ? (new Date(`${r.today}T06:00:00Z`).getUTCDay() + 6) % 7 : -1;
  const todays = (r?.entries ?? []).filter((e) => e.day === todayDay).sort((a, b) => a.start_index - b.start_index);
  const cancelledToday = new Map((r?.exceptions ?? []).filter((x) => x.class_date === r?.today)
    .map((x) => [x.entry_id, x.kind === "cancel" ? "Cancelled" : "Moved"] as [number, string]));

  if (error) return <ErrorState error={error} onRetry={() => refetch()} />;
  if (isLoading || !data) return <DashboardSkeleton />;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={s ? `${s.department_code} · Batch ${s.batch.split("-")[1] ?? s.batch} · Section ${s.section}` : "Student"}
        title={`${greeting()}, ${firstName(user.full_name)}`}
        description={user.full_name_bn ?? undefined}
        actions={data.semester && <Badge tone="green">{data.semester}</Badge>}
      />

      {s && (
        <dl className="card grid grid-cols-2 divide-line sm:grid-cols-4 sm:divide-x">
          {[
            ["Student ID", s.student_no],
            ["Roll", String(s.roll_no)],
            ["Courses", String(data.courses.length)],
            ["Credits", data.total_credits.toFixed(1)],
          ].map(([k, v]) => (
            <div key={k} className="flex flex-col gap-0.5 px-5 py-4">
              <dt className="eyebrow">{k}</dt>
              <dd className="font-mono text-lg font-semibold tabular-nums">{v}</dd>
            </div>
          ))}
        </dl>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.6fr_1fr]">
        <div className="flex flex-col gap-6">
          <Panel title="Today's classes" meta={r?.routine_id ? `${todays.length} today` : undefined}>
            {r?.routine_id ? (
              <>
                <TodayList routine={r} items={todays} cancelled={cancelledToday} />
                <Link to="/student/routine" className="self-start text-sm font-semibold text-brand-sky hover:underline">Full weekly routine</Link>
              </>
            ) : (
              <EmptyState icon={<CalendarDays size={28} />} title="Your class routine isn't published yet">
                Once the academic office publishes the routine, today's classes, rooms and times show here.
              </EmptyState>
            )}
          </Panel>

          <Panel title="My courses" meta={`${data.total_credits.toFixed(1)} credits`}>
            {data.courses.length === 0 ? (
              <EmptyState icon={<BookOpen size={28} />} title="No enrolled courses">
                Your enrollments for this semester will appear here.
              </EmptyState>
            ) : (
              <ul className="flex flex-col divide-y divide-line">
                {data.courses.map((c) => (
                  <li key={`${c.course_code}-${c.section}`} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono font-semibold">{c.course_code}</span>
                        {c.course_type === "lab" && <Badge tone="green">Lab</Badge>}
                        {c.enroll_type !== "regular" && <Badge tone="sun">{c.enroll_type} · {c.section}</Badge>}
                      </div>
                      <div className="text-muted">{c.course_title}</div>
                    </div>
                    <div className="text-right text-sm">
                      <div>{c.teacher ?? "Teacher not assigned"}</div>
                      <div className="font-mono text-xs text-muted">{c.credit.toFixed(1)} cr</div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>

        <div className="flex flex-col gap-6">
          {nextExam && exams.data && (
            <Link to="/student/exams" className="card group relative flex flex-col gap-2 overflow-hidden p-5 hover:border-brand-sun/70">
              <span className="absolute inset-y-0 left-0 w-1.5 bg-brand-sun" />
              <span className="eyebrow">Next exam · {whenText(daysBetween(exams.data.today, nextExam.day))}</span>
              <span className="font-display text-xl font-bold">{nextExam.course_code} · {nextExam.course_title}</span>
              <span className="text-sm text-muted">{dayLabel(nextExam.day, { weekday: "long", day: "numeric", month: "short" })} · {hhmm(nextExam.start)}–{hhmm(nextExam.end)}</span>
              <span className="flex items-center gap-2 font-mono text-sm font-semibold">
                <Armchair size={15} className="text-brand-sun" /> Room {nextExam.room_code} · Seat {nextExam.seat_no}
              </span>
            </Link>
          )}
          <Link to="/student/planner" className="card flex flex-col gap-2 p-5 hover:border-brand-sky/60">
            <span className="eyebrow flex items-center gap-1.5"><NotebookPen size={13} /> Today's study plan</span>
            {data.plan_today ? (
              <>
                <span className="font-display text-xl font-bold">
                  {data.plan_today.tasks === 0 ? "Nothing planned today" : `${data.plan_today.done} of ${data.plan_today.tasks} tasks done`}
                </span>
                {data.plan_today.tasks > 0 && (
                  <div className="h-1.5 overflow-hidden rounded-full bg-sunken">
                    <div className="h-full rounded-full bg-brand-green" style={{ width: `${(data.plan_today.done / data.plan_today.tasks) * 100}%` }} />
                  </div>
                )}
                <span className="text-sm text-muted">
                  {data.plan_today.tasks > 0 && `${minutesText(data.plan_today.minutes)} planned`}
                  {data.plan_today.next_exam && `${data.plan_today.tasks > 0 ? " · " : ""}next exam ${data.plan_today.next_exam}`}
                </span>
              </>
            ) : <span className="text-sm text-muted">Make a day-by-day plan from your exam dates and weak topics.</span>}
          </Link>
          {data.attendance.some((a) => a.percent !== null) && (
            <Panel title="Attendance" meta={`minimum ${data.attendance_threshold}%`}>
              <ul className="flex flex-col gap-2.5">
                {data.attendance.map((a) => (
                  <li key={a.course_code} className="flex items-center justify-between gap-3">
                    <span className={`font-mono text-sm font-semibold ${a.status === "low" ? "text-danger" : ""}`}>{a.course_code}</span>
                    <PercentBar value={a.percent} threshold={data.attendance_threshold} />
                  </li>
                ))}
              </ul>
              <Link to="/student/attendance" className="self-start text-sm font-semibold text-brand-sky hover:underline">Details and check-in</Link>
            </Panel>
          )}
          <Panel title="Notices">
            <NoticeList notices={data.notices} />
            <Link to="/student/notices" className="self-start text-sm font-semibold text-brand-sky hover:underline">All notices and materials</Link>
          </Panel>
        </div>
      </div>
    </div>
  );
}
