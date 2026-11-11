import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "./client";

export type QType = "mcq" | "short" | "long";
export type Level = "easy" | "medium" | "hard";
export type QExamType = "ct" | "mid" | "final" | "practice";
export type QStatus = "pending" | "approved" | "rejected";

export const QTYPE_LABEL: Record<QType, string> = { mcq: "MCQ", short: "Short", long: "Long" };
export const LEVEL_TONE = { easy: "green", medium: "sky", hard: "sun" } as const;
export const QEXAM_LABEL: Record<QExamType, string> = { ct: "Class test", mid: "Mid-term", final: "Final", practice: "Practice" };
export const STATUS_TONE_Q = { pending: "sun", approved: "green", rejected: "danger" } as const;

export interface SimilarRef { id: number; body: string; score: number }
export interface QuestionItem {
  id: number; course_id: number; course_code: string; course_title: string; exam_type: QExamType; exam_year: number | null;
  q_type: QType; body: string; options: string[] | null; answer: string | null; solution: string | null; marks: number | null;
  difficulty: Level; chapter: string | null; topics: string[]; source: "upload" | "ai" | "manual"; status: QStatus;
  uploaded_by: string | null; review_note: string | null; created_at: string; bookmarked: boolean; similar: SimilarRef[];
}
export interface QuestionPage { items: QuestionItem[]; total: number; page: number; page_size: number }
export interface Facets { years: number[]; topics: { name: string; count: number }[]; chapters: string[]; counts: Record<string, number> }
export interface CourseChoice { id: number; code: string; title: string; approved: number; mcq: number }
export interface QuestionDraft {
  q_type: QType; body: string; options: string[] | null; answer: string | null; solution: string | null; marks: number | null;
  difficulty: Level; chapter: string | null; topics: string[]; problems: string[]; similar: SimilarRef[];
}
export interface DraftsOut { drafts: QuestionDraft[]; model: string; input_tokens: number; output_tokens: number; seconds: number }
export interface SavedOut { saved: number; skipped_duplicates: number; ids: number[] }

export interface PaperItem { position: number; marks: number; question: QuestionItem }
export interface Paper {
  id: number; title: string; set_label: string; course_id: number | null; course_code: string; course_title: string;
  total_marks: number; duration_min: number | null; created_at: string; sibling_id: number | null; items: PaperItem[];
  difficulty: Record<string, number>; topics: string[];
}
export interface PaperSummary {
  id: number; title: string; set_label: string; course_code: string; total_marks: number; questions: number;
  duration_min: number | null; created_at: string; sibling_id: number | null;
}

export interface QuizQuestion { id: number; body: string; options: string[]; topics: string[]; difficulty: Level; unreviewed: boolean }
export interface QuizResult { question_id: number; chosen: string | null; answer: string; is_correct: boolean; explanation: string | null }
export interface QuizAttempt {
  id: number; course_id: number; course_code: string; course_title: string; total: number; score: number; started_at: string;
  finished_at: string | null; topics: string[]; ai_added: number; questions: QuizQuestion[]; results: QuizResult[]; explained_by_ai: boolean;
}
export interface QuizSummary { id: number; course_code: string; total: number; score: number; started_at: string; finished_at: string | null; topics: string[] }
export interface TopicStat {
  topic: string; course_id: number; course_code: string; answered: number; correct: number; accuracy: number;
  last_seen: string; weak: boolean; bank_questions: number;
}
export interface WeakTopics { topics: TopicStat[]; quizzes: number; answered: number; accuracy: number | null }

export interface BankFilters {
  course_id?: number | null; exam_type?: string; year?: number | null; q_type?: string; difficulty?: string; topic?: string;
  q?: string; status?: string; mine?: boolean; bookmarked?: boolean; source?: string; page?: number; page_size?: number;
}

const get = <T,>(url: string, params?: object) => async () => (await api.get<T>(url, { params })).data;
const clean = (f: object) => Object.fromEntries(Object.entries(f).filter(([, v]) => v !== undefined && v !== null && v !== "" && v !== false));

export const useAIStatus = () => useQuery({ queryKey: ["ai-status"], queryFn: get<{ enabled: boolean; model: string }>("/ai/status"), staleTime: 60_000 });
export const useQuestionCourses = () => useQuery({ queryKey: ["questions", "courses"], queryFn: get<CourseChoice[]>("/questions/courses") });
export const useQuestions = (f: BankFilters, key = "bank") =>
  useQuery({ queryKey: ["questions", key, clean(f)], queryFn: get<QuestionPage>("/questions", clean(f)), placeholderData: keepPreviousData });
export const useFacets = (courseId: number | null | undefined) =>
  useQuery({ queryKey: ["questions", "facets", courseId ?? 0], queryFn: get<Facets>("/questions/facets", courseId ? { course_id: courseId } : {}) });
export const usePapers = () => useQuery({ queryKey: ["teacher", "papers"], queryFn: get<PaperSummary[]>("/teacher/papers") });
export const usePaper = (id: number | null) =>
  useQuery({ queryKey: ["teacher", "paper", id], queryFn: get<Paper>(`/teacher/papers/${id}`), enabled: id !== null });
export const useQuizHistory = () => useQuery({ queryKey: ["student", "quiz-history"], queryFn: get<QuizSummary[]>("/student/quiz") });
export const useQuiz = (id: number | null) =>
  useQuery({ queryKey: ["student", "quiz", id], queryFn: get<QuizAttempt>(`/student/quiz/${id}`), enabled: id !== null });
export const useWeakTopics = () => useQuery({ queryKey: ["student", "weak-topics"], queryFn: get<WeakTopics>("/student/weak-topics") });

/** Fields of a question that the API accepts when saving (drop review-only fields). */
export function draftPayload(d: QuestionDraft | QuestionItem) {
  return {
    q_type: d.q_type, body: d.body, options: d.q_type === "mcq" ? d.options : null, answer: d.answer, solution: d.solution,
    marks: d.marks, difficulty: d.difficulty, chapter: d.chapter, topics: d.topics,
  };
}
