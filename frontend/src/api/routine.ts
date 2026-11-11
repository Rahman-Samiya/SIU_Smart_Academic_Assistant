import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

export interface Day { day: number; name: string; working: boolean }
export interface Slot { id: number; index: number; label: string; start: string; end: string; break_after: boolean }
export interface Issue { kind: string; severity: "error" | "warning"; message: string; entry_ids: number[]; offering_ids: number[] }
export interface Entry {
  id: number; offering_id: number; course_code: string; course_title: string; course_type: "theory" | "lab";
  section_id: number; section_label: string; teacher_id: number | null; teacher_name: string | null;
  room_id: number; room_code: string; day: number; start_slot_id: number; start_index: number; span: number;
  students: number; is_locked: boolean;
}
export type PlanStatus = "draft" | "approved" | "published" | "archived";
export interface RoutineStats {
  student_gaps?: number; gaps_per_section?: number; teacher_gaps?: number; max_daily_load?: number;
  overloaded_days?: number; preferred_hit_rate?: number | null; hall_classes?: number; last_slot_classes?: number;
  room_utilization?: number; meetings?: number; seconds?: number; solver_status?: string; run?: number;
  moved?: number; repaired_from?: number; reason?: string | null; edited?: boolean;
}
export interface RoutineSummary {
  id: number; semester_id: number; name: string; variant: string; status: PlanStatus; score: number | null;
  stats: RoutineStats; errors: number; warnings: number; generated_by: string | null; created_at: string; published_at: string | null;
}
export interface RoomBrief { id: number; code: string; room_type: string; capacity: number }
export interface RoutineDetail { routine: RoutineSummary; days: Day[]; slots: Slot[]; rooms: RoomBrief[]; entries: Entry[]; issues: Issue[] }
export interface RoutineSetup {
  semester_id: number | null; semester: string | null; days: Day[]; slots: Slot[]; offerings: number; unassigned: number;
  meetings: number; rooms: Record<string, number>; issues: Issue[];
}
export interface ClassException {
  id: number; entry_id: number; course_code: string; section_label: string; class_date: string;
  kind: "cancel" | "reschedule"; new_date: string | null; new_slot_id: number | null; new_room_code: string | null; reason: string | null;
}
export interface MyRoutine {
  semester: string | null; routine_id: number | null; routine_name: string | null; published_at: string | null;
  days: Day[]; slots: Slot[]; entries: Entry[]; exceptions: ClassException[]; today: string;
}
export type AvailabilityStatus = "preferred" | "available" | "unavailable";
export interface AvailabilityCell { day: number; slot_id: number; status: AvailabilityStatus }
export interface AvailabilityOut { semester: string | null; days: Day[]; slots: Slot[]; cells: AvailabilityCell[] }
export interface AvailabilitySaved { saved: number; clashes: Issue[]; repaired_routine_id: number | null; message: string }
export interface RescheduleOption { slot_id: number; slot_text: string; rooms: RoomBrief[] }
export interface ChangeRequest {
  id: number; teacher_id: number; teacher_name: string; routine_entry_id: number | null; class_text: string | null;
  requested_text: string | null; reason: string; status: "pending" | "approved" | "rejected"; review_note: string | null; created_at: string;
}
export interface NotificationItem { id: number; kind: string; title: string; body: string | null; link: string | null; is_read: boolean; created_at: string }

const get = <T,>(url: string, params?: object) => async () => (await api.get<T>(url, { params })).data;

export const useRoutineSetup = () => useQuery({ queryKey: ["admin", "routine-setup"], queryFn: get<RoutineSetup>("/admin/routine-setup") });
export const useRoutines = () => useQuery({ queryKey: ["admin", "routines"], queryFn: get<RoutineSummary[]>("/admin/routines") });
export const useRoutineDetail = (id: number) =>
  useQuery({ queryKey: ["admin", "routine", id], queryFn: get<RoutineDetail>(`/admin/routines/${id}`), placeholderData: keepPreviousData });
export const useChangeRequests = (scope: "admin" | "teacher", status?: string) =>
  useQuery({
    queryKey: [scope, "change-requests", status ?? ""],
    queryFn: get<ChangeRequest[]>(`/${scope}/change-requests`, status ? { status } : undefined),
  });
export const useMyRoutine = (role: "teacher" | "student") =>
  useQuery({ queryKey: [role, "routine"], queryFn: get<MyRoutine>(`/${role}/routine`) });
export const useAvailability = () => useQuery({ queryKey: ["teacher", "availability"], queryFn: get<AvailabilityOut>("/teacher/availability") });
export const useNotifications = () =>
  useQuery({
    queryKey: ["me", "notifications"],
    queryFn: get<{ unread: number; items: NotificationItem[] }>("/me/notifications"),
    refetchInterval: 60_000,
  });

/** Generic mutation that refreshes routine-related queries afterwards. */
export function useRoutineAction<TBody = void, TOut = unknown>(method: "post" | "patch" | "put" | "delete", url: (b: TBody) => string,
  opts: { timeout?: number; body?: (b: TBody) => unknown } = {}) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (b: TBody) => {
      const payload = opts.body ? opts.body(b) : b;
      const config = { timeout: opts.timeout };
      if (method === "delete") return (await api.delete<TOut>(url(b), config)).data;
      return (await api[method]<TOut>(url(b), payload, config)).data;
    },
    onSuccess: () => {
      for (const key of [["admin"], ["teacher"], ["student"], ["me"], ["dashboard"], ["questions"]]) void qc.invalidateQueries({ queryKey: key });
    },
  });
}

/** Download an authenticated file (PDF / .ics) using the name the server suggests. */
export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  const res = await api.get<Blob>(path, { responseType: "blob", timeout: 60_000 });
  const disposition = String(res.headers["content-disposition"] ?? "");
  const name = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const hhmm = (t: string) => t.slice(0, 5);
export const slotText = (s: Slot) => `${hhmm(s.start)}–${hhmm(s.end)}`;
