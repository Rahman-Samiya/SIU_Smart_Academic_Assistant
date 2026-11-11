import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import type { AttendanceStatusTone, Notice } from "./types";

/* ------------------------------------------------------------- Attendance --- */

export type Mark = "present" | "late" | "absent";
export interface Counts { present: number; late: number; absent: number; unmarked: number; total: number }
export interface ClassMeeting {
  offering_id: number; course_code: string; course_title: string; course_type: "theory" | "lab"; section: string;
  slot_id: number; start: string; end: string; room_code: string | null;
  kind: "routine" | "makeup" | "extra" | "cancelled"; note: string | null;
  session_id: number | null; counts: Counts | null; qr_open: boolean;
}
export interface OfferingBrief { offering_id: number; course_code: string; course_title: string; section: string; students: number }
export interface SlotBrief { id: number; label: string; start: string; end: string }
export interface TeacherDay {
  day: string; today: string; closed: string | null; semester: string | null;
  meetings: ClassMeeting[]; offerings: OfferingBrief[]; slots: SlotBrief[];
}
export interface RosterRow {
  student_id: number; student_no: string; roll_no: number; name: string; section: string;
  status: Mark | null; source: "qr" | "manual" | null; marked_at: string | null; percent: number | null; enroll_type: string;
}
export interface SessionDetail {
  id: number; offering_id: number; course_code: string; course_title: string; section: string; class_date: string;
  slot_id: number | null; slot_text: string; method: "manual" | "qr"; qr_open: boolean; qr_ends_at: string | null;
  taken_by: string | null; counts: Counts; threshold: number; students: RosterRow[]; editable: boolean;
}
export interface QrState {
  session_id: number; open: boolean; code: string | null; url: string | null; svg: string | null; step_seconds: number;
  refresh_in: number; ends_at: string | null; counts: Counts; recent: string[];
}
export interface CheckInResult {
  course_code: string; course_title: string; class_date: string; slot_text: string; status: Mark; already: boolean; message: string;
}
export interface TeacherCourseAttendance {
  offering_id: number; course_code: string; course_title: string; section: string; students: number; sessions: number;
  average: number | null; at_risk: number;
}
export interface OfferingReport {
  offering_id: number; course_code: string; course_title: string; section: string; threshold: number; average: number | null;
  sessions: { id: number; class_date: string; slot_text: string; method: string; counts: Counts }[];
  students: { student_id: number; student_no: string; roll_no: number; name: string; section: string; present: number;
    late: number; absent: number; percent: number | null; status: AttendanceStatusTone }[];
}
export interface MyCourseAttendance {
  offering_id: number; course_code: string; course_title: string; course_type: string; teacher: string | null;
  held: number; present: number; late: number; absent: number; percent: number | null; status: AttendanceStatusTone;
  remaining: number; can_miss: number | null;
  records: { class_date: string; slot_text: string; status: Mark; source: string }[];
}
export interface MyAttendance {
  semester: string | null; threshold: number; semester_end: string | null; courses: MyCourseAttendance[]; open_checkins: string[];
}

const get = <T,>(url: string, params?: object) => async () => (await api.get<T>(url, { params })).data;

export const useTeacherDay = (day: string) =>
  useQuery({ queryKey: ["teacher", "attendance", "day", day], queryFn: get<TeacherDay>("/teacher/attendance/day", { day }),
    placeholderData: keepPreviousData });
export const useSession = (id: number | null) =>
  useQuery({ queryKey: ["teacher", "attendance", "session", id], queryFn: get<SessionDetail>(`/teacher/attendance/sessions/${id}`),
    enabled: id !== null });
export const useQr = (id: number | null, live: boolean) =>
  useQuery({ queryKey: ["teacher", "attendance", "qr", id], queryFn: get<QrState>(`/teacher/attendance/sessions/${id}/qr`),
    enabled: id !== null && live, refetchInterval: live ? 2500 : false });
export const useTeacherAttendanceCourses = () =>
  useQuery({ queryKey: ["teacher", "attendance", "courses"], queryFn: get<TeacherCourseAttendance[]>("/teacher/attendance/courses") });
export const useOfferingReport = (offeringId: number | null) =>
  useQuery({ queryKey: ["teacher", "attendance", "report", offeringId],
    queryFn: get<OfferingReport>("/teacher/attendance/report", { offering_id: offeringId }), enabled: offeringId !== null });
export const useMyAttendance = () =>
  useQuery({ queryKey: ["student", "attendance"], queryFn: get<MyAttendance>("/student/attendance"), refetchInterval: 30_000 });

/* ---------------------------------------------------------------- Notices --- */

export type NoticeTarget = Notice["target_type"];
export interface AudienceOption { target_type: NoticeTarget; target_id: number | null; label: string; people: number }
export interface NoticePage { items: Notice[]; total: number; page: number; page_size: number }
export interface MaterialItem {
  id: number; offering_id: number; course_code: string; course_title: string; section: string; title: string;
  description: string | null; file_name: string | null; file_size: number | null; link: string | null;
  uploaded_by: string | null; created_at: string; can_delete: boolean;
}

