import { FileUp, Pencil, Plus, Trash2, Wand2 } from "lucide-react";
import { useState } from "react";
import { api, errorMessage } from "@/api/client";
import {
  draftPayload, QEXAM_LABEL, useAIStatus, useQuestionCourses, type DraftsOut, type QuestionDraft, type QuestionItem, type SavedOut,
} from "@/api/questions";
import { useRoutineAction } from "@/api/routine";
import { AIStatusNote, BankBrowser, BookmarkButton, DraftReview, QuestionDialog } from "@/components/questions";
import { PageHeader, Panel } from "@/components/ui";
import { Field, inputClass, Select } from "@/components/ui/form";
import { Button, ConfirmDialog, toast } from "@/components/ui/overlay";
import { Tabs } from "@/components/ui/table";
import { useAuth } from "@/store/auth";

export default function TeacherQuestionBankPage() {
  const me = useAuth((s) => s.user)!;
  const [editing, setEditing] = useState<QuestionItem | null>(null);
  const [adding, setAdding] = useState(false);
  const [deleting, setDeleting] = useState<QuestionItem | null>(null);
  const remove = useRoutineAction<number>("delete", (id) => `/questions/${id}`);
  const mineEditable = (q: QuestionItem) => q.uploaded_by === me.full_name && q.status !== "approved";
  const actions = (q: QuestionItem) => (
    <>
      <BookmarkButton q={q} />
      {mineEditable(q) && <Button size="sm" variant="ghost" aria-label={`Edit question ${q.id}`} onClick={() => setEditing(q)}><Pencil size={14} /></Button>}
      {mineEditable(q) && <Button size="sm" variant="ghost" aria-label={`Delete question ${q.id}`} onClick={() => setDeleting(q)}><Trash2 size={14} /></Button>}
    </>
  );
  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Questions" title="Question bank"
                  description="Past questions by course, exam and year. Add your own one by one, or import a whole past paper and let the AI split it into questions. New questions are reviewed by the academic office."
                  actions={<Button onClick={() => setAdding(true)}><Plus size={16} /> Add question</Button>} />
      <Tabs tabs={[{ key: "bank", label: "Bank" }, { key: "mine", label: "My questions" }, { key: "import", label: "Import past paper" }]}>
        {(tab) => tab === "bank" ? (
          <BankBrowser actions={actions} filterKey="teacher-bank" />
        ) : tab === "mine" ? (
          <BankBrowser initial={{ mine: true }} actions={actions} filterKey="teacher-mine" showStatus
                       emptyText="Questions you add or import appear here with their review status." />
        ) : <ImportPaper />}
      </Tabs>
      <QuestionDialog open={adding || editing !== null} editing={editing} courseId={null} onClose={() => { setAdding(false); setEditing(null); }} />
      <ConfirmDialog open={deleting !== null} title="Delete this question?" confirmLabel="Delete" tone="danger" busy={remove.isPending}
                     message={deleting?.body.slice(0, 160)} onCancel={() => setDeleting(null)}
                     onConfirm={() => remove.mutate(deleting!.id, {
                       onSuccess: () => { toast.success("Question deleted."); setDeleting(null); },
                       onError: (e) => { toast.error(errorMessage(e)); setDeleting(null); },
                     })} />
    </div>
  );
}

/** Paste a past paper or upload its PDF; the AI splits it into questions for review. */
function ImportPaper() {
  const ai = useAIStatus().data;
  const courses = useQuestionCourses().data ?? [];
  const [course, setCourse] = useState<number | null>(null);
  const [examType, setExamType] = useState("final");
  const [year, setYear] = useState<number>(new Date().getFullYear() - 1);
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<DraftsOut | null>(null);
  const [drafts, setDrafts] = useState<QuestionDraft[]>([]);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const save = useRoutineAction<void, SavedOut>("post", () => "/questions/drafts", {
    body: () => ({ course_id: courseId, exam_type: examType, exam_year: year, source: "upload",
                   questions: [...picked].sort((a, b) => a - b).map((i) => draftPayload(drafts[i])) }),
  });
  const courseId = course ?? courses[0]?.id ?? null;

  async function extract() {
    if (!courseId) return;
    setBusy(true);
    try {
      const form = new FormData();
      form.append("course_id", String(courseId));
      if (text.trim()) form.append("text", text);
      if (file) form.append("file", file);
      const { data } = await api.post<DraftsOut>("/questions/ai/extract", form, { timeout: 5 * 60_000 });
      setResult(data);
      setDrafts(data.drafts);
      setPicked(new Set(data.drafts.flatMap((d, i) => (d.problems.length ? [] : [i]))));
      toast.success(`Found ${data.drafts.length} question${data.drafts.length === 1 ? "" : "s"}. Check them, then save.`);
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  }

  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[380px_1fr]">
      <Panel title="Past paper" meta="AI extraction">
        <AIStatusNote compact />
        <Field id="ip-course" label="Course">
          <Select id="ip-course" value={courseId ?? ""} onChange={(v) => setCourse(Number(v))} options={courses.map((c) => ({ value: c.id, label: `${c.code} · ${c.title}` }))} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field id="ip-exam" label="Exam">
            <Select id="ip-exam" value={examType} onChange={setExamType} options={Object.entries(QEXAM_LABEL).map(([value, label]) => ({ value, label }))} />
          </Field>
          <Field id="ip-year" label="Year">
            <input id="ip-year" type="number" min={1990} max={2100} className={inputClass} value={year} onChange={(e) => setYear(Number(e.target.value))} />
          </Field>
        </div>
        <Field id="ip-file" label="PDF of the paper" hint="Up to 10 MB. Scanned papers work too.">
          <input id="ip-file" type="file" accept="application/pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                 className="text-sm file:mr-3 file:rounded-lg file:border file:border-line file:bg-surface file:px-3 file:py-1.5 file:font-semibold" />
        </Field>
        <Field id="ip-text" label="…or paste the questions">
          <textarea id="ip-text" rows={7} className={`${inputClass} h-auto py-2 font-mono text-sm`} value={text} onChange={(e) => setText(e.target.value)}
                    placeholder={"1. (a) Define deadlock. [2]\n   (b) Explain the Banker's algorithm. [5]"} />
        </Field>
        <Button onClick={extract} disabled={busy || !ai?.enabled || (!text.trim() && !file)}>
          <FileUp size={16} /> {busy ? "Reading the paper…" : "Extract questions"}
        </Button>
      </Panel>
      <Panel title="Questions found" meta={result ? `${drafts.length} found · ${picked.size} selected` : undefined}>
        {!result ? (
          <p className="flex items-center gap-2 text-sm text-muted"><Wand2 size={16} /> Extracted questions appear here for you to check, edit and save.</p>
        ) : (
          <>
            <DraftReview drafts={drafts} picked={picked} setPicked={setPicked}
                         onChange={(i, d) => setDrafts((x) => x.map((y, j) => (j === i ? d : y)))} />
            <Button className="self-start" disabled={picked.size === 0 || save.isPending} onClick={async () => {
              try {
                const r = await save.mutateAsync();
                toast.success(`${r.saved} question${r.saved === 1 ? "" : "s"} sent for review${r.skipped_duplicates ? `; ${r.skipped_duplicates} already in the bank` : ""}.`);
                setResult(null); setDrafts([]); setPicked(new Set()); setText(""); setFile(null);
              } catch (e) { toast.error(errorMessage(e)); }
            }}>Save {picked.size} to the bank</Button>
          </>
        )}
      </Panel>
    </div>
  );
}
