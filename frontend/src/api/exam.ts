import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { PlanStatus } from "./routine";

export type ExamType = "ct" | "mid" | "final";
export const EXAM_TYPE_LABEL: Record<ExamType, string> = { ct: "Class test", mid: "Mid-term", final: "Final" };

export interface SlotTime { start: string; end: string }
export interface ExamRoomBrief { id: number; code: string; building: string; floor: number; seats: number; room_type: string }
export interface DayOff { day: string; title: string }
export interface ExamSetup {
  semester_id: number; semester: string;
  departments: { id: number; code: string; name: string; courses: number; students: number }[];
  defaults: { start_date: string; end_date: string; slot_times: SlotTime[]; weekly_off_days: number[]; min_gap_days: number; max_exams_per_day: number };
  rooms: ExamRoomBrief[]; total_seats: number; teachers: number; holidays: DayOff[]; pending_unavailable: number;
}
export interface ExamConfig {
  title: string; exam_type: ExamType; start_date: string; end_date: string; department_ids: number[];
  slot_times: SlotTime[]; weekly_off_days: number[]; min_gap_days: number; max_exams_per_day: number;
  allow_shared_rooms: boolean; seat_strategy: "roll" | "random"; include_labs: boolean;
}
export interface ExamIssue { kind: string; severity: "error" | "warning"; message: string; course_ids: number[]; slot_id: number | null }
export interface Group { label: string; size: number; course_ids: number[] }
export interface ExamCheck { issues: ExamIssue[]; courses: number; students: number; slots: number; exam_days: number; seats: number; teachers: number; groups: Group[] }
export interface ExamStats {
  run?: number; exams?: number; scheduled?: number; students?: number; exam_days?: number; period_days?: number;
  first_day?: string | null; last_day?: string | null; avg_gap_days?: number | null; min_gap_days?: number | null;
  tight_gaps?: number; core_prep_rate?: number | null; groups?: number; clash_pairs?: number; room_uses?: number;
  max_rooms_in_slot?: number; shared_rooms?: number; split_courses?: number; seat_fill?: number | null; duties?: number;
  duties_max?: number; duties_min?: number; invigilators_short?: number; seconds?: number; solver_status?: string;
  edited?: boolean; repaired?: boolean; moved?: number;
}
export interface ExamSummary {
  id: number; semester_id: number; title: string; exam_type: ExamType; variant: string; status: PlanStatus;
  start_date: string; end_date: string; min_gap_days: number; max_exams_per_day: number; allow_shared_rooms: boolean;
  seat_strategy: "roll" | "random"; departments: string[]; score: number | null; stats: ExamStats; errors: number;
  warnings: number; generated_by: string | null; created_at: string; published_at: string | null;
}
export interface ExamSlot { id: number; index: number; day: string; start: string; end: string }
export interface RoomAlloc { room_id: number; room_code: string; seats: number }
export interface ExamEntry {
  id: number; course_id: number; course_code: string; course_title: string; batches: string[]; department_id: number;
  students: number; is_core: boolean; is_locked: boolean; slot_id: number | null; rooms: RoomAlloc[];
}
export interface Duty { id: number; slot_id: number; room_id: number; room_code: string; teacher_id: number; teacher_name: string; role: "chief" | "assistant" }
export interface TeacherLoad { id: number; name: string; duties: number; unavailable: string[] }
export interface ClashPair { a: number; b: number; students: number }
export interface ExamDetail {
  schedule: ExamSummary; slots: ExamSlot[]; days_off: DayOff[]; entries: ExamEntry[]; rooms: ExamRoomBrief[];
  duties: Duty[]; teachers: TeacherLoad[]; clashes: ClashPair[]; groups: Group[]; issues: ExamIssue[];
}
export interface Seat { row: number; col: number; seat_no: string; course_code: string; student_id: number | null; student_no: string | null; name: string | null; mine: boolean }
export interface SeatMap {
  schedule_id: number; slot: ExamSlot; room: ExamRoomBrief; rows: number; cols: number; seats: Seat[];
  door_list: { course_code: string; course_title: string; count: number; first: string; last: string }[]; invigilators: string[];
}
export interface Unavailable {
  id: number; teacher_id: number; teacher_name: string; day: string; reason: string | null;
  status: "pending" | "approved" | "rejected"; affected_duties: number; created_at: string;
}
export interface MyDuty {
  id: number; schedule_id: number; schedule_title: string; schedule_status: PlanStatus; day: string; start: string; end: string;
  room_code: string; building: string; floor: number; role: "chief" | "assistant"; courses: string[]; students: number; co_invigilators: string[];
}
export interface MyExam {
  entry_id: number; slot_id: number; room_id: number | null; course_code: string; course_title: string; day: string;
  start: string; end: string; room_code: string | null; building: string | null; floor: number | null; seat_no: string | null;
}
export interface MyExamSchedule {
  id: number; title: string; exam_type: ExamType; start_date: string; end_date: string; published_at: string | null;
  admit_card_serial: string | null; exams: MyExam[];
}
export interface AdmitCheck {
  valid: boolean; serial: string; student_name: string | null; student_no: string | null; section: string | null;
  exam_title: string | null; semester: string | null; issued_at: string | null; status: string | null;
}

