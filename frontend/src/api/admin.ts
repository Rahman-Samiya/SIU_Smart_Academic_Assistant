import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

/* ------------------------------------------------------------------ Types --- */

export interface Page<T> { items: T[]; total: number; page: number; page_size: number }

export interface Department { id: number; code: string; name: string; name_bn: string | null; batches: number; courses: number; teachers: number }
export interface SectionBrief { id: number; name: string; students: number }
export interface Batch { id: number; department_id: number; department_code: string; code: string; intake_year: number; sections: SectionBrief[]; students: number }
export interface Section { id: number; batch_id: number; batch_code: string; department_code: string; name: string; label: string; students: number }
export type CourseType = "theory" | "lab";
export interface Course {
  id: number; department_id: number; department_code: string; code: string; title: string; credit: number;
  course_type: CourseType; weekly_classes: number; lab_slot_span: number; is_core: boolean; offerings: number;
}
export type RoomType = "classroom" | "lab" | "hall";
export interface Room {
  id: number; code: string; building: string; floor: number; capacity: number; exam_capacity: number;
  room_type: RoomType; department_id: number | null; department_code: string | null; is_active: boolean;
}
export interface Semester { id: number; name: string; start_date: string; end_date: string; is_current: boolean; offerings: number }
export interface Teacher {
  id: number; email: string; full_name: string; full_name_bn: string | null; phone: string | null; is_active: boolean;
  last_login_at: string | null; department_id: number; department_code: string; employee_code: string;
  designation: string; aliases: string[]; max_weekly_slots: number; weekly_slots: number; sections: number;
}
export interface Student {
  id: number; email: string; full_name: string; full_name_bn: string | null; phone: string | null; is_active: boolean;
  last_login_at: string | null; student_no: string; roll_no: number; section_id: number; section_label: string;
  batch_id: number; department_code: string; is_irregular: boolean; courses: number;
}
export interface Offering {
  id: number; semester_id: number;
  course: { id: number; code: string; title: string; course_type: CourseType; credit: number; weekly_classes: number; lab_slot_span: number };
  section_id: number; section_label: string; batch_id: number;
  teacher: { id: number; full_name: string; employee_code: string } | null;
  weekly_slots: number; enrolled: number; retakes: number;
}
export interface TeacherLoad { teacher_id: number; full_name: string; department_code: string; weekly_slots: number; max_weekly_slots: number; sections: number }
export type EnrollType = "regular" | "retake" | "improvement";
export interface EnrollmentRow { id: number; student_id: number; student_no: string; full_name: string; section_label: string; enroll_type: EnrollType }
export type ImportKind = "students" | "teachers" | "courses" | "rooms";
export interface ImportResult {
  kind: ImportKind; dry_run: boolean; total_rows: number; created: number; updated: number;
  errors: { row: number; message: string }[]; committed: boolean;
}
export interface AuditEntry {
  id: number; created_at: string; actor_id: number | null; actor_name: string | null; action: string;
  entity_type: string; entity_id: number | null; summary: string | null;
  before: Record<string, unknown> | null; after: Record<string, unknown> | null; ip: string | null;
}

/* ------------------------------------------------------------------ Hooks --- */

type Params = Record<string, string | number | boolean | null | undefined>;

/** Drop empty filter values so they aren't sent as "?x=". */
export function cleanParams(params: Params): Params {
  return Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v !== null && v !== undefined));
}

export function useAdminList<T>(resource: string, params: Params = {}, enabled = true) {
  return useQuery({
    queryKey: ["admin", resource, params],
    queryFn: async () => (await api.get<Page<T>>(`/admin/${resource}`, { params: cleanParams(params) })).data,
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** Every row of a small lookup table (departments, sections, ...), for dropdowns. */
export const useLookup = <T,>(resource: string, params: Params = {}) => {
  const q = useAdminList<T>(resource, { page_size: 200, ...params });
  return { ...q, rows: q.data?.items ?? [] };
};

function useInvalidateAdmin() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["admin"] });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
}

/** Create (POST) or update (PATCH) a row. */
export function useAdminSave<T>(resource: string) {
  const invalidate = useInvalidateAdmin();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: number; body: Record<string, unknown> }) =>
      (id ? await api.patch<T>(`/admin/${resource}/${id}`, body) : await api.post<T>(`/admin/${resource}`, body)).data,
    onSuccess: invalidate,
  });
}

export function useAdminDelete(resource: string) {
  const invalidate = useInvalidateAdmin();
  return useMutation({
    mutationFn: async (id: number) => { await api.delete(`/admin/${resource}/${id}`); },
    onSuccess: invalidate,
  });
}

/** POST to any admin path (generate offerings, reset password, enroll, ...). */
export function useAdminAction<TBody, TOut = unknown>(path: string | ((b: TBody) => string), method: "post" | "patch" | "delete" = "post") {
  const invalidate = useInvalidateAdmin();
  return useMutation({
    mutationFn: async (body: TBody) => {
      let url = path as string;
      let payload: unknown = body;
      if (typeof path === "function") {
        url = path(body);
        // The id only builds the URL; the API rejects unknown body fields.
        const { id: _id, ...rest } = body as Record<string, unknown>;
        payload = rest;
      }
      if (method === "delete") return (await api.delete<TOut>(url)).data;
      return (await api[method]<TOut>(url, payload)).data;
    },
    onSuccess: invalidate,
  });
}

export const useOfferings = (params: Params, enabled = true) =>
  useQuery({
    queryKey: ["admin", "offerings", params],
    queryFn: async () => (await api.get<Offering[]>("/admin/offerings", { params: cleanParams(params) })).data,
    placeholderData: keepPreviousData,
    enabled,
  });

export const useTeacherLoad = (params: Params, enabled = true) =>
  useQuery({
    queryKey: ["admin", "teacher-load", params],
    queryFn: async () => (await api.get<TeacherLoad[]>("/admin/teacher-load", { params: cleanParams(params) })).data,
    enabled,
  });

export const useEnrollments = (offeringId: number | null) =>
  useQuery({
    queryKey: ["admin", "enrollments", offeringId],
    queryFn: async () => (await api.get<EnrollmentRow[]>(`/admin/offerings/${offeringId}/enrollments`)).data,
    enabled: offeringId !== null,
  });

export const useAuditFacets = () =>
  useQuery({
    queryKey: ["admin", "audit-facets"],
    queryFn: async () => (await api.get<{ entity_types: string[]; actions: string[] }>("/admin/audit-logs/facets")).data,
  });

/* --------------------------------------------------------------- Import --- */

export async function runImport(kind: ImportKind, file: File, dryRun: boolean): Promise<ImportResult> {
  const form = new FormData();
  form.append("file", file);
  const { data } = await api.post<ImportResult>(`/admin/import/${kind}`, form, {
    params: { dry_run: dryRun },
    timeout: 5 * 60_000, // large files hash many passwords
  });
  return data;
}

/** Download a CSV template (the request needs the auth header, so no plain link). */
export async function downloadTemplate(kind: ImportKind): Promise<void> {
  const { data } = await api.get<Blob>(`/admin/import/${kind}/template`, { responseType: "blob" });
  const url = URL.createObjectURL(data);
  const a = document.createElement("a");
  a.href = url;
  a.download = `siu-${kind}-template.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
