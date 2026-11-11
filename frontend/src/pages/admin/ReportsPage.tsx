import { BarChart3, Download } from "lucide-react";
import { useState } from "react";
import { pct, useReports, type Reports } from "@/api/engagement";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton, StatTile } from "@/components/ui";
import { Button } from "@/components/ui/overlay";
import { DataTable, Tabs } from "@/components/ui/table";
import { PercentBar } from "@/pages/teacher/AttendancePage";

/** Save rows as a CSV file (opens in Excel, Bangla names included). */
function saveCsv(name: string, header: string[], rows: (string | number | null)[][]) {
  const cell = (v: string | number | null) => {
    const s = v === null ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const text = "﻿" + [header, ...rows].map((r) => r.map(cell).join(",")).join("\n");
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Bar({ value, max, over }: { value: number; max: number; over?: boolean }) {
  return (
    <div className="h-1.5 w-full min-w-[80px] rounded-full bg-sunken" aria-hidden>
      <div className={`h-full rounded-full ${over ? "bg-danger" : "bg-brand-sky"}`} style={{ width: `${Math.min(100, (value / Math.max(1, max)) * 100)}%` }} />
    </div>
  );
}

export default function ReportsPage() {
  const q = useReports();
  const r = q.data;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Insights" title="Reports"
                  description={r?.semester ? `${r.semester}: attendance, room use and teacher workload, from the published routines and the attendance teachers take.` : undefined} />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !r ? <Skeleton className="h-96" /> : !r.semester ? (
        <EmptyState icon={<BarChart3 size={28} />} title="No current semester" />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <StatTile label="Average attendance" value={pct(r.average_attendance)} hint={`Minimum ${r.threshold}%`} />
            <StatTile label="Students below minimum" value={r.students_at_risk} hint="in at least one course" />
            <StatTile label="Class routine" value={r.routine_name ? "Published" : "—"} hint={r.routine_name ?? "Not published yet"} />
            <StatTile label="Exam routines" value={r.exam_schedules.length} hint={r.exam_schedules.join(", ") || "None published"} />
          </div>
          <Tabs tabs={[{ key: "attendance", label: "Attendance" }, { key: "rooms", label: "Room use" }, { key: "teachers", label: "Teacher workload" }]}>
            {(t) => (t === "attendance" ? <AttendanceTable r={r} /> : t === "rooms" ? <RoomsTable r={r} /> : <TeachersTable r={r} />)}
          </Tabs>
        </>
      )}
    </div>
  );
}

function AttendanceTable({ r }: { r: Reports }) {
  const [onlyRisk, setOnlyRisk] = useState(false);
  const rows = onlyRisk ? r.attendance.filter((x) => x.at_risk > 0) : r.attendance;
  return (
    <Panel title="Attendance by course section" meta="lowest first">
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={onlyRisk} onChange={(e) => setOnlyRisk(e.target.checked)} /> Only sections with students below the minimum</label>
        <Button variant="secondary" size="sm" className="ml-auto" onClick={() => saveCsv("attendance-by-section.csv",
          ["Course", "Section", "Teacher", "Students", "Classes taken", "Average %", "Below minimum"],
          r.attendance.map((x) => [x.course_code, x.section, x.teacher, x.students, x.sessions, x.average, x.at_risk]))}>
          <Download size={15} /> CSV
        </Button>
      </div>
      <DataTable rows={rows} rowKey={(x) => x.offering_id} minWidth={680}
                 empty={<p className="text-sm text-muted">No attendance taken yet.</p>}
                 columns={[
                   { key: "c", header: "Course", render: (x) => <span className="font-mono font-semibold">{x.course_code}</span> },
                   { key: "s", header: "Section", render: (x) => x.section },
                   { key: "t", header: "Teacher", render: (x) => x.teacher ?? <span className="text-muted">Not assigned</span> },
                   { key: "n", header: "Classes", render: (x) => <span className="font-mono">{x.sessions}</span>, className: "text-right", headerClassName: "text-right" },
                   { key: "a", header: "Average", render: (x) => (x.sessions ? <PercentBar value={x.average} threshold={r.threshold} /> : <span className="text-sm text-muted">Not taken yet</span>) },
                   { key: "r", header: "Below minimum", render: (x) => (x.at_risk ? <Badge tone="danger">{x.at_risk} of {x.students}</Badge> : <span className="text-muted">—</span>) },
                 ]} />
    </Panel>
  );
}

