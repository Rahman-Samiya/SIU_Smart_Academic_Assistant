import { ArrowLeft, ArrowRight, BookOpenCheck, CheckCircle2, Cpu, History, RotateCcw, Sparkles, Target, XCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { errorMessage } from "@/api/client";
import {
  useAIStatus, useFacets, useQuestionCourses, useQuiz, useQuizHistory, type Level, type QuizAttempt,
} from "@/api/questions";
import { useRoutineAction } from "@/api/routine";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, Select } from "@/components/ui/form";
import { Button, ConfirmDialog, toast } from "@/components/ui/overlay";
import { shortDate } from "@/lib/format";

export default function QuizPage() {
  const [params, setParams] = useSearchParams();
  const attemptId = Number(params.get("attempt")) || null;
  const open = (id: number | null) => {
    const p = new URLSearchParams();
    if (id) p.set("attempt", String(id));
    setParams(p);
  };
  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Study" title="Practice quiz"
                  description="Multiple-choice questions from your courses' question bank, with explanations for anything you get wrong. Topics you find hard come up more often." />
      {attemptId ? <Attempt id={attemptId} onNew={() => open(null)} /> : <Start onStarted={open} initialCourse={Number(params.get("course")) || null} initialTopic={params.get("topic")} />}
    </div>
  );
}

/* ---------------------------------------------------------------- Start --- */

