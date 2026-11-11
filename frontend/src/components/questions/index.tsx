import { AlertTriangle, Bookmark, BookmarkCheck, CheckCircle2, Copy, Eye, EyeOff, Plus, Sparkles, Trash2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { errorMessage } from "@/api/client";
import {
  LEVEL_TONE, QEXAM_LABEL, QTYPE_LABEL, STATUS_TONE_Q, useAIStatus, useFacets, useQuestionCourses, useQuestions,
  type BankFilters, type Level, type QType, type QuestionDraft, type QuestionItem,
} from "@/api/questions";
import { useRoutineAction } from "@/api/routine";
import { Badge, EmptyState, Skeleton } from "@/components/ui";
import { Field, inputClass, SearchInput, Select } from "@/components/ui/form";
import { Button, Modal, toast } from "@/components/ui/overlay";
import { Pagination } from "@/components/ui/table";

/* ------------------------------------------------------------ AI status --- */

export function AIStatusNote({ compact = false }: { compact?: boolean }) {
  const s = useAIStatus().data;
  if (!s) return null;
  return s.enabled ? (
    <span className="inline-flex items-center gap-1.5 font-mono text-xs text-muted"><Sparkles size={13} className="text-brand-sun" /> AI ready · {s.model}</span>
  ) : (
    <div className={`flex items-start gap-2 rounded-lg bg-soft-sun px-3 py-2 text-sm ${compact ? "" : "max-w-[70ch]"}`} role="status">
      <AlertTriangle size={16} className="mt-0.5 shrink-0" />
      <span>AI features are off on this server: add <code className="font-mono">ANTHROPIC_API_KEY</code> to the <code className="font-mono">.env</code> file and restart the backend. Everything else works without it.</span>
    </div>
  );
}

/* --------------------------------------------------------- Question card --- */

export function QuestionCard({ q, actions, revealDefault = false, selected, onSelect }: {
  q: QuestionItem; actions?: ReactNode; revealDefault?: boolean; selected?: boolean; onSelect?: (v: boolean) => void;
}) {
  const [reveal, setReveal] = useState(revealDefault);
  const hasAnswer = Boolean(q.answer || q.solution);
  return (
    <article className={`flex gap-3 rounded-xl border p-4 transition ${selected ? "border-brand-sky bg-soft-sky/40" : "border-line"}`}>
      {onSelect && (
        <input type="checkbox" checked={Boolean(selected)} onChange={(e) => onSelect(e.target.checked)} aria-label={`Select question ${q.id}`}
               className="mt-1 h-4 w-4 shrink-0 accent-[rgb(var(--sky))]" />
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-mono text-xs font-semibold">{q.course_code}</span>
          <Badge tone="neutral">{QTYPE_LABEL[q.q_type]}</Badge>
          <Badge tone={LEVEL_TONE[q.difficulty]}>{q.difficulty}</Badge>
          <span className="font-mono text-[0.7rem] text-muted">{QEXAM_LABEL[q.exam_type]}{q.exam_year ? ` ${q.exam_year}` : ""}{q.marks ? ` · ${q.marks} marks` : ""}</span>
          {q.status !== "approved" && <Badge tone={STATUS_TONE_Q[q.status]}>{q.status}</Badge>}
          {q.source === "ai" && <Badge tone="sun"><Sparkles size={10} /> AI</Badge>}
          <span className="ml-auto font-mono text-[0.65rem] text-muted">#{q.id}</span>
        </div>
        <p className="whitespace-pre-line text-[0.97rem] leading-relaxed">{q.body}</p>
        {q.options && (
          <ol className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-2">
            {q.options.map((o, i) => (
              <li key={o} className={`rounded-md px-2 py-1 ${reveal && o === q.answer ? "bg-soft-green font-semibold" : "bg-sunken/60"}`}>
                <span className="mr-1.5 font-mono text-xs text-muted">({String.fromCharCode(97 + i)})</span>{o}
              </li>
            ))}
          </ol>
        )}
        {reveal && hasAnswer && (
          <div className="rounded-lg border-l-[3px] border-brand-green bg-soft-green/50 px-3 py-2 text-sm">
            {q.answer && !q.options && <p className="whitespace-pre-line"><span className="font-semibold">Answer: </span>{q.answer}</p>}
            {q.solution && <p className="whitespace-pre-line text-muted">{q.solution}</p>}
          </div>
        )}
        {q.review_note && q.status === "rejected" && <p className="text-sm text-danger">Review note: {q.review_note}</p>}
        {q.similar.length > 0 && (
          <p className="flex items-start gap-1.5 text-xs text-muted"><Copy size={12} className="mt-0.5" />
            Looks like #{q.similar.map((s) => `${s.id} (${Math.round(s.score * 100)}%)`).join(", #")}</p>
        )}
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          {q.chapter && !q.topics.includes(q.chapter) && <span className="text-xs text-muted">{q.chapter}</span>}
          {q.topics.map((t) => <span key={t} className="rounded-full bg-sunken px-2 py-0.5 text-[0.7rem]">{t}</span>)}
          <span className="ml-auto flex items-center gap-1">
            {hasAnswer && (
              <Button size="sm" variant="ghost" onClick={() => setReveal((r) => !r)}>
                {reveal ? <EyeOff size={14} /> : <Eye size={14} />} {reveal ? "Hide answer" : "Answer"}
              </Button>
            )}
            {actions}
          </span>
        </div>
      </div>
    </article>
  );
}

export function BookmarkButton({ q }: { q: QuestionItem }) {
  const toggle = useRoutineAction<void, { bookmarked: boolean }>("post", () => `/questions/${q.id}/bookmark`);
  return (
    <Button size="sm" variant="ghost" aria-pressed={q.bookmarked} aria-label={q.bookmarked ? "Remove bookmark" : "Bookmark"}
            onClick={() => toggle.mutate(undefined, { onError: (e) => toast.error(errorMessage(e)) })}>
      {q.bookmarked ? <BookmarkCheck size={15} className="text-brand-sun" /> : <Bookmark size={15} />}
    </Button>
  );
}

/* --------------------------------------------------------------- Filters --- */

export function FilterBar({ f, set, showStatus = false }: { f: BankFilters; set: (p: Partial<BankFilters>) => void; showStatus?: boolean }) {
  const courses = useQuestionCourses().data ?? [];
  const facets = useFacets(f.course_id).data;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <SearchInput value={f.q ?? ""} onChange={(v) => set({ q: v, page: 1 })} placeholder="Search questions (e.g. deadlock)" />
        <Select id="f-course" aria-label="Course" value={f.course_id ?? ""} className="sm:w-60" placeholder="All courses"
                onChange={(v) => set({ course_id: v ? Number(v) : null, topic: "", year: null, page: 1 })}
                options={courses.map((c) => ({ value: c.id, label: `${c.code} · ${c.title}` }))} />
        <Select id="f-type" aria-label="Type" value={f.q_type ?? ""} className="sm:w-32" placeholder="Any type"
                onChange={(v) => set({ q_type: v, page: 1 })} options={(["mcq", "short", "long"] as QType[]).map((t) => ({ value: t, label: QTYPE_LABEL[t] }))} />
        <Select id="f-exam" aria-label="Exam" value={f.exam_type ?? ""} className="sm:w-36" placeholder="Any exam"
                onChange={(v) => set({ exam_type: v, page: 1 })} options={Object.entries(QEXAM_LABEL).map(([value, label]) => ({ value, label }))} />
        <Select id="f-year" aria-label="Year" value={f.year ?? ""} className="sm:w-28" placeholder="Any year"
                onChange={(v) => set({ year: v ? Number(v) : null, page: 1 })} options={(facets?.years ?? []).map((y) => ({ value: y, label: String(y) }))} />
        <Select id="f-level" aria-label="Difficulty" value={f.difficulty ?? ""} className="sm:w-32" placeholder="Any level"
                onChange={(v) => set({ difficulty: v, page: 1 })} options={(["easy", "medium", "hard"] as Level[]).map((d) => ({ value: d, label: d }))} />
        {showStatus && (
          <Select id="f-status" aria-label="Status" value={f.status ?? ""} className="sm:w-32" placeholder="Any status"
                  onChange={(v) => set({ status: v, page: 1 })} options={["pending", "approved", "rejected"].map((s) => ({ value: s, label: s }))} />
        )}
      </div>
      {facets && facets.topics.length > 0 && (
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Topics">
          {facets.topics.slice(0, 18).map((t) => {
            const on = f.topic === t.name;
            return (
              <button key={t.name} aria-pressed={on} onClick={() => set({ topic: on ? "" : t.name, page: 1 })}
                      className={`rounded-full border px-2.5 py-0.5 text-xs transition ${on ? "border-brand-sky bg-soft-sky font-semibold" : "border-line text-muted hover:text-ink"}`}>
                {t.name} <span className="font-mono">{t.count}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** Search + list + pagination, used by students and teachers. */
export function BankBrowser({ initial = {}, actions, emptyText, filterKey = "bank", showStatus = false }: {
  initial?: BankFilters; actions?: (q: QuestionItem) => ReactNode; emptyText?: ReactNode; filterKey?: string; showStatus?: boolean;
}) {
  const [f, setF] = useState<BankFilters>({ page: 1, page_size: 15, ...initial });
  const set = (p: Partial<BankFilters>) => setF((x) => ({ ...x, ...p }));
  const q = useQuestions(f, filterKey);
  return (
    <div className="flex flex-col gap-4">
      <FilterBar f={f} set={set} showStatus={showStatus} />
      {q.isLoading ? <Skeleton className="h-60" /> : q.data && q.data.items.length > 0 ? (
        <>
          <p className="font-mono text-xs text-muted">{q.data.total} question{q.data.total === 1 ? "" : "s"}</p>
          <div className={`flex flex-col gap-3 transition-opacity ${q.isFetching ? "opacity-70" : ""}`}>
            {q.data.items.map((item) => <QuestionCard key={item.id} q={item} actions={actions?.(item)} />)}
          </div>
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => set({ page: p })} />
        </>
      ) : (
        <EmptyState icon={<CheckCircle2 size={28} />} title="No questions match">{emptyText ?? "Try another course, topic or search."}</EmptyState>
      )}
    </div>
  );
}

/* ---------------------------------------------------------- Edit fields --- */

export interface EditableQuestion {
  q_type: QType; body: string; options: string[] | null; answer: string | null; solution: string | null;
  marks: number | null; difficulty: Level; chapter: string | null; topics: string[];
}

export function QuestionFields({ value, onChange, idPrefix }: { value: EditableQuestion; onChange: (v: EditableQuestion) => void; idPrefix: string }) {
  const v = value;
  const set = (p: Partial<EditableQuestion>) => onChange({ ...v, ...p });
  const options = v.options ?? ["", "", "", ""];
  const [topicText, setTopicText] = useState(v.topics.join(", "));
  useEffect(() => setTopicText(v.topics.join(", ")), [v.topics]);
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
      <Field id={`${idPrefix}-type`} label="Type">
        <Select id={`${idPrefix}-type`} value={v.q_type} onChange={(t) => set({ q_type: t as QType, options: t === "mcq" ? options : null })}
                options={(["mcq", "short", "long"] as QType[]).map((t) => ({ value: t, label: QTYPE_LABEL[t] }))} />
      </Field>
      <Field id={`${idPrefix}-level`} label="Difficulty">
        <Select id={`${idPrefix}-level`} value={v.difficulty} onChange={(d) => set({ difficulty: d as Level })}
                options={(["easy", "medium", "hard"] as Level[]).map((d) => ({ value: d, label: d }))} />
      </Field>
      <Field id={`${idPrefix}-marks`} label="Marks">
        <input id={`${idPrefix}-marks`} type="number" min={0} max={100} step={0.5} className={inputClass} value={v.marks ?? ""}
               onChange={(e) => set({ marks: e.target.value === "" ? null : Number(e.target.value) })} />
      </Field>
      <Field id={`${idPrefix}-body`} label="Question" required className="sm:col-span-3">
        <textarea id={`${idPrefix}-body`} rows={3} className={`${inputClass} h-auto py-2`} value={v.body} onChange={(e) => set({ body: e.target.value })} />
      </Field>
      {v.q_type === "mcq" && (
        <fieldset className="flex flex-col gap-2 sm:col-span-3">
          <legend className="mb-1.5 text-sm font-semibold">Options <span className="font-normal text-muted">(pick the correct one)</span></legend>
          {options.map((o, i) => (
            <div key={i} className="flex items-center gap-2">
              <input type="radio" name={`${idPrefix}-correct`} aria-label={`Option ${String.fromCharCode(97 + i)} is correct`}
                     checked={Boolean(o) && o === v.answer} onChange={() => set({ answer: o })} className="h-4 w-4 accent-[rgb(var(--green))]" />
              <span className="w-5 font-mono text-xs text-muted">({String.fromCharCode(97 + i)})</span>
              <input aria-label={`Option ${String.fromCharCode(97 + i)}`} className={inputClass} value={o}
                     onChange={(e) => {
                       const next = options.map((x, j) => (j === i ? e.target.value : x));
                       set({ options: next, answer: v.answer === o ? e.target.value : v.answer });
                     }} />
              <button type="button" className="rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger disabled:opacity-30" disabled={options.length <= 2}
                      aria-label={`Remove option ${String.fromCharCode(97 + i)}`} onClick={() => set({ options: options.filter((_, j) => j !== i) })}><Trash2 size={15} /></button>
            </div>
          ))}
          {options.length < 6 && <Button size="sm" variant="ghost" className="self-start" onClick={() => set({ options: [...options, ""] })}><Plus size={14} /> Option</Button>}
        </fieldset>
      )}
      {v.q_type !== "mcq" && (
        <Field id={`${idPrefix}-answer`} label="Model answer / marking points" className="sm:col-span-3">
          <textarea id={`${idPrefix}-answer`} rows={2} className={`${inputClass} h-auto py-2`} value={v.answer ?? ""} onChange={(e) => set({ answer: e.target.value })} />
        </Field>
      )}
      <Field id={`${idPrefix}-solution`} label="Explanation (shown after a quiz)" className="sm:col-span-3">
        <textarea id={`${idPrefix}-solution`} rows={2} className={`${inputClass} h-auto py-2`} value={v.solution ?? ""} onChange={(e) => set({ solution: e.target.value })} />
      </Field>
      <Field id={`${idPrefix}-chapter`} label="Chapter">
        <input id={`${idPrefix}-chapter`} className={inputClass} value={v.chapter ?? ""} onChange={(e) => set({ chapter: e.target.value })} />
      </Field>
      <Field id={`${idPrefix}-topics`} label="Topics" hint="Comma separated" className="sm:col-span-2">
        <input id={`${idPrefix}-topics`} className={inputClass} value={topicText} onChange={(e) => setTopicText(e.target.value)}
               onBlur={() => set({ topics: topicText.split(",").map((t) => t.trim()).filter(Boolean) })} />
      </Field>
    </div>
  );
}

export const blankQuestion = (): EditableQuestion => ({
  q_type: "mcq", body: "", options: ["", "", "", ""], answer: null, solution: null, marks: 1, difficulty: "medium", chapter: null, topics: [],
});

/** Create or edit one question in a dialog. */
export function QuestionDialog({ open, onClose, editing, courseId, onSaved }: {
  open: boolean; onClose: () => void; editing: QuestionItem | null; courseId: number | null; onSaved?: () => void;
}) {
  const courses = useQuestionCourses().data ?? [];
  const [value, setValue] = useState<EditableQuestion>(blankQuestion());
  const [course, setCourse] = useState<number | null>(courseId);
  const [exam, setExam] = useState<{ exam_type: string; exam_year: number | null }>({ exam_type: "mid", exam_year: new Date().getFullYear() });
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setError(null);
    if (editing) {
      setValue({ q_type: editing.q_type, body: editing.body, options: editing.options, answer: editing.answer, solution: editing.solution,
                 marks: editing.marks, difficulty: editing.difficulty, chapter: editing.chapter, topics: editing.topics });
      setExam({ exam_type: editing.exam_type, exam_year: editing.exam_year });
      setCourse(editing.course_id);
    } else {
      setValue(blankQuestion());
      setCourse(courseId ?? courses[0]?.id ?? null);
    }
  }, [open, editing, courseId]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = useRoutineAction<object, QuestionItem>(editing ? "patch" : "post", () => (editing ? `/questions/${editing.id}` : "/questions"));
  const body = () => {
    const v = { ...value, options: value.q_type === "mcq" ? (value.options ?? []).filter((o) => o.trim()) : null };
    return editing ? { ...v, ...exam } : { ...v, ...exam, course_id: course };
  };
  return (
    <Modal open={open} onClose={onClose} size="lg" title={editing ? `Edit question #${editing.id}` : "Add a question"}
           description={editing ? undefined : "Your question goes to the academic office for review before students see it."}
           footer={<>
             <Button variant="ghost" onClick={onClose}>Cancel</Button>
             <Button disabled={save.isPending} onClick={async () => {
               setError(null);
               try { await save.mutateAsync(body()); toast.success(editing ? "Question saved." : "Question added for review."); onSaved?.(); onClose(); }
               catch (e) { setError(errorMessage(e)); }
             }}>{save.isPending ? "Saving…" : "Save"}</Button>
           </>}>
      <div className="flex flex-col gap-4">
        {error && <p className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">{error}</p>}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Field id="qd-course" label="Course" required>
            <Select id="qd-course" value={course ?? ""} disabled={Boolean(editing)} onChange={(v) => setCourse(Number(v))}
                    options={courses.map((c) => ({ value: c.id, label: c.code }))} />
          </Field>
          <Field id="qd-exam" label="Exam">
            <Select id="qd-exam" value={exam.exam_type} onChange={(v) => setExam((x) => ({ ...x, exam_type: v }))}
                    options={Object.entries(QEXAM_LABEL).map(([value, label]) => ({ value, label }))} />
          </Field>
          <Field id="qd-year" label="Year">
            <input id="qd-year" type="number" min={1990} max={2100} className={inputClass} value={exam.exam_year ?? ""}
                   onChange={(e) => setExam((x) => ({ ...x, exam_year: e.target.value ? Number(e.target.value) : null }))} />
          </Field>
        </div>
        <QuestionFields value={value} onChange={setValue} idPrefix="qd" />
      </div>
    </Modal>
  );
}

/* --------------------------------------------------------- Draft review --- */

/** Review AI drafts: edit inline, pick which to keep, then save. */
export function DraftReview({ drafts, onChange, picked, setPicked }: {
  drafts: QuestionDraft[]; onChange: (i: number, d: QuestionDraft) => void; picked: Set<number>; setPicked: (s: Set<number>) => void;
}) {
  const [editing, setEditing] = useState<number | null>(null);
  return (
    <ol className="flex flex-col gap-3">
      {drafts.map((d, i) => {
        const on = picked.has(i);
        const blocked = d.problems.length > 0;
        return (
          <li key={i} className={`flex gap-3 rounded-xl border p-4 ${blocked ? "border-danger/40 bg-danger/[0.03]" : on ? "border-brand-green/60 bg-soft-green/30" : "border-line"}`}>
            <input type="checkbox" checked={on} disabled={blocked} aria-label={`Keep draft ${i + 1}`}
                   onChange={(e) => { const s = new Set(picked); if (e.target.checked) s.add(i); else s.delete(i); setPicked(s); }}
                   className="mt-1 h-4 w-4 shrink-0 accent-[rgb(var(--green))]" />
            <div className="flex min-w-0 flex-1 flex-col gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-mono text-xs text-muted">Draft {i + 1}</span>
                <Badge tone="neutral">{QTYPE_LABEL[d.q_type]}</Badge>
                <Badge tone={LEVEL_TONE[d.difficulty]}>{d.difficulty}</Badge>
                {d.marks !== null && <span className="font-mono text-[0.7rem] text-muted">{d.marks} marks</span>}
                <Button size="sm" variant="ghost" className="ml-auto" onClick={() => setEditing(editing === i ? null : i)}>{editing === i ? "Done" : "Edit"}</Button>
              </div>
              {editing === i ? (
                <QuestionFields idPrefix={`dr${i}`} value={d}
                                onChange={(v) => onChange(i, { ...d, ...v, problems: validate(v), similar: d.similar })} />
              ) : (
                <>
                  <p className="whitespace-pre-line">{d.body}</p>
                  {d.options && (
                    <ol className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-2">
                      {d.options.map((o, j) => (
                        <li key={j} className={`rounded-md px-2 py-1 ${o === d.answer ? "bg-soft-green font-semibold" : "bg-sunken/60"}`}>
                          <span className="mr-1.5 font-mono text-xs text-muted">({String.fromCharCode(97 + j)})</span>{o}
                        </li>
                      ))}
                    </ol>
                  )}
                  {!d.options && d.answer && <p className="text-sm text-muted"><span className="font-semibold text-ink">Answer: </span>{d.answer}</p>}
                  {d.solution && <p className="text-sm text-muted">{d.solution}</p>}
                  <div className="flex flex-wrap gap-1.5">
                    {d.chapter && <span className="text-xs text-muted">{d.chapter}</span>}
                    {d.topics.map((t) => <span key={t} className="rounded-full bg-sunken px-2 py-0.5 text-[0.7rem]">{t}</span>)}
                  </div>
                </>
              )}
              {d.problems.map((p) => <p key={p} className="flex items-center gap-1.5 text-sm text-danger"><AlertTriangle size={14} /> {p}</p>)}
              {d.similar.length > 0 && (
                <p className="flex items-start gap-1.5 text-xs text-muted"><Copy size={12} className="mt-0.5" />
                  Similar to #{d.similar[0].id} ({Math.round(d.similar[0].score * 100)}%): “{d.similar[0].body.slice(0, 90)}…”</p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

/** The same checks the server makes, so fixing a draft unblocks it straight away. */
export function validate(v: EditableQuestion): string[] {
  const out: string[] = [];
  if (v.body.trim().length < 5) out.push("The question text is too short.");
  if (v.q_type === "mcq") {
    const opts = (v.options ?? []).map((o) => o.trim()).filter(Boolean);
    if (opts.length < 2) out.push("An MCQ needs at least 2 options.");
    if (new Set(opts.map((o) => o.toLowerCase())).size !== opts.length) out.push("MCQ options must be different from each other.");
    if (!v.answer || !opts.some((o) => o.toLowerCase() === v.answer!.trim().toLowerCase())) out.push("Pick the correct option.");
  }
  return out;
}
