import {
  Armchair, BarChart3, BookOpenCheck, Bot, Building2, CalendarClock, CalendarDays, CalendarRange, ClipboardCheck,
  ClipboardList, Database, FileQuestion, MessagesSquare, FileStack, GitPullRequestArrow, LayoutDashboard, Library, ListChecks, Megaphone,
  NotebookPen, ScrollText, Shield, Sparkles, Target, UserCog, Users, type LucideIcon,
} from "lucide-react";
import type { Role } from "@/api/types";

/** One entry per page in a panel (router.tsx maps each path to its page). */
export interface NavItem {
  path: string; // relative to the panel root; "" = dashboard
  label: string;
  icon: LucideIcon;
  summary: string;
}

export interface NavGroup {
  title: string | null;
  items: NavItem[];
}


export const NAVIGATION: Record<Role, NavGroup[]> = {
  admin: [
    { title: null, items: [
      { path: "", label: "Dashboard", icon: LayoutDashboard, summary: "Semester overview." },
    ] },
    { title: "Academic data", items: [
      { path: "academic", label: "Departments & courses", icon: Building2,
        summary: "Add and edit departments, batches, sections, courses and rooms, or import them from CSV/Excel." },
      { path: "users", label: "Teachers & students", icon: Users,
        summary: "Manage teacher and student accounts, with bulk import from CSV/Excel." },
      { path: "assignments", label: "Course assignment", icon: UserCog,
        summary: "Assign each course to a teacher and a section for the semester." },
    ] },
    { title: "Scheduling", items: [
      { path: "class-routine", label: "Class routine", icon: CalendarDays,
        summary: "Set time slots and off-days, generate up to three routines, compare them, then approve and publish." },
      { path: "exam-routine", label: "Exam routine", icon: CalendarRange,
        summary: "Set the exam period, holidays and gap rules, then generate the exam schedule with room allocation." },
      { path: "seat-plan", label: "Seat plan & duty", icon: Armchair,
        summary: "Seat plans, invigilator duties, admit cards and teachers' leave requests." },
      { path: "change-requests", label: "Change requests", icon: GitPullRequestArrow,
        summary: "Review teachers' requests to move a class." },
    ] },
    { title: "Content", items: [
      { path: "questions", label: "Question review", icon: FileQuestion,
        summary: "Approve or reject questions uploaded by teachers." },
      { path: "notices", label: "Notice board", icon: Megaphone,
        summary: "Post notices to everyone, a department or a batch." },
    ] },
    { title: "Assistant", items: [
      { path: "assistant", label: "Ask SIU Assistant", icon: Bot,
        summary: "Ask about free rooms, courses, teachers' duties and exam routines in Bangla, English or Banglish." },
      { path: "knowledge", label: "Knowledge base", icon: Database,
        summary: "Documents the assistant answers rules and procedures from." },
      { path: "chat-insights", label: "Chat insights", icon: MessagesSquare,
        summary: "What people ask, in which language, and what the assistant couldn't answer." },
    ] },
    { title: "Insights", items: [
      { path: "reports", label: "Reports", icon: BarChart3,
        summary: "Attendance by course section, room use, teacher workload and exam duties." },
      { path: "audit-log", label: "Audit log", icon: Shield,
        summary: "Every important change, who made it and when." },
    ] },
  ],
  teacher: [
    { title: null, items: [
      { path: "", label: "Dashboard", icon: LayoutDashboard, summary: "Your courses this semester." },
    ] },
    { title: "Schedule", items: [
      { path: "routine", label: "My routine", icon: CalendarDays,
        summary: "Your weekly classes, with PDF and calendar export." },
      { path: "availability", label: "Availability", icon: CalendarClock,
        summary: "Mark preferred and unavailable time slots for the routine generator." },
      { path: "exam-duty", label: "Exam duty", icon: ClipboardCheck,
        summary: "Your invigilation duties and exam schedule. Mark dates you can't invigilate." },
      { path: "change-requests", label: "Change requests", icon: GitPullRequestArrow,
        summary: "Ask the academic office to move a class." },
    ] },
    { title: "Questions", items: [
      { path: "questions", label: "Question bank", icon: Library,
        summary: "Past questions by course, exam and year. Add your own or import a past paper." },
      { path: "generate", label: "AI question generator", icon: Sparkles,
        summary: "Generate MCQ, short or long questions on a topic, review them, then save." },
      { path: "papers", label: "Paper builder", icon: FileStack,
        summary: "Build Set A / Set B papers from the bank and export them as PDF." },
    ] },
    { title: "Class", items: [
      { path: "attendance", label: "Attendance", icon: ListChecks,
        summary: "Take attendance by checklist or QR code and see reports." },
      { path: "notices", label: "Notices & materials", icon: Megaphone,
        summary: "Post notices and share materials with your sections." },
      { path: "assistant", label: "Ask SIU Assistant", icon: Bot,
        summary: "Ask about duties, free rooms and schedules in Bangla, English or Banglish." },
    ] },
  ],
  student: [
    { title: null, items: [
      { path: "", label: "Dashboard", icon: LayoutDashboard, summary: "Your semester at a glance." },
    ] },
    { title: "Schedule", items: [
      { path: "routine", label: "Class routine", icon: CalendarDays,
        summary: "Your weekly routine for your batch and section, with PDF download." },
      { path: "exams", label: "Exams & seat", icon: Armchair,
        summary: "Exam dates, room and seat number, and your admit card." },
    ] },
    { title: "Study", items: [
      { path: "questions", label: "Question bank", icon: Library,
        summary: "Search past questions by course, year, exam type and topic, and bookmark them." },
      { path: "quiz", label: "Practice quiz", icon: BookOpenCheck,
        summary: "AI quizzes from the question bank, with scores and explanations." },
      { path: "weak-topics", label: "Weak topics", icon: Target,
        summary: "Topics where your quiz answers show you need more practice." },
      { path: "planner", label: "Study planner", icon: NotebookPen,
        summary: "A daily study plan built from your exam dates." },
    ] },
    { title: "Campus", items: [
      { path: "attendance", label: "Attendance", icon: ClipboardList,
        summary: "Attendance per course, with a warning below 75%." },
      { path: "notices", label: "Notices", icon: ScrollText, summary: "Notices and course materials." },
      { path: "assistant", label: "Ask SIU Assistant", icon: Bot,
        summary: "Ask about your classes, exams and seat in Bangla, English or Banglish." },
    ] },
  ],
};

export const ROLE_LABEL: Record<Role, string> = { admin: "Admin", teacher: "Teacher", student: "Student" };
