import { AlertTriangle, ArrowLeft, CheckCircle2, Copy, Download, Lock, Send, Trash2, Unlock, Wrench } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { errorMessage } from "@/api/client";
import {
  downloadFile, slotText, useRoutineAction, useRoutineDetail, type Entry, type RoutineDetail, type RoutineSummary,
} from "@/api/routine";
import { busyCellsFor, TimetableGrid, type GridView } from "@/components/routine/TimetableGrid";
import { Badge, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, Select } from "@/components/ui/form";
import { Button, ConfirmDialog, Modal, toast } from "@/components/ui/overlay";
import { STATUS_TONE } from "./ClassRoutinePage";

const VIEWS: { key: GridView; label: string }[] = [
  { key: "section", label: "Section" }, { key: "teacher", label: "Teacher" }, { key: "room", label: "Room" },
];

export default function RoutineEditorPage() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const q = useRoutineDetail(id);
  const [view, setView] = useState<GridView>("section");
  const [key, setKey] = useState<number | null>(null);
  const [selected, setSelected] = useState<Entry | null>(null);
  const [confirm, setConfirm] = useState<"publish" | "delete" | null>(null);

  const move = useRoutineAction<{ entry: number; body: object }, RoutineDetail>("patch", (b) => `/admin/routines/${id}/entries/${b.entry}`, { body: (b) => b.body });
  const useAct = (path: string) => useRoutineAction<void, RoutineSummary>("post", () => `/admin/routines/${id}/${path}`, { timeout: 120_000, body: () => (path === "repair" ? { time_limit: 10 } : {}) });
  const approve = useAct("approve");
  const publish = useAct("publish");
  const repair = useAct("repair");
  const duplicate = useAct("duplicate");
  const remove = useRoutineAction<void>("delete", () => `/admin/routines/${id}`);

  const d = q.data;
  const options = useMemo(() => {
    if (!d) return [];
    const m = new Map<number, string>();
    for (const e of d.entries) {
      if (view === "section") m.set(e.section_id, e.section_label);
      else if (view === "teacher" && e.teacher_id) m.set(e.teacher_id, e.teacher_name ?? "");
      else if (view === "room") m.set(e.room_id, `Room ${e.room_code}`);
    }
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1])).map(([value, label]) => ({ value, label }));
  }, [d, view]);
  const active = key !== null && options.some((o) => o.value === key) ? key : options[0]?.value ?? null;
  const shown = (d?.entries ?? []).filter((e) => (view === "section" ? e.section_id : view === "teacher" ? e.teacher_id : e.room_id) === active);
  const errors = (d?.issues ?? []).filter((i) => i.severity === "error");
  const conflictIds = new Set(errors.flatMap((i) => i.entry_ids));
  const editable = d ? ["draft", "approved"].includes(d.routine.status) : false;

  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!d) return <Skeleton className="h-[70vh]" />;
  const r = d.routine;

  async function doMove(e: Entry, day: number, slotIndex: number, roomId?: number) {
    const slot = d!.slots[slotIndex];
    try {
      const res = await move.mutateAsync({ entry: e.id, body: { day, start_slot_id: slot.id, ...(roomId ? { room_id: roomId } : {}) } });
      const mine = new Set(res.issues.filter((i) => i.severity === "error").flatMap((i) => i.entry_ids));
      if (mine.has(e.id)) toast.error(`${e.course_code} now clashes. See the conflicts list.`);
      else toast.success(`${e.course_code} moved to ${d!.days.find((x) => x.day === day)?.name} ${slotText(slot)}.`);
    } catch (err) { toast.error(errorMessage(err)); }
  }

  async function run(action: ReturnType<typeof useAct>, done: (s: RoutineSummary) => void) {
    try { done(await action.mutateAsync()); } catch (err) { toast.error(errorMessage(err)); }
  }

  const focusIssue = (entryIds: number[]) => {
    const e = d.entries.find((x) => entryIds.includes(x.id));
    if (!e) return;
    setView("section");
    setKey(e.section_id);
  };

  return (
    <div className="flex flex-col gap-6">
      <Link to="/admin/class-routine" className="inline-flex items-center gap-1 self-start text-sm text-muted hover:text-ink">
        <ArrowLeft size={15} /> All routines
      </Link>
      <PageHeader
        eyebrow={`Class routine · variant ${r.variant}`}
        title={<span className="flex flex-wrap items-center gap-3">{r.name}<Badge tone={STATUS_TONE[r.status]}>{r.status}</Badge></span>}
        description={editable ? "Drag a class to another cell to move it. Click a class to change its room or lock it." : "Published and archived routines are read-only. Duplicate one to edit it."}
        actions={
          <>
            <Button variant="secondary" onClick={() => downloadFile(`/admin/routines/${id}/pdf?view=${view}${active ? `&key=${active}` : ""}`, "routine.pdf").catch((e) => toast.error(errorMessage(e)))}>
              <Download size={16} /> PDF
            </Button>
            <Button variant="secondary" onClick={() => downloadFile(`/admin/routines/${id}/pdf?view=${view}`, "routine.pdf").catch((e) => toast.error(errorMessage(e)))}>
              <Download size={16} /> All {view}s
            </Button>
            {errors.length > 0 && editable && (
              <Button variant="secondary" disabled={repair.isPending} onClick={() => run(repair, (s) => { toast.success(`Repaired copy saved: ${s.stats.moved} class(es) moved.`); navigate(`/admin/class-routine/${s.id}`); })}>
                <Wrench size={16} /> {repair.isPending ? "Repairing…" : "Repair clashes"}
              </Button>
            )}
            {!editable && (
              <Button variant="secondary" onClick={() => run(duplicate, (s) => { toast.success("Draft copy created."); navigate(`/admin/class-routine/${s.id}`); })}>
                <Copy size={16} /> Duplicate as draft
              </Button>
            )}
            {r.status === "draft" && (
              <Button variant="secondary" disabled={errors.length > 0 || approve.isPending} onClick={() => run(approve, () => toast.success("Routine approved."))}>
                <CheckCircle2 size={16} /> Approve
              </Button>
            )}
            {editable && (
              <Button disabled={errors.length > 0} onClick={() => setConfirm("publish")}><Send size={16} /> Publish</Button>
            )}
            {r.status !== "published" && (
              <button className="rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger" aria-label="Delete routine" onClick={() => setConfirm("delete")}><Trash2 size={18} /></button>
            )}
          </>
        }
      />

      <div className="grid grid-cols-1 gap-6 2xl:grid-cols-[1fr_320px]">
        <div className="flex min-w-0 flex-col gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex gap-1 rounded-lg bg-sunken p-1" role="radiogroup" aria-label="View by">
              {VIEWS.map((v) => (
                <button key={v.key} role="radio" aria-checked={view === v.key} onClick={() => { setView(v.key); setKey(null); }}
                        className={`rounded-md px-3 py-1.5 text-sm font-semibold ${view === v.key ? "bg-surface shadow" : "text-muted"}`}>{v.label}</button>
              ))}
            </div>
            <Select id="view-key" aria-label={`Choose ${view}`} value={active ?? ""} onChange={(v) => setKey(Number(v))} options={options} className="sm:w-56" />
            <span className="text-sm text-muted">{shown.length} classes this week</span>
          </div>
          <TimetableGrid
            days={d.days} slots={d.slots} entries={shown} view={view} conflictIds={conflictIds}
            editable={editable} blockedCells={busyCellsFor(d.entries)} onMove={(e, day, si) => doMove(e, day, si)}
            onSelect={setSelected}
          />
          <p className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
            <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded-sm bg-soft-sky ring-1 ring-brand-sky/40" />Theory</span>
            <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded-sm bg-soft-green ring-1 ring-brand-green/50" />Lab</span>
            <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded-sm bg-danger/10 ring-1 ring-danger" />Clash</span>
            <span className="inline-flex items-center gap-1"><Lock size={11} /> Locked: kept in place by repairs</span>
          </p>
        </div>

        <aside className="flex flex-col gap-6">
          <Panel title="Conflicts" meta={`${errors.length} to fix`}>
            {d.issues.length === 0 ? (
              <p className="flex items-center gap-2 text-sm text-brand-green"><CheckCircle2 size={16} /> No clashes. Ready to publish.</p>
            ) : (
              <ul className="flex max-h-[28rem] flex-col gap-2 overflow-y-auto">
                {d.issues.map((i, n) => (
                  <li key={n}>
                    <button onClick={() => focusIssue(i.entry_ids)} className={`w-full rounded-lg border px-3 py-2 text-left text-sm ${
                      i.severity === "error" ? "border-danger/40 bg-danger/5 hover:bg-danger/10" : "border-line hover:bg-sunken"}`}>
                      <span className={`mb-0.5 flex items-center gap-1 font-mono text-[0.65rem] uppercase ${i.severity === "error" ? "text-danger" : "text-muted"}`}>
                        <AlertTriangle size={11} /> {i.kind.replace(/_/g, " ")}
                      </span>
                      {i.message}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="Quality">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
              {[
                ["Student gaps", r.stats.student_gaps], ["Max classes / day", r.stats.max_daily_load],
                ["Teacher gaps", r.stats.teacher_gaps], ["Preferred slots", r.stats.preferred_hit_rate != null ? `${Math.round(r.stats.preferred_hit_rate * 100)}%` : "—"],
                ["Exam halls used", r.stats.hall_classes], ["Room use", r.stats.room_utilization != null ? `${Math.round(r.stats.room_utilization * 100)}%` : "—"],
              ].map(([k, v]) => (
                <div key={String(k)} className="flex flex-col"><dt className="text-xs text-muted">{k}</dt><dd className="font-mono font-semibold">{v ?? "—"}</dd></div>
              ))}
            </dl>
          </Panel>
        </aside>
      </div>

      <EntryDialog detail={d} entry={selected} editable={editable} onClose={() => setSelected(null)}
                   onSave={async (e, day, slotIndex, roomId, locked) => {
                     const slot = d.slots[slotIndex];
                     try {
                       await move.mutateAsync({ entry: e.id, body: { day, start_slot_id: slot.id, room_id: roomId, is_locked: locked } });
                       toast.success(`${e.course_code} updated.`);
                       setSelected(null);
                     } catch (err) { toast.error(errorMessage(err)); }
                   }} />
      <ConfirmDialog
        open={confirm === "publish"} title={`Publish ${r.name}?`} confirmLabel="Publish" busy={publish.isPending}
        message="Students and teachers are notified and see this routine right away. Any routine published earlier this semester is archived."
        onCancel={() => setConfirm(null)}
        onConfirm={() => run(publish, () => { toast.success("Routine published. Students and teachers were notified."); setConfirm(null); })}
      />
      <ConfirmDialog
        open={confirm === "delete"} title={`Delete ${r.name}?`} confirmLabel="Delete" tone="danger" busy={remove.isPending}
        message="This routine and its classes are removed permanently."
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          try { await remove.mutateAsync(); toast.success("Routine deleted."); navigate("/admin/class-routine"); }
          catch (err) { toast.error(errorMessage(err)); setConfirm(null); }
        }}
      />
    </div>
  );
}

function EntryDialog(props: {
  detail: RoutineDetail; entry: Entry | null; editable: boolean; onClose: () => void;
  onSave: (e: Entry, day: number, slotIndex: number, roomId: number, locked: boolean) => void;
}) {
  const e = props.entry;
  const [day, setDay] = useState<number | null>(null);
  const [slot, setSlot] = useState<number | null>(null);
  const [room, setRoom] = useState<number | null>(null);
  const [locked, setLocked] = useState<boolean | null>(null);
  const d = props.detail;
  if (!e) return null;
  const dv = day ?? e.day, sv = slot ?? e.start_index, rv = room ?? e.room_id, lv = locked ?? e.is_locked;
  const rooms = d.rooms.filter((r) => (e.course_type === "lab" ? r.room_type === "lab" : r.room_type !== "lab"));
  const close = () => { setDay(null); setSlot(null); setRoom(null); setLocked(null); props.onClose(); };
  return (
    <Modal open onClose={close} title={`${e.course_code} · ${e.section_label}`}
           description={`${e.course_title} · ${e.teacher_name ?? "No teacher"} · ${e.students} students${e.span > 1 ? ` · ${e.span} slots` : ""}`}
           footer={props.editable ? <>
             <Button variant="ghost" onClick={close}>Cancel</Button>
             <Button onClick={() => { props.onSave(e, dv, sv, rv, lv); close(); }}>Save</Button>
           </> : <Button variant="ghost" onClick={close}>Close</Button>}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field id="e-day" label="Day">
          <Select id="e-day" value={dv} disabled={!props.editable} onChange={(v) => setDay(Number(v))}
                  options={d.days.filter((x) => x.working).map((x) => ({ value: x.day, label: x.name }))} />
        </Field>
        <Field id="e-slot" label="Starts at">
          <Select id="e-slot" value={sv} disabled={!props.editable} onChange={(v) => setSlot(Number(v))}
                  options={d.slots.filter((s) => s.index + e.span <= d.slots.length).map((s) => ({ value: s.index, label: `${s.label} · ${slotText(s)}` }))} />
        </Field>
        <Field id="e-room" label="Room" className="sm:col-span-2" hint={`Needs at least ${e.students} seats.`}>
          <Select id="e-room" value={rv} disabled={!props.editable} onChange={(v) => setRoom(Number(v))}
                  options={rooms.map((r) => ({ value: r.id, label: `${r.code} · ${r.capacity} seats${r.capacity < e.students ? " (too small)" : ""}` }))} />
        </Field>
        {props.editable && (
          <label className="flex items-start gap-3 rounded-lg border border-line px-3 py-2.5 sm:col-span-2">
            <input type="checkbox" checked={lv} onChange={(x) => setLocked(x.target.checked)} className="mt-1 h-4 w-4 accent-[rgb(var(--green))]" />
            <span className="flex flex-col">
              <span className="flex items-center gap-1.5 text-sm font-semibold">{lv ? <Lock size={13} /> : <Unlock size={13} />} Lock in place</span>
              <span className="text-xs text-muted">Repairs and regeneration keep a locked class where it is.</span>
            </span>
          </label>
        )}
      </div>
    </Modal>
  );
}
