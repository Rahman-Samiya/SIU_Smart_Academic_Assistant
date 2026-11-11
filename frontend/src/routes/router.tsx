import { lazy, Suspense, type ComponentType, type LazyExoticComponent } from "react";
import { createBrowserRouter, type RouteObject } from "react-router-dom";
import type { Role } from "@/api/types";
import { AppShell } from "@/components/layout/AppShell";
import { Skeleton } from "@/components/ui";
import LoginPage from "@/pages/auth/LoginPage";
import NotFound from "@/pages/NotFound";
import RouteError from "@/pages/RouteError";
import { HomeRedirect, PublicOnly, RequireRole } from "./guards";
import { NAVIGATION } from "./navigation";

/* Pages load on demand, so the first screen (login, a dashboard) downloads only what it needs. */
const AdminDashboard = lazy(() => import("@/pages/admin/AdminDashboard"));
const TeacherDashboard = lazy(() => import("@/pages/teacher/TeacherDashboard"));
const StudentDashboard = lazy(() => import("@/pages/student/StudentDashboard"));
const AcademicPage = lazy(() => import("@/pages/admin/AcademicPage"));
const UsersPage = lazy(() => import("@/pages/admin/UsersPage"));
const AssignmentsPage = lazy(() => import("@/pages/admin/AssignmentsPage"));
const AuditLogPage = lazy(() => import("@/pages/admin/AuditLogPage"));
const ClassRoutinePage = lazy(() => import("@/pages/admin/ClassRoutinePage"));
const RoutineEditorPage = lazy(() => import("@/pages/admin/RoutineEditorPage"));
const ExamRoutinePage = lazy(() => import("@/pages/admin/ExamRoutinePage"));
const ExamEditorPage = lazy(() => import("@/pages/admin/ExamEditorPage"));
const SeatPlanPage = lazy(() => import("@/pages/admin/SeatPlanPage"));
const QuestionReviewPage = lazy(() => import("@/pages/admin/QuestionReviewPage"));
const KnowledgePage = lazy(() => import("@/pages/admin/KnowledgePage"));
const ChatInsightsPage = lazy(() => import("@/pages/admin/ChatInsightsPage"));
const ReportsPage = lazy(() => import("@/pages/admin/ReportsPage"));
const ChangeRequestsPage = lazy(() => import("@/pages/ChangeRequestsPage"));
const AssistantPage = lazy(() => import("@/pages/AssistantPage"));
const NoticesPage = lazy(() => import("@/pages/NoticesPage"));
const PersonalRoutine = lazy(() => import("@/components/routine/PersonalRoutine").then((m) => ({ default: m.PersonalRoutine })));
const AvailabilityPage = lazy(() => import("@/pages/teacher/AvailabilityPage"));
const ExamDutyPage = lazy(() => import("@/pages/teacher/ExamDutyPage"));
const GeneratorPage = lazy(() => import("@/pages/teacher/GeneratorPage"));
const PaperBuilderPage = lazy(() => import("@/pages/teacher/PaperBuilderPage"));
const TeacherQuestionBankPage = lazy(() => import("@/pages/teacher/QuestionBankPage"));
const TeacherAttendancePage = lazy(() => import("@/pages/teacher/AttendancePage"));
const ExamsPage = lazy(() => import("@/pages/student/ExamsPage"));
const QuizPage = lazy(() => import("@/pages/student/QuizPage"));
const StudentQuestionBankPage = lazy(() => import("@/pages/student/QuestionBankPage"));
const WeakTopicsPage = lazy(() => import("@/pages/student/WeakTopicsPage"));
const StudentAttendancePage = lazy(() => import("@/pages/student/AttendancePage"));
const PlannerPage = lazy(() => import("@/pages/student/PlannerPage"));
const VerifyAdmitPage = lazy(() => import("@/pages/VerifyAdmitPage"));

type Page = LazyExoticComponent<ComponentType> | (() => JSX.Element);

const DASHBOARDS: Record<Role, Page> = {
  admin: AdminDashboard,
  teacher: TeacherDashboard,
  student: StudentDashboard,
};

/** Every menu item in navigation.ts maps to a page here. */
const PAGES: Record<Role, Record<string, Page>> = {
  admin: {
    academic: AcademicPage,
    users: UsersPage,
    assignments: AssignmentsPage,
    "audit-log": AuditLogPage,
    "class-routine": ClassRoutinePage,
    "exam-routine": ExamRoutinePage,
    "seat-plan": SeatPlanPage,
    questions: QuestionReviewPage,
    "change-requests": () => <ChangeRequestsPage role="admin" />,
    assistant: () => <AssistantPage role="admin" />,
    knowledge: KnowledgePage,
    "chat-insights": ChatInsightsPage,
    notices: () => <NoticesPage role="admin" />,
    reports: ReportsPage,
  },
  teacher: {
    routine: () => <PersonalRoutine role="teacher" />,
    availability: AvailabilityPage,
    "exam-duty": ExamDutyPage,
    questions: TeacherQuestionBankPage,
    generate: GeneratorPage,
    papers: PaperBuilderPage,
    "change-requests": () => <ChangeRequestsPage role="teacher" />,
    assistant: () => <AssistantPage role="teacher" />,
    attendance: TeacherAttendancePage,
    notices: () => <NoticesPage role="teacher" />,
  },
  student: {
    routine: () => <PersonalRoutine role="student" />,
    exams: ExamsPage,
    questions: StudentQuestionBankPage,
    quiz: QuizPage,
    "weak-topics": WeakTopicsPage,
    assistant: () => <AssistantPage role="student" />,
    attendance: StudentAttendancePage,
    planner: PlannerPage,
    notices: () => <NoticesPage role="student" />,
  },
};

/** Pages reached from inside another page (not in the menu). */
const EXTRA: Partial<Record<Role, { path: string; page: Page }[]>> = {
  admin: [
    { path: "class-routine/:id", page: RoutineEditorPage },
    { path: "exam-routine/:id", page: ExamEditorPage },
  ],
};

function PageLoading() {
  return (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-10 w-64" />
      <Skeleton className="h-64" />
    </div>
  );
}

function show(P: Page) {
  return <Suspense fallback={<PageLoading />}><P /></Suspense>;
}

function panel(role: Role): RouteObject {
  const items = NAVIGATION[role].flatMap((g) => g.items).filter((i) => i.path !== "");
  return {
    path: `/${role}`,
    element: <RequireRole role={role} />,
    errorElement: <RouteError />,
    children: [
      {
        element: <AppShell role={role} />,
        // Inside the shell, so the menu stays usable when one page fails.
        errorElement: <RouteError inPanel />,
        children: [
          { index: true, element: show(DASHBOARDS[role]), errorElement: <RouteError inPanel /> },
          ...items.map((item) => {
            const P = PAGES[role][item.path];
            return { path: item.path, element: P ? show(P) : <NotFound inPanel />, errorElement: <RouteError inPanel /> };
          }),
          ...(EXTRA[role] ?? []).map((x) => ({ path: x.path, element: show(x.page), errorElement: <RouteError inPanel /> })),
          { path: "*", element: <NotFound inPanel /> },
        ],
      },
    ],
  };
}

export const router = createBrowserRouter([
  { path: "/", element: <HomeRedirect />, errorElement: <RouteError /> },
  { element: <PublicOnly />, errorElement: <RouteError />, children: [{ path: "/login", element: <LoginPage /> }] },
  { path: "/verify/:serial", element: show(VerifyAdmitPage), errorElement: <RouteError /> },
  panel("admin"),
  panel("teacher"),
  panel("student"),
  { path: "*", element: <NotFound /> },
]);
