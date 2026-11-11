import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Bot, Check, Copy, FileText, Link2, MessageSquarePlus, MessagesSquare, Megaphone, Pencil, SendHorizonal, Sparkles,
  ThumbsDown, ThumbsUp, Trash2, X,
} from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, errorMessage } from "@/api/client";
import {
  LANG_LABEL, streamChat, useChatSession, useChatSessions, useChatStatus, type ChatLang, type ChatMessage,
  type ChatSessionDetail,
} from "@/api/chat";
import type { Role } from "@/api/types";
import { Markdown } from "@/components/chat/Markdown";
import { Badge, PageHeader } from "@/components/ui";
import { Button, ConfirmDialog, toast } from "@/components/ui/overlay";
import { shortDate } from "@/lib/format";
import { useAuth } from "@/store/auth";

const MAX = 1000;
const LANG_KEY = "siu_chat_lang";

function savedLang(): ChatLang {
  try {
    const v = localStorage.getItem(LANG_KEY);
    return v === "bn" || v === "banglish" ? v : "en";
  } catch { return "en"; }
}

export default function AssistantPage({ role }: { role: Role }) {
  const qc = useQueryClient();
  const status = useChatStatus();
  const sessions = useChatSessions();
  const [params, setParams] = useSearchParams();
  const active = Number(params.get("c")) || null;
  const detail = useChatSession(active);
  const [input, setInput] = useState("");
  const [pendingQ, setPendingQ] = useState<string | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showList, setShowList] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  const messages = detail.data?.messages ?? [];

  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, draft, pendingQ]);

  useEffect(() => { box.current?.focus(); }, [active]);

  function append(sessionId: number, m: ChatMessage, title?: string) {
    qc.setQueryData<ChatSessionDetail>(["chat", "session", sessionId], (old) => {
      const now = new Date().toISOString();
      const base = old ?? { id: sessionId, title: title ?? "Conversation", created_at: now, updated_at: now, preview: null, messages: [] };
      return base.messages.some((x) => x.id === m.id) ? base : { ...base, messages: [...base.messages, m] };
    });
  }

  async function send(text: string) {
    const message = text.trim();
    if (!message || busy) return;
    setBusy(true);
    setInput("");
    setPendingQ(message);
    let sessionId = active;
    try {
      await streamChat(message, active, {
        onStart: (d) => {
          sessionId = d.session_id;
          append(d.session_id, d.question, d.title);
          if (!active) setParams({ c: String(d.session_id) }, { replace: false });
          setPendingQ(null);
          setDraft("");
        },
        onDelta: (t) => setDraft((x) => (x ?? "") + t),
        onReplace: (t) => setDraft(t),
        onDone: (m) => {
          if (sessionId) append(sessionId, m);
          setDraft(null);
        },
      });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : errorMessage(err));
      if (pendingQ === null) setInput(message);
      setPendingQ(null);
      setDraft(null);
    } finally {
      setBusy(false);
      qc.invalidateQueries({ queryKey: ["chat", "sessions"] });
      box.current?.focus();
    }
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send(input);
    }
  }

  function newChat() {
    setParams({});
    setShowList(false);
    setInput("");
  }

  const s = status.data;
  const empty = !active || (detail.isSuccess && messages.length === 0 && !pendingQ);

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        eyebrow="Assistant"
        title="Ask SIU Assistant"
        description="Answers from the published routines, exam schedules and university documents, in Bangla, English or Banglish."
        actions={s && (
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={s.ai ? "green" : "neutral"}>{s.ai ? "AI answers" : "Direct answers"}</Badge>
            <Badge tone={s.vector.ready ? "sky" : "neutral"}>
              {s.vector.ready ? "Smart search" : s.vector.loading ? "Search warming up" : "Keyword search"}
            </Badge>
          </div>
        )}
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[17rem_1fr]">
        {/* Conversations */}
        <aside className={`card flex-col overflow-hidden lg:flex lg:h-[calc(100dvh-13rem)] lg:min-h-[30rem] ${showList ? "flex" : "hidden"}`}>
          <div className="flex items-center justify-between gap-2 border-b border-line p-3">
            <span className="eyebrow">Conversations</span>
            <Button size="sm" variant="secondary" onClick={newChat}><MessageSquarePlus size={15} /> New</Button>
          </div>
          <SessionList activeId={active} onPick={(id) => { setParams({ c: String(id) }); setShowList(false); }}
                       sessions={sessions.data ?? []} loading={sessions.isLoading} />
        </aside>

        {/* Chat */}
        <section className="card flex h-[calc(100dvh-13rem)] min-h-[30rem] min-w-0 flex-col overflow-hidden">
          <div className="flex items-center gap-2 border-b border-line px-4 py-2.5 lg:hidden">
            <Button size="sm" variant="ghost" onClick={() => setShowList((v) => !v)} aria-expanded={showList}>
              <MessagesSquare size={15} /> Conversations
            </Button>
            <Button size="sm" variant="ghost" className="ml-auto" onClick={newChat}><MessageSquarePlus size={15} /> New</Button>
          </div>

          <div ref={scroller} className="flex-1 overflow-y-auto px-4 py-5 sm:px-6" aria-live="polite">
            {empty ? (
              <Welcome role={role} suggestions={s?.suggestions} onPick={send} disabled={busy} />
            ) : (
              <div className="mx-auto flex max-w-3xl flex-col gap-5">
                {messages.map((m) => (m.sender === "user"
                  ? <UserBubble key={m.id} text={m.content} />
                  : <AnswerBubble key={m.id} m={m} sessionId={active!} />))}
                {pendingQ && <UserBubble text={pendingQ} />}
                {draft !== null && <StreamingBubble text={draft} />}
                {pendingQ && draft === null && <StreamingBubble text="" />}
              </div>
            )}
          </div>

          <form className="border-t border-line bg-surface p-3 sm:p-4" onSubmit={(e) => { e.preventDefault(); send(input); }}>
            <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-xl border border-line bg-bg p-2 focus-within:border-brand-sky">
              <label htmlFor="chat-input" className="sr-only">Your question</label>
              <textarea
                id="chat-input" ref={box} rows={1} value={input} maxLength={MAX} disabled={busy}
                onChange={(e) => setInput(e.target.value)} onKeyDown={onKey}
                placeholder="Ask about classes, exams, seats, rooms or rules… (বাংলা / Banglish ও চলবে)"
                className="max-h-40 min-h-[2.5rem] flex-1 resize-none bg-transparent px-2 py-2 outline-none placeholder:text-muted [field-sizing:content]"
              />
              <Button type="submit" disabled={busy || !input.trim()} aria-label="Send" className="h-10 w-10 !px-0">
                <SendHorizonal size={18} />
              </Button>
            </div>
            <p className="mx-auto mt-1.5 flex max-w-3xl justify-between gap-2 text-[0.72rem] text-muted">
              <span className="hidden sm:inline">Enter to send · Shift+Enter for a new line</span>
              <span className="font-mono">{input.length}/{MAX}</span>
            </p>
          </form>
        </section>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------ Sessions --- */

