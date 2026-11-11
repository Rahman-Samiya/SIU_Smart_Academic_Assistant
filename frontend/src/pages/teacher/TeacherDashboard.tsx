import { BookOpen, Clock, MapPin, UserCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { isoDay, pct as percentText, useTeacherAttendanceCourses, useTeacherDay } from "@/api/engagement";
import { hhmm } from "@/api/routine";
import { useTeacherDashboard } from "@/api/dashboard";
import { Badge, EmptyState, ErrorState, NoticeList, PageHeader, Panel } from "@/components/ui";
import { greeting } from "@/lib/format";
import { DashboardSkeleton } from "@/pages/admin/AdminDashboard";
import { useAuth } from "@/store/auth";

export default function TeacherDashboard() {
  const user = useAuth((s) => s.user)!;
  const { data, isLoading, error, refetch } = useTeacherDashboard();
  const today = useTeacherDay(isoDay(new Date()));
  const attendance = useTeacherAttendanceCourses();
  const att = new Map((attendance.data ?? []).map((a) => [a.offering_id, a]));

  if (error) return <ErrorState error={error} onRetry={() => refetch()} />;
  if (isLoading || !data) return <DashboardSkeleton />;

  const load = data.total_weekly_slots;
  const pct = Math.min(100, Math.round((load / Math.max(1, data.max_weekly_slots)) * 100));
  const over = load > data.max_weekly_slots;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={`${user.teacher?.designation ?? "Teacher"} · ${user.teacher?.department_code ?? ""}`}
        title={`${greeting()}, ${user.full_name}`}
        description={user.full_name_bn ?? undefined}
        actions={data.semester && <Badge tone="green">{data.semester}</Badge>}
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.6fr_1fr]">
        <Panel title="My courses" meta={`${data.courses.length} sections`}>
          {data.courses.length === 0 ? (
            <EmptyState icon={<BookOpen size={28} />} title="No courses assigned yet">
              The academic office assigns courses each semester. They will appear here.
            </EmptyState>
          ) : (
            <div className="-mx-5 overflow-x-auto">
              <table className="w-full min-w-[600px] text-sm">
                <thead>
                  <tr className="border-b border-line text-left">
                    {["Course", "Section", "Students", "Slots / week", "Attendance"].map((h) => (
                      <th key={h} className="eyebrow px-5 pb-2 font-semibold">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {data.courses.map((c) => (
                    <tr key={c.offering_id}>
                      <td className="px-5 py-3">
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold">{c.course_code}</span>
                          {c.course_type === "lab" && <Badge tone="green">Lab</Badge>}
                        </div>
                        <div className="text-muted">{c.course_title}</div>
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 font-mono">{c.section}</td>
                      <td className="px-5 py-3 font-mono tabular-nums">{c.students}</td>
                      <td className="px-5 py-3 font-mono tabular-nums">{c.weekly_slots}</td>
                      <td className="px-5 py-3">
                        <Link to={`/teacher/attendance?tab=reports&offering=${c.offering_id}`} className="font-mono tabular-nums hover:underline">
                          {percentText(att.get(c.offering_id)?.average)}
                        </Link>
                        {!!att.get(c.offering_id)?.at_risk && <div className="text-xs font-semibold text-danger">{att.get(c.offering_id)!.at_risk} below minimum</div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <div className="flex flex-col gap-6">
          <Panel title="Today's classes" meta={today.data?.closed ?? (today.data ? `${today.data.meetings.filter((m) => m.kind !== "cancelled").length} today` : undefined)}>
            {!today.data ? null : today.data.meetings.length === 0 ? (
              <p className="text-sm text-muted">{today.data.closed ? `No classes: ${today.data.closed}.` : "No classes today."}</p>
            ) : (
              <ul className="flex flex-col divide-y divide-line">
                {today.data.meetings.map((m) => (
                  <li key={`${m.offering_id}-${m.slot_id}`} className={`flex items-center gap-3 py-2.5 first:pt-0 last:pb-0 ${m.kind === "cancelled" ? "opacity-50" : ""}`}>
                    <div className="min-w-0 flex-1">
                      <div className="font-mono font-semibold">{m.course_code} · {m.section}</div>
                      <div className="flex flex-wrap gap-x-3 text-xs text-muted">
                        <span className="inline-flex items-center gap-1"><Clock size={12} /> {hhmm(m.start)}–{hhmm(m.end)}</span>
                        {m.room_code && <span className="inline-flex items-center gap-1"><MapPin size={12} /> {m.room_code}</span>}
                        {m.kind === "cancelled" && <span>Cancelled</span>}
                      </div>
                    </div>
                    {m.kind !== "cancelled" && (
                      <Link to={m.session_id ? `/teacher/attendance?session=${m.session_id}` : "/teacher/attendance"}
                            className="inline-flex items-center gap-1 text-sm font-semibold text-brand-sky hover:underline">
                        <UserCheck size={14} /> {m.counts ? `${m.counts.present + m.counts.late}/${m.counts.total}` : "Attendance"}
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="Weekly teaching load" meta={`limit ${data.max_weekly_slots} slots`}>
            <div className="flex items-baseline gap-2">
              <span className="font-display text-4xl font-extrabold tabular-nums">{load}</span>
              <span className="text-muted">class slots per week</span>
            </div>
            <div className="h-2.5 overflow-hidden rounded-full bg-sunken" role="meter" aria-valuenow={load}
                 aria-valuemin={0} aria-valuemax={data.max_weekly_slots} aria-label="Weekly teaching load">
              <div className={`h-full rounded-full ${over ? "bg-danger" : "bg-brand-sky"}`} style={{ width: `${pct}%` }} />
            </div>
            <p className="text-sm text-muted">
              {over ? "Above your weekly limit. The routine generator will flag this." : "Labs count one slot for every hour they run."}
            </p>
          </Panel>
          <Panel title="Notices">
            <NoticeList notices={data.notices} />
          </Panel>
        </div>
      </div>
    </div>
  );
}
