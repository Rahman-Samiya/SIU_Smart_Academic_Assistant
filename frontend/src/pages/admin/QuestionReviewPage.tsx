import { Check, Inbox, Pencil, Undo2 } from "lucide-react";
import { useState } from "react";
import { errorMessage } from "@/api/client";
import { useQuestions, type BankFilters, type QuestionItem } from "@/api/questions";
import { useRoutineAction } from "@/api/routine";
import { FilterBar, QuestionCard, QuestionDialog } from "@/components/questions";
import { EmptyState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { inputClass } from "@/components/ui/form";
import { Button, Modal, toast } from "@/components/ui/overlay";
import { Pagination, Tabs } from "@/components/ui/table";

export default function QuestionReviewPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Content" title="Question review"
                  description="Questions from teachers, past-paper imports and the AI wait here. Approved questions reach the bank, papers and student quizzes; sent-back ones return to the teacher with your note." />
      <Tabs tabs={[{ key: "pending", label: "Waiting for review" }, { key: "all", label: "All questions" }]}>
        {(tab) => <ReviewList key={tab} status={tab === "pending" ? "pending" : ""} />}
      </Tabs>
    </div>
  );
}

function ReviewList({ status }: { status: string }) {
  const [f, setF] = useState<BankFilters>({ page: 1, page_size: 20, status });
  const set = (p: Partial<BankFilters>) => setF((x) => ({ ...x, ...p }));
  const q = useQuestions(f, `review-${status}`);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [editing, setEditing] = useState<QuestionItem | null>(null);
  const [sendingBack, setSendingBack] = useState<number[] | null>(null);
  const bulk = useRoutineAction<{ ids: number[]; status: string; note?: string }, { updated: number }>("post", () => "/questions/review");
  const items = q.data?.items ?? [];

  async function decide(ids: number[], s: "approved" | "rejected", note?: string) {
    try {
      const r = await bulk.mutateAsync({ ids, status: s, note });
      toast.success(`${r.updated} question${r.updated === 1 ? "" : "s"} ${s === "approved" ? "approved" : "sent back"}.`);
      setPicked(new Set());
      setSendingBack(null);
    } catch (e) { toast.error(errorMessage(e)); }
  }

  return (
    <Panel title={status === "pending" ? "Waiting for review" : "Question bank"} meta={q.data ? `${q.data.total}` : undefined}>
      <FilterBar f={f} set={set} showStatus={status === ""} />
      {items.length > 0 && (
        <div className="sticky top-16 z-10 -mx-2 flex flex-wrap items-center gap-2 rounded-lg bg-surface/95 px-2 py-2 backdrop-blur">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="h-4 w-4 accent-[rgb(var(--sky))]" aria-label="Select all on this page"
                   checked={items.every((i) => picked.has(i.id))}
                   onChange={(e) => setPicked(e.target.checked ? new Set(items.map((i) => i.id)) : new Set())} />
            {picked.size ? `${picked.size} selected` : "Select all"}
          </label>
          <Button size="sm" disabled={!picked.size || bulk.isPending} onClick={() => decide([...picked], "approved")}><Check size={14} /> Approve</Button>
          <Button size="sm" variant="secondary" disabled={!picked.size || bulk.isPending} onClick={() => setSendingBack([...picked])}><Undo2 size={14} /> Send back</Button>
        </div>
      )}
      {q.isLoading ? <Skeleton className="h-60" /> : items.length === 0 ? (
        <EmptyState icon={<Inbox size={28} />} title={status === "pending" ? "Nothing to review" : "No questions match"}>
          {status === "pending" ? "New questions from teachers and the AI appear here." : "Try other filters."}
        </EmptyState>
      ) : (
        <div className="flex flex-col gap-3">
          {items.map((item) => (
            <QuestionCard key={item.id} q={item} revealDefault selected={picked.has(item.id)}
                          onSelect={(on) => setPicked((s) => { const n = new Set(s); if (on) n.add(item.id); else n.delete(item.id); return n; })}
                          actions={<>
                            <span className="mr-1 text-xs text-muted">{item.uploaded_by ?? "AI quiz"}</span>
                            <Button size="sm" variant="ghost" aria-label={`Edit question ${item.id}`} onClick={() => setEditing(item)}><Pencil size={14} /></Button>
                            {item.status !== "approved" && <Button size="sm" variant="ghost" onClick={() => decide([item.id], "approved")}><Check size={14} /> Approve</Button>}
                            {item.status !== "rejected" && <Button size="sm" variant="ghost" onClick={() => setSendingBack([item.id])}><Undo2 size={14} /> Send back</Button>}
                          </>} />
          ))}
          {q.data && <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => set({ page: p })} />}
        </div>
      )}
      <QuestionDialog open={editing !== null} editing={editing} courseId={null} onClose={() => setEditing(null)} />
      <SendBackDialog ids={sendingBack} busy={bulk.isPending} onCancel={() => setSendingBack(null)} onConfirm={(note) => decide(sendingBack!, "rejected", note)} />
    </Panel>
  );
}

function SendBackDialog({ ids, busy, onCancel, onConfirm }: { ids: number[] | null; busy: boolean; onCancel: () => void; onConfirm: (note: string) => void }) {
  const [note, setNote] = useState("");
  if (!ids) return null;
  return (
    <Modal open onClose={onCancel} title={`Send back ${ids.length} question${ids.length > 1 ? "s" : ""}?`}
           description="The teacher sees your note and can fix the question and resubmit it."
           footer={<>
             <Button variant="ghost" onClick={onCancel}>Cancel</Button>
             <Button disabled={busy} onClick={() => onConfirm(note)}>{busy ? "Sending…" : "Send back"}</Button>
           </>}>
      <label className="flex flex-col gap-1.5 text-sm font-semibold" htmlFor="sb-note">Note for the teacher
        <textarea id="sb-note" rows={3} maxLength={255} className={`${inputClass} h-auto py-2 font-normal`} value={note}
                  placeholder="e.g. Two options are correct; please fix option (c)." onChange={(e) => setNote(e.target.value)} />
      </label>
    </Modal>
  );
}