function RoomsTable({ r }: { r: Reports }) {
  if (!r.routine_name) return <EmptyState icon={<BarChart3 size={28} />} title="No published class routine">Room use is measured on the published routine.</EmptyState>;
  return (
    <Panel title="Room use in the weekly routine" meta={`${r.rooms[0]?.total_slots ?? 0} class slots a week`}>
      <div className="flex justify-end">
        <Button variant="secondary" size="sm" onClick={() => saveCsv("room-use.csv", ["Room", "Building", "Type", "Capacity", "Slots used", "Slots a week", "Use %"],
          r.rooms.map((x) => [x.code, x.building, x.room_type, x.capacity, x.used_slots, x.total_slots, x.percent]))}>
          <Download size={15} /> CSV
        </Button>
      </div>
      <DataTable rows={r.rooms} rowKey={(x) => x.room_id} minWidth={600} empty={<p className="text-sm text-muted">No rooms.</p>}
                 columns={[
                   { key: "c", header: "Room", render: (x) => <span className="font-mono font-semibold">{x.code}</span> },
                   { key: "b", header: "Building", render: (x) => <span className="text-muted">{x.building}</span> },
                   { key: "t", header: "Type", render: (x) => <Badge tone={x.room_type === "lab" ? "green" : x.room_type === "hall" ? "sun" : "neutral"}>{x.room_type}</Badge> },
                   { key: "cap", header: "Seats", render: (x) => <span className="font-mono">{x.capacity}</span>, className: "text-right", headerClassName: "text-right" },
                   { key: "u", header: "Booked", render: (x) => (
                     <div className="flex items-center gap-2"><Bar value={x.percent} max={100} />
                       <span className="w-20 text-right font-mono text-sm tabular-nums">{x.percent}% <span className="text-xs text-muted">({x.used_slots})</span></span></div>
                   ) },
                 ]} />
    </Panel>
  );
}

function TeachersTable({ r }: { r: Reports }) {
  return (
    <Panel title="Teacher workload" meta="weekly class slots and exam duties">
      <div className="flex justify-end">
        <Button variant="secondary" size="sm" onClick={() => saveCsv("teacher-workload.csv",
          ["Teacher", "Department", "Course sections", "Weekly slots", "Max weekly slots", "Invigilation duties", "Attendance taken"],
          r.teachers.map((x) => [x.name, x.department, x.courses, x.weekly_slots, x.max_weekly_slots, x.duties, x.attendance_sessions]))}>
          <Download size={15} /> CSV
        </Button>
      </div>
      <DataTable rows={r.teachers} rowKey={(x) => x.teacher_id} minWidth={680} empty={<p className="text-sm text-muted">No teachers.</p>}
                 columns={[
                   { key: "n", header: "Teacher", render: (x) => <div><div className="font-semibold">{x.name}</div><div className="font-mono text-xs text-muted">{x.department}</div></div> },
                   { key: "c", header: "Sections", render: (x) => <span className="font-mono">{x.courses}</span>, className: "text-right", headerClassName: "text-right" },
                   { key: "w", header: "Weekly slots", render: (x) => (
                     <div className="flex items-center gap-2"><Bar value={x.weekly_slots} max={x.max_weekly_slots} over={x.weekly_slots > x.max_weekly_slots} />
                       <span className="w-14 text-right font-mono text-sm tabular-nums">{x.weekly_slots}/{x.max_weekly_slots}</span></div>
                   ) },
                   { key: "d", header: "Exam duties", render: (x) => <span className="font-mono">{x.duties}</span>, className: "text-right", headerClassName: "text-right" },
                   { key: "a", header: "Attendance taken", render: (x) => <span className="font-mono">{x.attendance_sessions}</span>, className: "text-right", headerClassName: "text-right" },
                 ]} />
    </Panel>
  );
}