const get = <T,>(url: string, params?: object) => async () => (await api.get<T>(url, { params })).data;

export const useExamSetup = () => useQuery({ queryKey: ["admin", "exam-setup"], queryFn: get<ExamSetup>("/admin/exam-setup") });
export const useExamSchedules = () => useQuery({ queryKey: ["admin", "exam-routines"], queryFn: get<ExamSummary[]>("/admin/exam-routines") });
export const useExamDetail = (id: number | null) =>
  useQuery({ queryKey: ["admin", "exam-routine", id], queryFn: get<ExamDetail>(`/admin/exam-routines/${id}`), enabled: id !== null, placeholderData: keepPreviousData });
export const useSeatMap = (scope: "admin" | "student", scheduleId: number | null, slotId: number | null, roomId: number | null) =>
  useQuery({
    queryKey: [scope, "seat-map", scheduleId, slotId, roomId],
    queryFn: get<SeatMap>(scope === "admin" ? `/admin/exam-routines/${scheduleId}/seats` : `/student/exams/${scheduleId}/seat-map`, { slot_id: slotId, room_id: roomId }),
    enabled: scheduleId !== null && slotId !== null && roomId !== null,
  });
export const useUnavailableRequests = (status?: string) =>
  useQuery({ queryKey: ["admin", "unavailable", status ?? ""], queryFn: get<Unavailable[]>("/admin/unavailable-dates", status ? { status } : undefined) });
export const useMyDuties = () =>
  useQuery({ queryKey: ["teacher", "exam-duties"], queryFn: get<{ duties: MyDuty[]; unavailable: Unavailable[]; today: string }>("/teacher/exam-duties") });
export const useMyExams = () =>
  useQuery({ queryKey: ["student", "exams"], queryFn: get<{ schedules: MyExamSchedule[]; today: string }>("/student/exams") });

/** Course colours by batch: the same batch gets the same tone everywhere. */
const TONES = [
  "border-brand-sky/50 bg-soft-sky",
  "border-brand-green/50 bg-soft-green",
  "border-brand-sun/60 bg-soft-sun",
  "border-brand-navy/30 bg-sunken",
];
export function batchTone(batches: string[], all: string[]): string {
  const i = all.indexOf(batches[0] ?? "");
  return TONES[(i < 0 ? 0 : i) % TONES.length];
}

/** "Tue 1 Dec" from an ISO date, without time-zone drift. */
export function dayLabel(iso: string, opts: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short" }): string {
  return new Intl.DateTimeFormat("en-GB", { ...opts, timeZone: "UTC" }).format(new Date(`${iso}T00:00:00Z`));
}
export const daysBetween = (a: string, b: string) => Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86_400_000);
