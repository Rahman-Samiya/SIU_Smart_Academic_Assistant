import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/store/auth";
import { api, refreshSession } from "./client";

export type ChatLang = "en" | "bn" | "banglish";
export const LANG_LABEL: Record<ChatLang, string> = { en: "English", bn: "বাংলা", banglish: "Banglish" };

export interface ChatSource { kind: "page" | "doc" | "notice"; label: string; link: string | null; doc_id: number | null; snippet: string | null }
export interface ChatMessage {
  id: number; sender: "user" | "assistant"; content: string; lang: ChatLang | null; intent: string | null;
  sources: ChatSource[]; feedback: -1 | 0 | 1; by_ai: boolean; created_at: string;
}
export interface ChatSession { id: number; title: string; created_at: string; updated_at: string; preview: string | null }
export interface ChatSessionDetail extends ChatSession { messages: ChatMessage[] }
export interface VectorStatus { enabled: boolean; ready: boolean; loading: boolean; chunks: number; error: string | null; model: string }
export interface ChatStatus { ai: boolean; model: string | null; vector: VectorStatus; messages_per_hour: number; suggestions: Record<ChatLang, string[]> }

export const useChatStatus = () =>
  useQuery({ queryKey: ["chat", "status"], queryFn: async () => (await api.get<ChatStatus>("/chat/status")).data, staleTime: 60_000 });

export const useChatSessions = () =>
  useQuery({ queryKey: ["chat", "sessions"], queryFn: async () => (await api.get<ChatSession[]>("/chat/sessions")).data });

export const useChatSession = (id: number | null) =>
  useQuery({
    queryKey: ["chat", "session", id],
    queryFn: async () => (await api.get<ChatSessionDetail>(`/chat/sessions/${id}`)).data,
    enabled: id !== null,
  });

export interface StreamHandlers {
  onStart: (d: { session_id: number; title: string; question: ChatMessage; intents: string[]; lang: ChatLang }) => void;
  onDelta: (text: string) => void;
  onReplace: (text: string) => void;
  onDone: (message: ChatMessage) => void;
}

/**
 * Ask a question; the answer arrives as server-sent events over a POST response, read with
 * fetch (EventSource can't POST or send the Authorization header). A 401 refreshes the
 * session once, like the axios client does.
 */
export async function streamChat(message: string, sessionId: number | null, h: StreamHandlers, signal?: AbortSignal): Promise<void> {
  const send = (token: string | null) =>
    fetch("/api/v1/chat/messages", {
      method: "POST",
      credentials: "include",
      signal,
      headers: { "Content-Type": "application/json", Accept: "text/event-stream", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify({ message, ...(sessionId ? { session_id: sessionId } : {}) }),
    });
  let res = await send(useAuth.getState().accessToken);
  if (res.status === 401) {
    const token = await refreshSession();
    if (token) res = await send(token);
  }
  if (!res.ok || !res.body) {
    let detail = "The assistant couldn't answer. Please try again.";
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new Error(detail);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut: number;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      const event = /^event: (.*)$/m.exec(block)?.[1];
      const raw = /^data: (.*)$/m.exec(block)?.[1];
      if (!event || raw === undefined) continue;
      const data = JSON.parse(raw);
      if (event === "start") h.onStart(data);
      else if (event === "delta") h.onDelta(data.text);
      else if (event === "replace") h.onReplace(data.text);
      else if (event === "done") h.onDone(data.message);
      else if (event === "error") throw new Error(data.detail);
    }
  }
}

/* ---------------------------------------------------------------- Admin --- */

export const KB_CATEGORIES = ["academic", "exams", "attendance", "fees", "admission", "facilities", "portal", "general"] as const;
export type KBCategory = (typeof KB_CATEGORIES)[number];
export interface KnowledgeDoc {
  id: number; title: string; category: KBCategory; source_name: string | null; is_published: boolean; chunks: number;
  chars: number; author: string | null; created_at: string; updated_at: string;
}
export interface KnowledgeDetail extends KnowledgeDoc { body: string }
export interface KBHit { chunk_id: number; document_id: number; title: string; category: string; heading: string | null; content: string; score: number; via: "keyword" | "vector" | "both" }
export interface KBSearch { terms: string[]; hits: KBHit[]; vector: VectorStatus }

export const useKnowledge = () =>
  useQuery({ queryKey: ["kb"], queryFn: async () => (await api.get<KnowledgeDoc[]>("/admin/knowledge")).data });

export interface CountRow { key: string; count: number }
export interface ChatQA { message_id: number; question: string; answer: string; intent: string | null; lang: ChatLang | null; role: string | null; feedback: number; created_at: string }
export interface ChatInsights {
  questions: number; sessions: number; users: number; ai_answers: number; avg_latency_ms: number | null;
  feedback_up: number; feedback_down: number; answered_rate: number | null;
  by_intent: CountRow[]; by_lang: CountRow[]; by_role: CountRow[]; per_day: { day: string; count: number }[];
  unanswered: ChatQA[]; disliked: ChatQA[];
}
export const useChatInsights = () =>
  useQuery({ queryKey: ["chat", "insights"], queryFn: async () => (await api.get<ChatInsights>("/admin/chat-insights")).data });

export const INTENT_LABEL: Record<string, string> = {
  class_schedule: "Class schedule", next_class: "Next class", exam_schedule: "Exam dates", exam_seat: "Exam seat",
  invigilation: "Invigilation duty", free_room: "Free rooms", course_teacher: "Course teacher", course_info: "Course info",
  notices: "Notices", attendance: "Attendance", weak_topics: "Weak topics", knowledge: "Rules & documents", greeting: "Greeting", thanks: "Thanks",
  help: "Help",
};