function SessionList(props: { sessions: { id: number; title: string; updated_at: string; preview: string | null }[];
  activeId: number | null; onPick: (id: number) => void; loading: boolean }) {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState<number | null>(null);
  const [title, setTitle] = useState("");
  const [deleting, setDeleting] = useState<number | null>(null);

  const rename = useMutation({
    mutationFn: ({ id, t }: { id: number; t: string }) => api.patch(`/chat/sessions/${id}`, { title: t }),
    onSuccess: () => { setEditing(null); qc.invalidateQueries({ queryKey: ["chat"] }); },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.delete(`/chat/sessions/${id}`),
    onSuccess: (_, id) => {
      setDeleting(null);
      qc.removeQueries({ queryKey: ["chat", "session", id] });
      qc.invalidateQueries({ queryKey: ["chat", "sessions"] });
      if (Number(params.get("c")) === id) setParams({});
      toast.success("Conversation deleted.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  if (props.loading) return <p className="p-4 text-sm text-muted">Loading…</p>;
  if (props.sessions.length === 0) return <p className="p-4 text-sm text-muted">Your conversations will appear here.</p>;
  return (
    <>
      <ul className="flex-1 overflow-y-auto p-2">
        {props.sessions.map((s) => {
          const on = s.id === props.activeId;
          return (
            <li key={s.id} className={`group relative rounded-lg ${on ? "bg-soft-sky" : "hover:bg-sunken"}`}>
              {editing === s.id ? (
                <form className="flex items-center gap-1 p-1.5" onSubmit={(e) => { e.preventDefault(); if (title.trim()) rename.mutate({ id: s.id, t: title.trim() }); }}>
                  <input autoFocus value={title} maxLength={150} onChange={(e) => setTitle(e.target.value)} aria-label="Conversation name"
                         className="min-w-0 flex-1 rounded-md border border-line bg-surface px-2 py-1 text-sm" />
                  <button type="submit" className="rounded p-1 text-brand-green hover:bg-surface" aria-label="Save name"><Check size={15} /></button>
                  <button type="button" onClick={() => setEditing(null)} className="rounded p-1 text-muted hover:bg-surface" aria-label="Cancel"><X size={15} /></button>
                </form>
              ) : (
                <>
                  <button onClick={() => props.onPick(s.id)} className="flex w-full flex-col items-start gap-0.5 px-3 py-2 pr-16 text-left"
                          aria-current={on ? "true" : undefined}>
                    <span className="line-clamp-1 text-sm font-semibold">{s.title}</span>
                    <span className="line-clamp-1 text-xs text-muted">{s.preview ?? ""}</span>
                    <span className="font-mono text-[0.65rem] text-muted">{shortDate(s.updated_at)}</span>
                  </button>
                  <div className="absolute right-1.5 top-1.5 flex opacity-100 transition lg:opacity-0 lg:group-hover:opacity-100 lg:group-focus-within:opacity-100">
                    <button onClick={() => { setEditing(s.id); setTitle(s.title); }} className="rounded p-1.5 text-muted hover:bg-surface hover:text-ink" aria-label={`Rename ${s.title}`}><Pencil size={13} /></button>
                    <button onClick={() => setDeleting(s.id)} className="rounded p-1.5 text-muted hover:bg-surface hover:text-danger" aria-label={`Delete ${s.title}`}><Trash2 size={13} /></button>
                  </div>
                </>
              )}
            </li>
          );
        })}
      </ul>
      <ConfirmDialog open={deleting !== null} onCancel={() => setDeleting(null)} title="Delete this conversation?"
                     message="The questions and answers in it are removed for good." confirmLabel="Delete"
                     tone="danger" busy={remove.isPending} onConfirm={() => deleting !== null && remove.mutate(deleting)} />
    </>
  );
}

/* ------------------------------------------------------------ Messages --- */

function Welcome({ role, suggestions, onPick, disabled }: { role: Role; suggestions?: Record<ChatLang, string[]>; onPick: (q: string) => void; disabled: boolean }) {
  const user = useAuth((s) => s.user);
  const [lang, setLang] = useState<ChatLang>(savedLang);
  const pick = (l: ChatLang) => {
    setLang(l);
    try { localStorage.setItem(LANG_KEY, l); } catch { /* storage blocked */ }
  };
  const what = role === "student" ? "classes, exams, your seat, teachers and university rules"
    : role === "teacher" ? "your classes, invigilation duties, free rooms and exams"
      : "free rooms, courses, teachers' duties and exam routines";
  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center gap-5 py-6 text-center">
      <span className="grid h-14 w-14 place-items-center rounded-2xl bg-brand-navy text-white ring-4 ring-soft-sky dark:bg-soft-sky dark:text-ink">
        <Bot size={28} />
      </span>
      <div className="flex flex-col gap-1">
        <h2 className="text-xl font-bold">Hello{user ? `, ${user.full_name.split(" ")[0]}` : ""}! What would you like to know?</h2>
        <p className="text-muted">Ask about {what}. Write in English, বাংলা or Banglish; I reply the same way.</p>
      </div>
      <div className="inline-flex rounded-lg border border-line bg-sunken p-1" role="tablist" aria-label="Example language">
        {(Object.keys(LANG_LABEL) as ChatLang[]).map((l) => (
          <button key={l} role="tab" aria-selected={lang === l} onClick={() => pick(l)}
                  className={`rounded-md px-3 py-1 text-sm font-semibold transition ${lang === l ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink"}`}>
            {LANG_LABEL[l]}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        {(suggestions?.[lang] ?? []).map((q) => (
          <button key={q} disabled={disabled} onClick={() => onPick(q)}
                  className="rounded-full border border-line bg-surface px-3.5 py-1.5 text-sm transition hover:border-brand-sky hover:bg-soft-sky disabled:opacity-50">
            {q}
          </button>
        ))}
      </div>
    </div>
  );
}

function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-brand-navy px-4 py-2.5 text-white dark:bg-soft-sky dark:text-ink">
        {text}
      </div>
    </div>
  );
}

function Avatar() {
  return (
    <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-full bg-soft-sky text-brand-sky" aria-hidden>
      <Bot size={17} />
    </span>
  );
}

function StreamingBubble({ text }: { text: string }) {
  return (
    <div className="flex gap-3">
      <Avatar />
      <div className="min-w-0 flex-1 pt-1">
        {text ? (
          <div className="after:ml-0.5 after:inline-block after:h-4 after:w-1.5 after:animate-pulse after:bg-brand-sky after:align-text-bottom">
            <Markdown text={text} />
          </div>
        ) : (
          <span className="inline-flex gap-1 py-2" aria-label="Thinking">
            {[0, 1, 2].map((i) => <span key={i} className="h-2 w-2 animate-bounce rounded-full bg-muted/60" style={{ animationDelay: `${i * 120}ms` }} />)}
          </span>
        )}
      </div>
    </div>
  );
}

function AnswerBubble({ m, sessionId }: { m: ChatMessage; sessionId: number }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const rate = useMutation({
    mutationFn: (value: number) => api.post<ChatMessage>(`/chat/messages/${m.id}/feedback`, { value }),
    onSuccess: ({ data }) => qc.setQueryData<ChatSessionDetail>(["chat", "session", sessionId], (old) =>
      old && { ...old, messages: old.messages.map((x) => (x.id === data.id ? data : x)) }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const docs = m.sources.filter((s) => s.kind === "doc");
  const links = m.sources.filter((s) => s.kind !== "doc");

  async function copy() {
    try {
      await navigator.clipboard.writeText(m.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch { toast.error("Couldn't copy."); }
  }

  return (
    <div className="flex gap-3">
      <Avatar />
      <div className="flex min-w-0 flex-1 flex-col gap-2 pt-1">
        <Markdown text={m.content} onCite={() => setOpen(true)} />
        {(links.length > 0 || docs.length > 0) && (
          <div className="flex flex-wrap items-center gap-1.5">
            {links.map((s) => s.link ? (
              <Link key={s.label} to={s.link} className="inline-flex items-center gap-1 rounded-md border border-line px-2 py-0.5 text-xs font-semibold text-brand-sky hover:border-brand-sky">
                <Link2 size={12} /> {s.label}
              </Link>
            ) : (
              <span key={s.label} className="inline-flex items-center gap-1 rounded-md bg-sunken px-2 py-0.5 text-xs text-muted">
                <Megaphone size={12} /> {s.label}
              </span>
            ))}
            {docs.length > 0 && (
              <button onClick={() => setOpen((v) => !v)} aria-expanded={open}
                      className="inline-flex items-center gap-1 rounded-md border border-line px-2 py-0.5 text-xs font-semibold text-ink hover:border-brand-sky">
                <FileText size={12} /> {docs.length} document{docs.length > 1 ? "s" : ""}
              </button>
            )}
          </div>
        )}
        {open && docs.length > 0 && (
          <ol className="flex flex-col gap-2 rounded-lg border border-line bg-bg p-3 text-sm">
            {docs.map((d, i) => (
              <li key={d.label} className="flex flex-col gap-0.5">
                <span className="font-semibold"><span className="font-mono text-xs text-muted">{i + 1}.</span> {d.label}</span>
                {d.snippet && <span className="text-xs text-muted">{d.snippet}…</span>}
              </li>
            ))}
          </ol>
        )}
        <div className="flex items-center gap-1 text-muted">
          <span className="mr-1 inline-flex items-center gap-1 font-mono text-[0.65rem] uppercase tracking-wide">
            {m.by_ai ? <><Sparkles size={11} /> AI</> : "From data"}
            {m.lang && <> · {LANG_LABEL[m.lang]}</>}
          </span>
          <button onClick={() => rate.mutate(m.feedback === 1 ? 0 : 1)} aria-pressed={m.feedback === 1} aria-label="Helpful"
                  className={`rounded p-1 hover:bg-sunken ${m.feedback === 1 ? "text-brand-green" : ""}`}><ThumbsUp size={14} /></button>
          <button onClick={() => rate.mutate(m.feedback === -1 ? 0 : -1)} aria-pressed={m.feedback === -1} aria-label="Not helpful"
                  className={`rounded p-1 hover:bg-sunken ${m.feedback === -1 ? "text-danger" : ""}`}><ThumbsDown size={14} /></button>
          <button onClick={copy} aria-label="Copy answer" className="rounded p-1 hover:bg-sunken">
            {copied ? <Check size={14} className="text-brand-green" /> : <Copy size={14} />}
          </button>
        </div>
      </div>
    </div>
  );
}