function Start({ onStarted, initialCourse, initialTopic }: { onStarted: (id: number) => void; initialCourse: number | null; initialTopic: string | null }) {
  const courses = useQuestionCourses();
  const ai = useAIStatus().data;
  const history = useQuizHistory();
  const [course, setCourse] = useState<number | null>(initialCourse);
  const list = courses.data ?? [];
  const courseId = course ?? list.find((c) => c.mcq > 0)?.id ?? list[0]?.id ?? null;
  const facets = useFacets(courseId).data;
  const [topics, setTopics] = useState<string[]>(initialTopic ? [initialTopic] : []);
  const [count, setCount] = useState(10);
  const [level, setLevel] = useState<Level | "">("");
  const [useAi, setUseAi] = useState(true);
  useEffect(() => { if (course !== null && course !== initialCourse) setTopics([]); }, [course, initialCourse]);
  const start = useRoutineAction<void, QuizAttempt>("post", () => "/student/quiz", {
    timeout: 3 * 60_000, body: () => ({ course_id: courseId, count, topics, difficulty: level || null, use_ai: useAi }),
  });
  const chosen = list.find((c) => c.id === courseId);

  if (courses.error) return <ErrorState error={courses.error} onRetry={() => courses.refetch()} />;
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[1fr_360px]">
      <Panel title="New quiz">
        {courses.isLoading ? <Skeleton className="h-40" /> : list.length === 0 ? (
          <EmptyState icon={<BookOpenCheck size={28} />} title="No courses yet">You'll see your enrolled courses here.</EmptyState>
        ) : (
          <>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3" role="radiogroup" aria-label="Course">
              {list.map((c) => (
                <button key={c.id} role="radio" aria-checked={c.id === courseId} onClick={() => setCourse(c.id)}
                        className={`flex flex-col rounded-xl border p-3 text-left transition ${c.id === courseId ? "border-brand-sky bg-soft-sky/60" : "border-line hover:bg-sunken"}`}>
                  <span className="font-mono text-sm font-semibold">{c.code}</span>
                  <span className="truncate text-sm">{c.title}</span>
                  <span className="mt-1 font-mono text-[0.7rem] text-muted">{c.mcq} practice MCQs</span>
                </button>
              ))}
            </div>
            {facets && facets.topics.length > 0 && (
              <div className="flex flex-col gap-1.5">
                <span className="text-sm font-semibold">Topics <span className="font-normal text-muted">(all when none picked)</span></span>
                <div className="flex flex-wrap gap-1.5">
                  {facets.topics.map((t) => {
                    const on = topics.includes(t.name);
                    return (
                      <button key={t.name} aria-pressed={on} onClick={() => setTopics((x) => (on ? x.filter((y) => y !== t.name) : [...x, t.name]))}
                              className={`rounded-full border px-2.5 py-0.5 text-xs ${on ? "border-brand-sky bg-soft-sky font-semibold" : "border-line text-muted hover:text-ink"}`}>{t.name}</button>
                    );
                  })}
                </div>
              </div>
            )}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field id="qz-count" label="Questions">
                <Select id="qz-count" value={count} onChange={(v) => setCount(Number(v))} options={[5, 10, 15, 20].map((n) => ({ value: n, label: `${n} questions` }))} />
              </Field>
              <Field id="qz-level" label="Difficulty">
                <Select id="qz-level" value={level} placeholder="Mixed" onChange={(v) => setLevel(v as Level | "")} options={(["easy", "medium", "hard"] as Level[]).map((d) => ({ value: d, label: d }))} />
              </Field>
            </div>
            {ai?.enabled && (
              <label className="flex items-start gap-3 text-sm">
                <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} className="mt-1 h-4 w-4 accent-[rgb(var(--green))]" />
                <span>Let the AI write extra questions if the bank has too few <span className="text-muted">(they're marked, and teachers review them later)</span></span>
              </label>
            )}
            <Button className="self-start" disabled={!courseId || start.isPending} onClick={async () => {
              try { onStarted((await start.mutateAsync()).id); } catch (e) { toast.error(errorMessage(e)); }
            }}>
              {start.isPending ? <><Cpu size={16} className="animate-pulse" /> Preparing…</> : <><BookOpenCheck size={16} /> Start {chosen?.code ?? ""} quiz</>}
            </Button>
          </>
        )}
      </Panel>
      <Panel title="Recent quizzes" meta={history.data ? `${history.data.length}` : undefined}>
        {!history.data ? <Skeleton className="h-32" /> : history.data.length === 0 ? (
          <p className="flex items-center gap-2 text-sm text-muted"><History size={15} /> Your results will show here.</p>
        ) : (
          <ul className="-mx-2 flex flex-col">
            {history.data.slice(0, 10).map((h) => (
              <li key={h.id}>
                <Link to={`?attempt=${h.id}`} className="flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-sunken">
                  <ScoreDot score={h.score} total={h.total} done={Boolean(h.finished_at)} />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-semibold">{h.course_code}{h.topics.length ? ` · ${h.topics.join(", ")}` : ""}</span>
                    <span className="font-mono text-[0.7rem] text-muted">{shortDate(h.started_at)}{h.finished_at ? "" : " · not submitted"}</span>
                  </span>
                  <span className="font-mono text-sm">{h.finished_at ? `${h.score}/${h.total}` : "…"}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
        <Link to="/student/weak-topics" className="inline-flex items-center gap-1.5 self-start text-sm font-semibold text-brand-sky hover:underline"><Target size={14} /> See weak topics</Link>
      </Panel>
    </div>
  );
}

function ScoreDot({ score, total, done }: { score: number; total: number; done: boolean }) {
  const pct = total ? score / total : 0;
  const tone = !done ? "bg-sunken text-muted" : pct >= 0.8 ? "bg-soft-green" : pct >= 0.5 ? "bg-soft-sky" : "bg-soft-sun";
  return <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-full font-mono text-xs font-semibold ${tone}`}>{done ? `${Math.round(pct * 100)}` : "–"}</span>;
}

/* -------------------------------------------------------------- Attempt --- */

const storeKey = (id: number) => `siu-quiz-${id}`;

function Attempt({ id, onNew }: { id: number; onNew: () => void }) {
  const q = useQuiz(id);
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Skeleton className="h-96" />;
  return q.data.finished_at ? <Results a={q.data} onNew={onNew} /> : <Taking a={q.data} />;
}

function Taking({ a }: { a: QuizAttempt }) {
  const [answers, setAnswers] = useState<Record<number, string>>(() => {
    try { return JSON.parse(sessionStorage.getItem(storeKey(a.id)) ?? "{}"); } catch { return {}; }
  });
  const [i, setI] = useState(0);
  const [confirm, setConfirm] = useState(false);
  const submit = useRoutineAction<void, QuizAttempt>("post", () => `/student/quiz/${a.id}/submit`, {
    timeout: 2 * 60_000, body: () => ({ answers: a.questions.map((x) => ({ question_id: x.id, chosen: answers[x.id] ?? null })) }),
  });
  useEffect(() => { try { sessionStorage.setItem(storeKey(a.id), JSON.stringify(answers)); } catch { /* private mode */ } }, [answers, a.id]);
  const cur = a.questions[i];
  const answered = a.questions.filter((x) => answers[x.id]).length;
  const choose = (opt: string) => setAnswers((x) => ({ ...x, [cur.id]: opt }));
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      const n = "1234abcd".indexOf(e.key.toLowerCase());
      if (n >= 0 && cur.options[n % 4]) choose(cur.options[n % 4]);
      if (e.key === "ArrowRight") setI((x) => Math.min(a.questions.length - 1, x + 1));
      if (e.key === "ArrowLeft") setI((x) => Math.max(0, x - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }); // eslint-disable-line react-hooks/exhaustive-deps

  async function send() {
    try {
      await submit.mutateAsync();
      try { sessionStorage.removeItem(storeKey(a.id)); } catch { /* ignore */ }
      setConfirm(false);
    } catch (e) { toast.error(errorMessage(e)); setConfirm(false); }
  }

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-5">
      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between text-sm">
          <span className="font-semibold">{a.course_code} · Question {i + 1} of {a.total}</span>
          <span className="font-mono text-xs text-muted">{answered} answered</span>
        </div>
        <div className="flex gap-1" role="tablist" aria-label="Questions">
          {a.questions.map((x, n) => (
            <button key={x.id} role="tab" aria-selected={n === i} aria-label={`Question ${n + 1}${answers[x.id] ? ", answered" : ""}`} onClick={() => setI(n)}
                    className={`h-2 flex-1 rounded-full transition ${n === i ? "bg-brand-navy dark:bg-brand-sky" : answers[x.id] ? "bg-brand-green/70" : "bg-sunken"}`} />
          ))}
        </div>
      </div>
      <article className="card flex flex-col gap-4 p-6">
        <div className="flex flex-wrap items-center gap-1.5">
          {cur.topics.map((t) => <span key={t} className="rounded-full bg-sunken px-2 py-0.5 text-[0.7rem]">{t}</span>)}
          {cur.unreviewed && <Badge tone="sun"><Sparkles size={10} /> AI-written, not yet reviewed</Badge>}
        </div>
        <h2 className="whitespace-pre-line text-lg font-semibold leading-snug">{cur.body}</h2>
        <div className="flex flex-col gap-2" role="radiogroup" aria-label="Options">
          {cur.options.map((o, n) => {
            const on = answers[cur.id] === o;
            return (
              <button key={o} role="radio" aria-checked={on} onClick={() => choose(o)}
                      className={`flex items-center gap-3 rounded-xl border px-4 py-3 text-left transition ${on ? "border-brand-sky bg-soft-sky ring-2 ring-brand-sky/30" : "border-line hover:border-brand-sky/50 hover:bg-sunken"}`}>
                <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-full font-mono text-xs font-semibold ${on ? "bg-brand-sky text-white" : "bg-sunken"}`}>{String.fromCharCode(65 + n)}</span>
                <span>{o}</span>
              </button>
            );
          })}
        </div>
      </article>
      <div className="flex items-center justify-between gap-2">
        <Button variant="secondary" disabled={i === 0} onClick={() => setI(i - 1)}><ArrowLeft size={16} /> Back</Button>
        <span className="hidden text-xs text-muted sm:block">Keys: A–D to answer, ← → to move</span>
        {i < a.total - 1
          ? <Button variant="secondary" onClick={() => setI(i + 1)}>Next <ArrowRight size={16} /></Button>
          : <Button onClick={() => (answered < a.total ? setConfirm(true) : send())} disabled={submit.isPending}>{submit.isPending ? "Checking…" : "Submit quiz"}</Button>}
      </div>
      {i < a.total - 1 && answered === a.total && <Button className="self-end" onClick={send} disabled={submit.isPending}>{submit.isPending ? "Checking…" : "Submit quiz"}</Button>}
      <ConfirmDialog open={confirm} title="Submit with unanswered questions?" confirmLabel="Submit anyway" busy={submit.isPending}
                     message={`${a.total - answered} question${a.total - answered > 1 ? "s are" : " is"} unanswered and will count as wrong.`}
                     onCancel={() => setConfirm(false)} onConfirm={send} />
    </div>
  );
}

