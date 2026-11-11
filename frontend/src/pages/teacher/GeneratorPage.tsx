import { Cpu, Sparkles, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { errorMessage } from "@/api/client";
import {
  draftPayload, QEXAM_LABEL, QTYPE_LABEL, useAIStatus, useFacets, useQuestionCourses, type DraftsOut, type Level, type QType,
  type QuestionDraft, type SavedOut,
} from "@/api/questions";
import { useRoutineAction } from "@/api/routine";
import { AIStatusNote, DraftReview } from "@/components/questions";
import { PageHeader, Panel } from "@/components/ui";
import { Field, inputClass, Select } from "@/components/ui/form";
import { Button, toast } from "@/components/ui/overlay";

export default function GeneratorPage() {
  const ai = useAIStatus().data;
  const courses = useQuestionCourses().data ?? [];
  const [course, setCourse] = useState<number | null>(null);
  const courseId = course ?? courses[0]?.id ?? null;
  const facets = useFacets(courseId).data;
  const [topic, setTopic] = useState("");
  const [chapter, setChapter] = useState("");
  const [qType, setQType] = useState<QType>("mcq");
  const [level, setLevel] = useState<Level>("medium");
  const [count, setCount] = useState(5);
  const [marks, setMarks] = useState<number | "">("");
  const [language, setLanguage] = useState<"en" | "bn">("en");
  const [notes, setNotes] = useState("");
  const [examType, setExamType] = useState("practice");
  const [result, setResult] = useState<DraftsOut | null>(null);
  const [drafts, setDrafts] = useState<QuestionDraft[]>([]);
  const [picked, setPicked] = useState<Set<number>>(new Set());

  const generate = useRoutineAction<void, DraftsOut>("post", () => "/questions/ai/generate", {
    timeout: 5 * 60_000,
    body: () => ({ course_id: courseId, topic, chapter: chapter || null, q_type: qType, difficulty: level, count,
                   marks: marks === "" ? null : marks, language, notes: notes || null }),
  });
  const save = useRoutineAction<void, SavedOut>("post", () => "/questions/drafts", {
    body: () => ({ course_id: courseId, exam_type: examType, exam_year: new Date().getFullYear(), source: "ai",
                   questions: [...picked].sort((a, b) => a - b).map((i) => draftPayload(drafts[i])) }),
  });
  useEffect(() => { setTopic(""); setChapter(""); }, [courseId]);

  async function run() {
    try {
      const r = await generate.mutateAsync();
      setResult(r);
      setDrafts(r.drafts);
      setPicked(new Set(r.drafts.flatMap((d, i) => (d.problems.length ? [] : [i]))));
    } catch (e) { toast.error(errorMessage(e)); }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Questions" title="AI question generator"
                  description="Describe what you need. Claude writes questions in your course's style, avoiding what's already in the bank. Nothing is saved until you choose which drafts to keep."
                  actions={<AIStatusNote />} />
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[380px_1fr]">
        <Panel title="What to write">
          <Field id="g-course" label="Course" required>
            <Select id="g-course" value={courseId ?? ""} onChange={(v) => setCourse(Number(v))}
                    options={courses.map((c) => ({ value: c.id, label: `${c.code} · ${c.title}` }))} />
          </Field>
          <Field id="g-topic" label="Topic" required hint="Pick one the bank knows, or type a new one.">
            <input id="g-topic" list="g-topics" className={inputClass} value={topic} maxLength={150}
                   placeholder="e.g. Deadlock avoidance" onChange={(e) => setTopic(e.target.value)} />
            <datalist id="g-topics">{facets?.topics.map((t) => <option key={t.name} value={t.name} />)}</datalist>
          </Field>
          <Field id="g-chapter" label="Chapter (optional)">
            <input id="g-chapter" list="g-chapters" className={inputClass} value={chapter} onChange={(e) => setChapter(e.target.value)} />
            <datalist id="g-chapters">{facets?.chapters.map((c) => <option key={c} value={c} />)}</datalist>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field id="g-type" label="Type">
              <Select id="g-type" value={qType} onChange={(v) => setQType(v as QType)} options={(["mcq", "short", "long"] as QType[]).map((t) => ({ value: t, label: QTYPE_LABEL[t] }))} />
            </Field>
            <Field id="g-level" label="Difficulty">
              <Select id="g-level" value={level} onChange={(v) => setLevel(v as Level)} options={(["easy", "medium", "hard"] as Level[]).map((d) => ({ value: d, label: d }))} />
            </Field>
            <Field id="g-count" label="How many">
              <input id="g-count" type="number" min={1} max={10} className={inputClass} value={count} onChange={(e) => setCount(Math.max(1, Math.min(10, Number(e.target.value))))} />
            </Field>
            <Field id="g-marks" label="Marks each">
              <input id="g-marks" type="number" min={0.5} max={50} step={0.5} className={inputClass} placeholder="auto" value={marks}
                     onChange={(e) => setMarks(e.target.value === "" ? "" : Number(e.target.value))} />
            </Field>
          </div>
          <div className="flex flex-col gap-1.5">
            <span className="text-sm font-semibold">Language</span>
            <div className="grid grid-cols-2 gap-1 rounded-lg bg-sunken p-1" role="radiogroup" aria-label="Language">
              {([["en", "English"], ["bn", "বাংলা"]] as const).map(([k, label]) => (
                <button key={k} role="radio" aria-checked={language === k} onClick={() => setLanguage(k)}
                        className={`rounded-md py-1.5 text-sm font-semibold ${language === k ? "bg-surface shadow" : "text-muted"}`}>{label}</button>
              ))}
            </div>
          </div>
          <Field id="g-notes" label="Instructions (optional)" hint="e.g. use a numeric example, focus on safe states">
            <textarea id="g-notes" rows={2} maxLength={500} className={`${inputClass} h-auto py-2`} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>
          <Button onClick={run} disabled={!ai?.enabled || generate.isPending || topic.trim().length < 2 || !courseId}>
            <Wand2 size={16} /> {generate.isPending ? "Writing questions…" : `Generate ${count} question${count > 1 ? "s" : ""}`}
          </Button>
        </Panel>

        <Panel title="Drafts" meta={result ? `${result.model} · ${result.seconds}s · ${result.input_tokens + result.output_tokens} tokens` : undefined}>
          {generate.isPending ? (
            <p className="flex items-center gap-2 text-sm text-muted"><Cpu size={16} className="animate-pulse text-brand-sky" /> Claude is writing {count} {QTYPE_LABEL[qType]} question{count > 1 ? "s" : ""}…</p>
          ) : !result ? (
            <p className="flex items-center gap-2 text-sm text-muted"><Sparkles size={16} /> Drafts appear here. Edit any of them, tick the ones to keep, then save.</p>
          ) : (
            <>
              <DraftReview drafts={drafts} picked={picked} setPicked={setPicked}
                           onChange={(i, d) => setDrafts((x) => x.map((y, j) => (j === i ? d : y)))} />
              <div className="flex flex-wrap items-end gap-3">
                <Field id="g-exam" label="Save as">
                  <Select id="g-exam" value={examType} onChange={setExamType} className="w-40"
                          options={Object.entries(QEXAM_LABEL).map(([value, label]) => ({ value, label }))} />
                </Field>
                <Button disabled={picked.size === 0 || save.isPending} onClick={async () => {
                  try {
                    const r = await save.mutateAsync();
                    toast.success(`${r.saved} question${r.saved === 1 ? "" : "s"} sent for review${r.skipped_duplicates ? `; ${r.skipped_duplicates} already in the bank` : ""}.`);
                    setDrafts((x) => x.filter((_, i) => !picked.has(i)));
                    setPicked(new Set());
                  } catch (e) { toast.error(errorMessage(e)); }
                }}>Save {picked.size} to the bank</Button>
                <Button variant="ghost" onClick={run} disabled={generate.isPending}>Generate again</Button>
              </div>
            </>
          )}
        </Panel>
      </div>
    </div>
  );
}
