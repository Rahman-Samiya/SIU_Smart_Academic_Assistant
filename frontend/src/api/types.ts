// Types mirror the FastAPI schemas in backend/app/schemas.

export type Role = "admin" | "teacher" | "student";

export interface TeacherInfo {
  employee_code: string;
  designation: string;
  department_code: string;
  department_name: string;
}

export interface StudentInfo {
  student_no: string;
  roll_no: number;
  section: string;
  batch: string;
  department_code: string;
  department_name: string;
  is_irregular: boolean;
}

export interface Me {
  id: number;
  email: string;
  full_name: string;
  full_name_bn: string | null;
  role: Role;
  teacher: TeacherInfo | null;
  student: StudentInfo | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: Me;
}

export interface Notice {
  id: number;
  title: string;
  body: string;
  target_type: "all" | "department" | "batch" | "section" | "offering";
  is_pinned: boolean;
  published_at: string | null;
  target_id?: number | null;
  target_label?: string | null;
  author?: string | null;
  expires_at?: string | null;
  state?: "draft" | "scheduled" | "live" | "expired";
  can_edit?: boolean;
}

export interface AdminSummary {
  semester: string | null;
  students: number;
  teachers: number;
  departments: number;
  batches: number;
  sections: number;
  courses: number;
  lab_courses: number;
  rooms: number;
  offerings: number;
  unassigned_offerings: number;
  questions_approved: number;
  questions_pending: number;
  routines_published: number;
  exam_schedules_published: number;
  notices: Notice[];
  average_attendance: number | null;
  students_below_minimum: number;
  attendance_threshold: number;
}

export interface TeacherCourse {
  offering_id: number;
  course_code: string;
  course_title: string;
  course_type: "theory" | "lab";
  credit: number;
  section: string;
  students: number;
  weekly_slots: number;
}

export interface TeacherDashboard {
  semester: string | null;
  courses: TeacherCourse[];
  total_weekly_slots: number;
  max_weekly_slots: number;
  notices: Notice[];
}

export interface StudentCourse {
  course_code: string;
  course_title: string;
  course_type: "theory" | "lab";
  credit: number;
  section: string;
  teacher: string | null;
  enroll_type: "regular" | "retake" | "improvement";
}

export type AttendanceStatusTone = "ok" | "warning" | "low" | "none";

export interface StudentDashboard {
  semester: string | null;
  courses: StudentCourse[];
  total_credits: number;
  notices: Notice[];
  attendance: { course_code: string; percent: number | null; status: AttendanceStatusTone }[];
  attendance_threshold: number;
  plan_today: { tasks: number; done: number; minutes: number; next_exam: string | null } | null;
}