function Results({ a, onNew }: { a: QuizAttempt; onNew: () => void }) {
  const pct = a.total ? Math.round((a.score / a.total) * 100) : 0;
  const byId = useMemo(() => new Map(a.results.map((r) => [r.question_id, r])), [a.results]);
  const topics = useMemo(() => {
    const m = new Map<string, { right: number; total: number }>();
    for (const q of a.questions) for (const t of q.topics) {
      const s = m.get(t) ?? { right: 0, total: 0 };
      s.total += 1;
      s.right += byId.get(q.id)?.is_correct ? 1 : 0;
      m.set(t, s);
    }
    return [...m.entries()].sort((x, y) => x[1].right / x[1].total - y[1].right / y[1].total);
  }, [a, byId]);
  const weakest = topics.find(([, s]) => s.right / s.total < 0.6)?.[0];
  return (
    <div className="flex flex-col gap-6">
      <div className="card grid gap-6 p-6 md:grid-cols-[auto_1fr]">
        <div className="relative grid h-32 w-32 place-items-center">
          <svg viewBox="0 0 36 36" className="absolute inset-0 -rotate-90" aria-hidden>
            <circle cx="18" cy="18" r="15.9" fill="none" stroke="rgb(var(--line))" strokeWidth="3" />
            <circle cx="18" cy="18" r="15.9" fill="none" strokeWidth="3" strokeLinecap="round" strokeDasharray={`${pct} 100`}
                    stroke={pct >= 80 ? "rgb(var(--green))" : pct >= 50 ? "rgb(var(--sky))" : "rgb(var(--sun))"} />
          </svg>
          <div className="text-center">
            <div className="font-display text-3xl font-extrabold">{a.score}/{a.total}</div>
            <div className="font-mono text-xs text-muted">{pct}%</div>
          </div>
        </div>
        <div className="flex flex-col gap-3">
          <div>
            <div className="eyebrow">{a.course_code} · {a.course_title}</div>
            <h2 className="font-display text-2xl font-bold">{pct >= 80 ? "Excellent work" : pct >= 50 ? "Good effort" : "Keep practising"}</h2>
            <p className="text-sm text-muted">{a.explained_by_ai ? "Explanations for your mistakes were written by the AI tutor." : "Explanations come from the question bank."}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {topics.map(([t, s]) => (
              <span key={t} className={`rounded-full px-2.5 py-1 text-xs ${s.right / s.total < 0.6 ? "bg-soft-sun" : "bg-soft-green"}`}>{t} <span className="font-mono">{s.right}/{s.total}</span></span>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            {weakest && <Link to={`/student/quiz?course=${a.course_id}&topic=${encodeURIComponent(weakest)}`} className="inline-flex h-10 items-center gap-2 rounded-lg bg-brand-navy px-4 font-semibold text-white dark:bg-brand-sky dark:text-[#06101c]"><Target size={16} /> Practise {weakest}</Link>}
            <Button variant="secondary" onClick={onNew}><RotateCcw size={16} /> New quiz</Button>
          </div>
        </div>
      </div>
      <Panel title="Review answers">
        <ol className="flex flex-col gap-3">
          {a.questions.map((q, n) => {
            const r = byId.get(q.id);
            return (
              <li key={q.id} className={`rounded-xl border p-4 ${r?.is_correct ? "border-brand-green/40" : "border-danger/40"}`}>
                <div className="flex items-start gap-2">
                  {r?.is_correct ? <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-brand-green" /> : <XCircle size={18} className="mt-0.5 shrink-0 text-danger" />}
                  <p className="font-semibold"><span className="mr-1 font-mono text-sm text-muted">{n + 1}.</span>{q.body}</p>
                </div>
                <ul className="mt-2 grid gap-1 pl-6 text-sm sm:grid-cols-2">
                  {q.options.map((o) => (
                    <li key={o} className={`rounded-md px-2 py-1 ${o === r?.answer ? "bg-soft-green font-semibold" : o === r?.chosen ? "bg-danger/10 line-through decoration-danger/60" : "text-muted"}`}>{o}</li>
                  ))}
                </ul>
                {!r?.chosen && <p className="mt-1 pl-6 text-xs text-muted">Not answered.</p>}
                {r?.explanation && (
                  <p className="mt-2 rounded-lg bg-sunken px-3 py-2 pl-6 text-sm">{r.explanation}</p>
                )}
              </li>
            );
          })}
        </ol>
      </Panel>
    </div>
  );
}