export const useNoticeFeed = (q: string, page: number) =>
  useQuery({ queryKey: ["notices", "feed", q, page], queryFn: get<NoticePage>("/notices", { q: q || undefined, page, page_size: 15 }),
    placeholderData: keepPreviousData });
export const useManagedNotices = (state: string) =>
  useQuery({ queryKey: ["notices", "manage", state], queryFn: get<Notice[]>("/notices/manage", { state: state || undefined }) });
export const useAudiences = () => useQuery({ queryKey: ["notices", "audiences"], queryFn: get<AudienceOption[]>("/notices/audiences") });
export const useMaterials = (offeringId?: number | null) =>
  useQuery({ queryKey: ["materials", offeringId ?? "all"], queryFn: get<MaterialItem[]>("/materials", { offering_id: offeringId ?? undefined }) });

/* ---------------------------------------------------------------- Planner --- */

export type TaskKind = "study" | "practice" | "revise" | "paper" | "exam" | "check";
export interface PlanTask {
  id: string; course_code: string | null; title: string; detail: string | null; minutes: number; kind: TaskKind;
  topic: string | null; link: string | null; done: boolean;
}
export interface PlanDay { date: string; rest: boolean; exams: string[]; tasks: PlanTask[] }
export interface PlanExam {
  course_id: number; course_code: string; course_title: string; day: string; start: string | null; room: string | null; seat: string | null;
}
export interface StudyPlan {
  id: number; created_at: string; source: "routine" | "custom"; exam_schedule_id: number | null; title: string;
  hours_per_day: number; rest_days: number[]; exams: PlanExam[]; days: PlanDay[]; warnings: string[];
  total_tasks: number; done_tasks: number; stale: boolean;
}
export interface PlannerOverview {
  today: string; plan: StudyPlan | null; schedule_id: number | null; schedule_title: string | null; upcoming: PlanExam[];
  courses: { course_id: number; course_code: string; course_title: string; weak_topics: string[] }[];
}
export const usePlanner = () => useQuery({ queryKey: ["student", "planner"], queryFn: get<PlannerOverview>("/student/planner") });

/* ---------------------------------------------------------------- Reports --- */

export interface Reports {
  semester: string | null; routine_name: string | null; exam_schedules: string[]; threshold: number;
  rooms: { room_id: number; code: string; building: string; room_type: string; capacity: number; used_slots: number; total_slots: number; percent: number }[];
  teachers: { teacher_id: number; name: string; department: string; courses: number; weekly_slots: number; max_weekly_slots: number; duties: number; attendance_sessions: number }[];
  attendance: { offering_id: number; course_code: string; section: string; teacher: string | null; students: number; sessions: number; average: number | null; at_risk: number }[];
  average_attendance: number | null; students_at_risk: number;
}
export const useReports = () => useQuery({ queryKey: ["admin", "reports"], queryFn: get<Reports>("/admin/reports") });

/* ------------------------------------------------------------ Preferences --- */

export interface Preferences { email: string; email_notifications: boolean; email_available: boolean }
export const usePreferences = (enabled: boolean) =>
  useQuery({ queryKey: ["me", "preferences"], queryFn: get<Preferences>("/me/preferences"), enabled });

/* ---------------------------------------------------------------- Helpers --- */

/** Mutation that refreshes everything this step touches afterwards. */
export function useAction<TBody = void, TOut = unknown>(method: "post" | "put" | "patch" | "delete", url: (b: TBody) => string,
  opts: { body?: (b: TBody) => unknown; refresh?: string[][] } = {}) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (b: TBody) => {
      if (method === "delete") return (await api.delete<TOut>(url(b))).data;
      return (await api[method]<TOut>(url(b), opts.body ? opts.body(b) : b)).data;
    },
    onSuccess: () => {
      for (const key of opts.refresh ?? [["teacher"], ["student"], ["notices"], ["materials"], ["dashboard"], ["me"], ["admin"]]) {
        void qc.invalidateQueries({ queryKey: key });
      }
    },
  });
}

export const pct = (n: number | null | undefined) => (n === null || n === undefined ? "—" : `${Math.round(n)}%`);
export const STATUS_TONE: Record<AttendanceStatusTone, "green" | "sun" | "danger" | "neutral"> = {
  ok: "green", warning: "sun", low: "danger", none: "neutral",
};
export const STATUS_LABEL: Record<AttendanceStatusTone, string> = {
  ok: "On track", warning: "Close to the minimum", low: "Below the minimum", none: "No classes yet",
};
export const minutesText = (m: number) => {
  const h = Math.floor(m / 60), r = m % 60;
  return h && r ? `${h} h ${r} min` : h ? `${h} h` : `${r} min`;
};
/** "2026-11-07" in local time, for date inputs. */
export const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const dayText = (iso: string, opts: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short" }) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", opts);
export const fileSize = (b: number | null) => (b === null ? "" : b < 1024 * 1024 ? `${Math.max(1, Math.round(b / 1024))} KB` : `${(b / 1024 / 1024).toFixed(1)} MB`);
