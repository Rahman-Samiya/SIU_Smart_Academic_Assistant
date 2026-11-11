import { ArrowLeftRight, Download, FileStack, KeyRound, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, errorMessage } from "@/api/client";
import {
  LEVEL_TONE, QTYPE_LABEL, useFacets, usePaper, usePapers, useQuestionCourses, type Paper, type QType, type QuestionItem,
} from "@/api/questions";
import { downloadFile, useRoutineAction } from "@/api/routine";
import { QuestionCard } from "@/components/questions";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, inputClass, Select } from "@/components/ui/form";
import { Button, ConfirmDialog, Modal, toast } from "@/components/ui/overlay";
import { shortDate } from "@/lib/format";

interface Section { q_type: QType; count: number; marks_each: number }
const DEFAULT_SECTIONS: Section[] = [
  { q_type: "mcq", count: 5, marks_each: 1 }, { q_type: "short", count: 2, marks_each: 4 }, { q_type: "long", count: 2, marks_each: 10 },
];

export default function PaperBuilderPage() {
  const [params, setParams] = useSearchParams();
  const selected = Number(params.get("paper")) || null;
  const papers = usePapers();
  const select = (id: number | null) => {
    const p = new URLSearchParams(params);
    if (id) p.set("paper", String(id)); else p.delete("paper");
    setParams(p, { replace: true });
  };
  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Questions" title="Paper builder"
                  description="Set the sections, marks and difficulty mix. The builder picks approved questions from the bank for Set A and Set B with no question shared, the same difficulty spread, and the widest topic coverage." />
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[400px_1fr]">
        <div className="flex flex-col gap-6">
          <Blueprint onBuilt={(id) => select(id)} />
          <Panel title="Saved papers" meta={papers.data ? `${papers.data.length}` : undefined}>
            {papers.isLoading ? <Skeleton className="h-24" /> : papers.data && papers.data.length > 0 ? (
              <ul className="-mx-2 flex flex-col">
                {papers.data.map((p) => (
                  <li key={p.id}>
                    <button onClick={() => select(p.id)} aria-current={selected === p.id}
                            className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left ${selected === p.id ? "bg-soft-sky" : "hover:bg-sunken"}`}>
                      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-brand-navy font-display font-bold text-white dark:bg-sunken">{p.set_label}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-semibold">{p.title}</span>
                        <span className="font-mono text-[0.7rem] text-muted">{p.course_code} · {p.questions} questions · {p.total_marks} marks · {shortDate(p.created_at)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : <p className="text-sm text-muted">Papers you build are saved here.</p>}
          </Panel>
        </div>
        {selected ? <PaperView id={selected} onSelect={select} /> : (
          <Panel title="Paper">
            <EmptyState icon={<FileStack size={28} />} title="No paper selected">Build a paper, or pick one from your saved papers.</EmptyState>
          </Panel>
        )}
      </div>
    </div>
  );
}

function Blueprint({ onBuilt }: { onBuilt: (id: number) => void }) {
  const courses = useQuestionCourses().data ?? [];
  const [course, setCourse] = useState<number | null>(null);
  const courseId = course ?? courses[0]?.id ?? null;
  const facets = useFacets(courseId).data;
  const [title, setTitle] = useState("Mid-term Examination");
  const [duration, setDuration] = useState(90);
  const [sections, setSections] = useState<Section[]>(DEFAULT_SECTIONS);
  const [mix, setMix] = useState({ easy: 30, medium: 50, hard: 20 });
  const [topics, setTopics] = useState<string[]>([]);
  const [sets, setSets] = useState<1 | 2>(2);
  const [avoidRecent, setAvoidRecent] = useState(true);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setTopics([]), [courseId]);
  const build = useRoutineAction<void, Paper[]>("post", () => "/teacher/papers", {
    timeout: 60_000,
    body: () => ({ course_id: courseId, title, duration_min: duration, sections, ...mix, topics, sets, avoid_recent: avoidRecent }),
  });
  const total = sections.reduce((a, s) => a + s.count * s.marks_each, 0);
  const setSec = (i: number, p: Partial<Section>) => setSections((x) => x.map((s, j) => (j === i ? { ...s, ...p } : s)));
  const setLevel = (k: keyof typeof mix, v: number) => {
    // Keep the three at 100: the change is taken from (or given to) the medium share, then the others.
    const next = { ...mix, [k]: Math.max(0, Math.min(100, v)) };
    const others = (["medium", "easy", "hard"] as const).filter((x) => x !== k);
    let diff = 100 - (next.easy + next.medium + next.hard);
    for (const o of others) {
      const take = Math.max(-next[o], diff);
      next[o] += take;
      diff -= take;
    }
    setMix(next);
  };
  const available = (t: QType) => (facets?.counts[t] ?? 0);
  const unused = (["mcq", "short", "long"] as QType[]).filter((t) => !sections.some((s) => s.q_type === t));

  return (
    <Panel title="Blueprint">
      {error && <p className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">{error}</p>}
      <Field id="pb-course" label="Course">
        <Select id="pb-course" value={courseId ?? ""} onChange={(v) => setCourse(Number(v))} options={courses.map((c) => ({ value: c.id, label: `${c.code} · ${c.title}` }))} />
      </Field>
      <div className="grid grid-cols-[1fr_6.5rem] gap-3">
        <Field id="pb-title" label="Exam title">
          <input id="pb-title" className={inputClass} value={title} maxLength={180} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field id="pb-dur" label="Minutes">
          <input id="pb-dur" type="number" min={10} max={300} className={inputClass} value={duration} onChange={(e) => setDuration(Number(e.target.value))} />
        </Field>
      </div>
      <div className="flex flex-col gap-2">
        <span className="flex items-baseline justify-between text-sm font-semibold">Sections <span className="font-mono text-xs font-normal text-muted">full marks {total}</span></span>
        {sections.map((s, i) => (
          <div key={s.q_type} className="grid grid-cols-[5.5rem_1fr_1fr_auto] items-center gap-2">
            <span className="text-sm font-semibold">{QTYPE_LABEL[s.q_type]}</span>
            <label className="flex items-center gap-1.5 text-xs text-muted">
              <input aria-label={`${QTYPE_LABEL[s.q_type]} count`} type="number" min={1} max={60} className={`${inputClass} h-9`} value={s.count}
                     onChange={(e) => setSec(i, { count: Number(e.target.value) })} />×
            </label>
            <label className="flex items-center gap-1.5 text-xs text-muted">
              <input aria-label={`${QTYPE_LABEL[s.q_type]} marks each`} type="number" min={0.5} max={50} step={0.5} className={`${inputClass} h-9`} value={s.marks_each}
                     onChange={(e) => setSec(i, { marks_each: Number(e.target.value) })} />marks
            </label>
            <button className="rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger disabled:opacity-30" disabled={sections.length === 1}
                    aria-label={`Remove ${QTYPE_LABEL[s.q_type]} section`} onClick={() => setSections((x) => x.filter((_, j) => j !== i))}><Trash2 size={15} /></button>
            {facets && s.count * sets > available(s.q_type) && (
              <p className="col-span-4 -mt-1 text-xs text-danger">Only {available(s.q_type)} approved {QTYPE_LABEL[s.q_type]} questions in the bank for {s.count * sets} needed.</p>
            )}
          </div>
        ))}
        {unused.length > 0 && (
          <div className="flex gap-2">
            {unused.map((t) => <Button key={t} size="sm" variant="ghost" onClick={() => setSections((x) => [...x, { q_type: t, count: 2, marks_each: t === "mcq" ? 1 : t === "short" ? 4 : 10 }])}><Plus size={14} /> {QTYPE_LABEL[t]}</Button>)}
          </div>
        )}
      </div>
      <div className="flex flex-col gap-2">
        <span className="text-sm font-semibold">Difficulty mix</span>
        <div className="flex h-2.5 overflow-hidden rounded-full" aria-hidden>
          <span className="bg-brand-green" style={{ width: `${mix.easy}%` }} /><span className="bg-brand-sky" style={{ width: `${mix.medium}%` }} /><span className="bg-brand-sun" style={{ width: `${mix.hard}%` }} />
        </div>
        <div className="grid grid-cols-3 gap-2">
          {(["easy", "medium", "hard"] as const).map((k) => (
            <label key={k} className="flex flex-col gap-1 text-xs capitalize text-muted">{k} %
              <input type="number" min={0} max={100} step={5} className={`${inputClass} h-9`} value={mix[k]} onChange={(e) => setLevel(k, Number(e.target.value))} />
            </label>
          ))}
        </div>
      </div>
      {facets && facets.topics.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-semibold">Must cover <span className="font-normal text-muted">(optional)</span></span>
          <div className="flex flex-wrap gap-1.5">
            {facets.topics.slice(0, 20).map((t) => {
              const on = topics.includes(t.name);
              return (
                <button key={t.name} aria-pressed={on} onClick={() => setTopics((x) => (on ? x.filter((y) => y !== t.name) : [...x, t.name]))}
                        className={`rounded-full border px-2.5 py-0.5 text-xs ${on ? "border-brand-sky bg-soft-sky font-semibold" : "border-line text-muted"}`}>{t.name}</button>
              );
            })}
          </div>
        </div>
      )}
      <div className="grid grid-cols-2 gap-1 rounded-lg bg-sunken p-1" role="radiogroup" aria-label="Sets">
        {([1, 2] as const).map((n) => (
          <button key={n} role="radio" aria-checked={sets === n} onClick={() => setSets(n)}
                  className={`rounded-md py-1.5 text-sm font-semibold ${sets === n ? "bg-surface shadow" : "text-muted"}`}>{n === 1 ? "One set" : "Set A + Set B"}</button>
        ))}
      </div>
      <label className="flex items-start gap-3 text-sm">
        <input type="checkbox" checked={avoidRecent} onChange={(e) => setAvoidRecent(e.target.checked)} className="mt-1 h-4 w-4 accent-[rgb(var(--green))]" />
        <span>Skip questions used in a paper in the last 12 months</span>
      </label>
      <Button disabled={build.isPending || !courseId} onClick={async () => {
        setError(null);
        try {
          const made = await build.mutateAsync();
          toast.success(made.length > 1 ? "Set A and Set B built." : "Paper built.");
          onBuilt(made[0].id);
        } catch (e) { setError(errorMessage(e)); }
      }}><FileStack size={16} /> {build.isPending ? "Building…" : "Build paper"}</Button>
    </Panel>
  );
}

function PaperView({ id, onSelect }: { id: number; onSelect: (id: number | null) => void }) {
  const q = usePaper(id);
  const [swapping, setSwapping] = useState<QuestionItem | null>(null);
  const [deleting, setDeleting] = useState(false);
  const remove = useRoutineAction<void>("delete", () => `/teacher/papers/${id}`);
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  if (!p) return <Skeleton className="h-[60vh]" />;
  const dl = (path: string) => downloadFile(`/teacher/papers/${p.id}/${path}`, `${p.title}.pdf`).catch((e) => toast.error(errorMessage(e)));
  const groups: { type: QType; items: Paper["items"] }[] = [];
  for (const it of p.items) {
    if (!groups.length || groups[groups.length - 1].type !== it.question.q_type) groups.push({ type: it.question.q_type, items: [] });
    groups[groups.length - 1].items.push(it);
  }
  return (
    <Panel title={<span className="flex flex-wrap items-center gap-2">{p.title} <Badge tone="sky">Set {p.set_label}</Badge></span>}
           meta={`${p.course_code} · ${p.total_marks} marks · ${p.duration_min ?? "—"} min`}>
      <div className="flex flex-wrap items-center gap-2">
        {p.sibling_id && (
          <Button size="sm" variant="secondary" onClick={() => onSelect(p.sibling_id)}>
            <ArrowLeftRight size={14} /> Switch to Set {p.set_label === "A" ? "B" : "A"}
          </Button>
        )}
        <Button size="sm" variant="secondary" onClick={() => dl("paper.pdf")}><Download size={14} /> Question paper</Button>
        <Button size="sm" variant="secondary" onClick={() => dl("answer-key.pdf")}><KeyRound size={14} /> Answer key</Button>
        <button className="ml-auto rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger" aria-label="Delete this set" onClick={() => setDeleting(true)}><Trash2 size={16} /></button>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        {Object.entries(p.difficulty).map(([k, n]) => <span key={k}><Badge tone={LEVEL_TONE[k as keyof typeof LEVEL_TONE]}>{k}</Badge> {n}</span>)}
        <span>{p.topics.length} topics: {p.topics.join(", ")}</span>
      </div>
      {groups.map((g, gi) => (
        <section key={g.type} className="flex flex-col gap-2">
          <h3 className="flex items-baseline justify-between border-b border-line pb-1 font-semibold">
            Group {String.fromCharCode(65 + gi)}: {QTYPE_LABEL[g.type]}
            <span className="font-mono text-xs font-normal text-muted">{g.items.length} × {g.items[0].marks} = {g.items.reduce((a, i) => a + i.marks, 0)}</span>
          </h3>
          {g.items.map((it) => (
            <div key={it.question.id} className="flex gap-2">
              <span className="w-6 shrink-0 pt-4 text-right font-mono text-sm font-semibold">{it.position}.</span>
              <div className="min-w-0 flex-1">
                <QuestionCard q={it.question} actions={
                  <Button size="sm" variant="ghost" onClick={() => setSwapping(it.question)}><ArrowLeftRight size={14} /> Swap</Button>
                } />
              </div>
            </div>
          ))}
        </section>
      ))}
      <SwapDialog paper={p} question={swapping} onClose={() => setSwapping(null)} />
      <ConfirmDialog open={deleting} title={`Delete Set ${p.set_label}?`} confirmLabel="Delete" tone="danger" busy={remove.isPending}
                     message="The paper is removed. Its questions stay in the bank." onCancel={() => setDeleting(false)}
                     onConfirm={() => remove.mutate(undefined, {
                       onSuccess: () => { toast.success("Paper deleted."); setDeleting(false); onSelect(p.sibling_id); },
                       onError: (e) => toast.error(errorMessage(e)),
                     })} />
    </Panel>
  );
}

function SwapDialog({ paper, question, onClose }: { paper: Paper; question: QuestionItem | null; onClose: () => void }) {
  const [options, setOptions] = useState<QuestionItem[] | null>(null);
  const swap = useRoutineAction<number | null, Paper>("post", () => `/teacher/papers/${paper.id}/swap`, {
    body: (w) => ({ question_id: question!.id, with_question_id: w }),
  });
  useEffect(() => {
    if (!question) return;
    setOptions(null);
    api.get<QuestionItem[]>(`/teacher/papers/${paper.id}/candidates`, { params: { question_id: question.id } })
      .then((r) => setOptions(r.data)).catch((e) => { toast.error(errorMessage(e)); onClose(); });
  }, [question, paper.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!question) return null;
  const use = async (w: number | null) => {
    try { await swap.mutateAsync(w); toast.success("Question swapped."); onClose(); } catch (e) { toast.error(errorMessage(e)); }
  };
  return (
    <Modal open onClose={onClose} size="xl" title={`Replace question ${paper.items.find((i) => i.question.id === question.id)?.position ?? ""}`}
           description="Same type, approved, and not used in this paper or the other set. Same difficulty first.">
      {!options ? <Skeleton className="h-40" /> : options.length === 0 ? (
        <EmptyState icon={<ArrowLeftRight size={28} />} title="No replacement available">Add more {QTYPE_LABEL[question.q_type]} questions to the bank first.</EmptyState>
      ) : (
        <div className="flex flex-col gap-3">
          {options.map((o) => (
            <QuestionCard key={o.id} q={o} actions={<Button size="sm" disabled={swap.isPending} onClick={() => use(o.id)}>Use this</Button>} />
          ))}
        </div>
      )}
    </Modal>
  );
}
