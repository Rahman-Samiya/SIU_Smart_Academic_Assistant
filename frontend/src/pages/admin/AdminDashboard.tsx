import { Link } from "react-router-dom";
import { CheckCircle2, Circle } from "lucide-react";
import { useAdminDashboard } from "@/api/dashboard";
import { Badge, ErrorState, NoticeList, PageHeader, Panel, Skeleton, StatTile } from "@/components/ui";

export default function AdminDashboard() {
  const { data, isLoading, error, refetch } = useAdminDashboard();

  if (error) return <ErrorState error={error} onRetry={() => refetch()} />;
  if (isLoading || !data) return <DashboardSkeleton />;

  const assigned = data.offerings - data.unassigned_offerings;
  const checklist = [
    { done: data.offerings > 0 && data.unassigned_offerings === 0,
      label: "Courses assigned to teachers", detail: `${assigned} of ${data.offerings} course sections` },
    { done: data.routines_published > 0, label: "Class routine published",
      detail: data.routines_published ? "Published" : "Not yet: Scheduling → Class routine" },
    { done: data.exam_schedules_published > 0, label: "Exam routine published",
      detail: data.exam_schedules_published ? "Published" : "Not yet: Scheduling → Exam routine" },
    { done: data.questions_pending === 0, label: "Question uploads reviewed",
      detail: data.questions_pending ? `${data.questions_pending} waiting` : `${data.questions_approved} approved, none waiting` },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Academic office"
        title="Dashboard"
        description="The current semester at a glance."
        actions={data.semester && <Badge tone="green">{data.semester}</Badge>}
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatTile label="Students" value={data.students} hint={`${data.batches} batches · ${data.sections} sections`} />
        <StatTile label="Teachers" value={data.teachers} hint={`${data.departments} departments`} />
        <StatTile label="Courses" value={data.courses} hint={`${data.lab_courses} labs`} />
        <StatTile label="Rooms" value={data.rooms} hint="Classrooms, halls and labs" />
      </div>

      {data.average_attendance !== null && (
        <Link to="/admin/reports" className="card flex flex-wrap items-center gap-x-8 gap-y-2 px-5 py-4 hover:border-brand-sky/60">
          <span className="eyebrow">Attendance this semester</span>
          <span><b className="font-display text-2xl font-extrabold tabular-nums">{Math.round(data.average_attendance)}%</b> <span className="text-muted">average</span></span>
          <span><b className={`font-display text-2xl font-extrabold tabular-nums ${data.students_below_minimum ? "text-danger" : ""}`}>{data.students_below_minimum}</b> <span className="text-muted">students below {data.attendance_threshold}% in a course</span></span>
          <span className="ml-auto text-sm font-semibold text-brand-sky">Reports</span>
        </Link>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.2fr_1fr]">
        <Panel title="Semester setup" meta={`${checklist.filter((c) => c.done).length}/${checklist.length} done`}>
          <ul className="flex flex-col divide-y divide-line">
            {checklist.map((c) => (
              <li key={c.label} className="flex items-start gap-3 py-3 first:pt-0 last:pb-0">
                {c.done
                  ? <CheckCircle2 size={20} className="mt-0.5 shrink-0 text-brand-green" aria-label="Done" />
                  : <Circle size={20} className="mt-0.5 shrink-0 text-line" aria-label="Not done" />}
                <div>
                  <div className="font-semibold">{c.label}</div>
                  <div className="text-sm text-muted">{c.detail}</div>
                </div>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Latest notices" meta={`${data.notices.length} shown`}>
          <NoticeList notices={data.notices} />
        </Panel>
      </div>
    </div>
  );
}

export function DashboardSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy="true">
      <Skeleton className="h-14 w-72" />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-28" />)}
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Skeleton className="h-64" />
        <Skeleton className="h-64" />
      </div>
    </div>
  );
}
