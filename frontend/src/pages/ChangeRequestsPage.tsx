import { Check, GitPullRequestArrow, Plus, X } from "lucide-react";
import { useState } from "react";
import { errorMessage } from "@/api/client";
import { slotText, useChangeRequests, useMyRoutine, useRoutineAction, type ChangeRequest } from "@/api/routine";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, inputClass, Select } from "@/components/ui/form";
import { Button, Modal, toast } from "@/components/ui/overlay";
import { shortDate } from "@/lib/format";

const TONE = { pending: "sun", approved: "green", rejected: "danger" } as const;

/** Teachers send routine change requests; the academic office reviews them. */
export default function ChangeRequestsPage({ role }: { role: "admin" | "teacher" }) {
  const [filter, setFilter] = useState(role === "admin" ? "pending" : "");
  const q = useChangeRequests(role, filter || undefined);
  const [creating, setCreating] = useState(false);
  const [reviewing, setReviewing] = useState<{ cr: ChangeRequest; status: "approved" | "rejected" } | null>(null);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Schedule"
        title="Change requests"
        description={role === "admin"
          ? "Teachers' requests to move a class. Approve after you've moved it in a draft routine, or decline with a note."
          : "Ask the academic office to move one of your weekly classes."}
        actions={role === "teacher" ? <Button onClick={() => setCreating(true)}><Plus size={17} /> New request</Button> : (
          <Select id="cr-filter" aria-label="Status" value={filter} onChange={setFilter} className="w-40" placeholder="All requests"
                  options={[{ value: "pending", label: "Pending" }, { value: "approved", label: "Approved" }, { value: "rejected", label: "Declined" }]} />
        )}
      />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
        <Panel title={role === "admin" ? "Requests" : "My requests"} meta={q.data ? String(q.data.length) : undefined}>
          {q.isLoading ? <Skeleton className="h-40" /> : q.data && q.data.length > 0 ? (
            <ul className="flex flex-col divide-y divide-line">
              {q.data.map((cr) => (
                <li key={cr.id} className="flex flex-wrap items-start gap-4 py-3 first:pt-0 last:pb-0">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      {role === "admin" && <span className="font-semibold">{cr.teacher_name}</span>}
                      <span className="font-mono text-sm">{cr.class_text ?? "Class no longer in the routine"}</span>
                      <Badge tone={TONE[cr.status]}>{cr.status === "rejected" ? "declined" : cr.status}</Badge>
                    </div>
                    {cr.requested_text && <div className="text-sm">Wants: <strong>{cr.requested_text}</strong></div>}
                    <p className="text-sm text-muted">{cr.reason}</p>
                    {cr.review_note && <p className="mt-1 text-sm">Office: {cr.review_note}</p>}
                    <div className="mt-1 font-mono text-xs text-muted">{shortDate(cr.created_at)}</div>
                  </div>
                  {role === "admin" && cr.status === "pending" && (
                    <div className="flex gap-2">
                      <Button size="sm" variant="secondary" onClick={() => setReviewing({ cr, status: "rejected" })}><X size={14} /> Decline</Button>
                      <Button size="sm" onClick={() => setReviewing({ cr, status: "approved" })}><Check size={14} /> Approve</Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState icon={<GitPullRequestArrow size={28} />} title={filter === "pending" ? "No pending requests" : "No requests yet"} />
          )}
        </Panel>
      )}
      {role === "teacher" && <NewRequestDialog open={creating} onClose={() => setCreating(false)} />}
      {reviewing && <ReviewDialog {...reviewing} onClose={() => setReviewing(null)} />}
    </div>
  );
}

function NewRequestDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const routine = useMyRoutine("teacher");
  const [entry, setEntry] = useState("");
  const [day, setDay] = useState("");
  const [slot, setSlot] = useState("");
  const [reason, setReason] = useState("");
  const save = useRoutineAction<object>("post", () => "/teacher/change-requests");
  const r = routine.data;
  const close = () => { setEntry(""); setDay(""); setSlot(""); setReason(""); onClose(); };
  return (
    <Modal open={open} onClose={close} title="Ask to move a class"
           footer={<>
             <Button variant="ghost" onClick={close}>Cancel</Button>
             <Button disabled={!entry || reason.trim().length < 5 || save.isPending} onClick={async () => {
               try {
                 await save.mutateAsync({ routine_entry_id: Number(entry), requested_day: day ? Number(day) : null,
                                          requested_slot_id: slot ? Number(slot) : null, reason });
                 toast.success("Request sent to the academic office.");
                 close();
               } catch (e) { toast.error(errorMessage(e)); }
             }}>Send request</Button>
           </>}>
      {!r?.routine_id ? <p className="text-muted">There's no published routine yet.</p> : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field id="cr-entry" label="Class" required className="sm:col-span-2">
            <Select id="cr-entry" value={entry} onChange={setEntry} placeholder="Choose a class"
                    options={r.entries.map((e) => ({ value: e.id, label: `${e.course_code} · ${e.section_label} · ${r.days.find((d) => d.day === e.day)?.name} ${slotText(r.slots[e.start_index])}` }))} />
          </Field>
          <Field id="cr-day" label="Preferred day">
            <Select id="cr-day" value={day} onChange={setDay} placeholder="Any day" options={r.days.filter((d) => d.working).map((d) => ({ value: d.day, label: d.name }))} />
          </Field>
          <Field id="cr-slot" label="Preferred time">
            <Select id="cr-slot" value={slot} onChange={setSlot} placeholder="Any time" options={r.slots.map((s) => ({ value: s.id, label: slotText(s) }))} />
          </Field>
          <Field id="cr-reason" label="Reason" required className="sm:col-span-2">
            <textarea id="cr-reason" rows={3} className={`${inputClass} h-auto py-2`} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} />
          </Field>
        </div>
      )}
    </Modal>
  );
}

function ReviewDialog({ cr, status, onClose }: { cr: ChangeRequest; status: "approved" | "rejected"; onClose: () => void }) {
  const [note, setNote] = useState("");
  const save = useRoutineAction<object>("patch", () => `/admin/change-requests/${cr.id}`);
  return (
    <Modal open onClose={onClose} title={status === "approved" ? "Approve request" : "Decline request"}
           description={`${cr.teacher_name} · ${cr.class_text ?? ""}`}
           footer={<>
             <Button variant="ghost" onClick={onClose}>Cancel</Button>
             <Button variant={status === "approved" ? "primary" : "danger"} disabled={save.isPending} onClick={async () => {
               try { await save.mutateAsync({ status, review_note: note || null }); toast.success(`Request ${status === "approved" ? "approved" : "declined"}. The teacher was notified.`); onClose(); }
               catch (e) { toast.error(errorMessage(e)); }
             }}>{status === "approved" ? "Approve" : "Decline"}</Button>
           </>}>
      <Field id="cr-note" label="Note to the teacher">
        <input id="cr-note" className={inputClass} value={note} onChange={(e) => setNote(e.target.value)} maxLength={255}
               placeholder={status === "approved" ? "e.g. Moved to Monday 10:00 from next week." : "e.g. No free room at that time."} />
      </Field>
    </Modal>
  );
}
