import {
  AlertTriangle, Armchair, ArrowLeft, CheckCircle2, Download, Lock, RefreshCw, Send, Star, Trash2, Unlock, Wrench,
} from "lucide-react";
import { Fragment, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { errorMessage } from "@/api/client";
import {
  batchTone, dayLabel, daysBetween, EXAM_TYPE_LABEL, useExamDetail, type ExamDetail, type ExamEntry, type ExamSlot,
  type ExamSummary,
} from "@/api/exam";
import { downloadFile, hhmm, useRoutineAction } from "@/api/routine";
import { Badge, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, Select } from "@/components/ui/form";
import { Button, ConfirmDialog, Modal, toast } from "@/components/ui/overlay";
import { Tabs } from "@/components/ui/table";
import { STATUS_TONE } from "./ClassRoutinePage";

const pct = (v?: number | null) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`);

/** Shared-student counts per course, both directions. */
function neighbours(d: ExamDetail): Map<number, Map<number, number>> {
  const m = new Map<number, Map<number, number>>();
  for (const c of d.clashes) {
    if (!m.has(c.a)) m.set(c.a, new Map());
    if (!m.has(c.b)) m.set(c.b, new Map());
    m.get(c.a)!.set(c.b, c.students);
    m.get(c.b)!.set(c.a, c.students);
  }
  return m;
}

/** Slots the dragged exam can't move to: a student would sit two exams at once, too many in a day, or too close. */
function blockedSlots(d: ExamDetail, dragged: ExamEntry, near: Map<number, Map<number, number>>): Set<number> {
  const out = new Set<number>();
  const slotById = new Map(d.slots.map((s) => [s.id, s]));
  const mine = near.get(dragged.course_id) ?? new Map();
  const others = d.entries.filter((e) => e.id !== dragged.id && mine.has(e.course_id) && e.slot_id);
  for (const s of d.slots) {
    for (const o of others) {
      const os = slotById.get(o.slot_id!)!;
      const gap = Math.abs(daysBetween(s.day, os.day));
      if (os.id === s.id || (gap === 0 && d.schedule.max_exams_per_day === 1) || (gap > 0 && gap - 1 < d.schedule.min_gap_days)) {
        out.add(s.id);
        break;
      }
    }
  }
  return out;
}

export default function ExamEditorPage() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const q = useExamDetail(id);
  const [selected, setSelected] = useState<ExamEntry | null>(null);
  const [focus, setFocus] = useState<Set<number>>(new Set());
  const [confirm, setConfirm] = useState<"publish" | "delete" | null>(null);

  const move = useRoutineAction<{ entry: number; body: object }, ExamDetail>("patch", (b) => `/admin/exam-routines/${id}/entries/${b.entry}`, { body: (b) => b.body, timeout: 60_000 });
  const act = (path: string) => useRoutineAction<void, ExamDetail | ExamSummary>("post", () => `/admin/exam-routines/${id}/${path}`, { timeout: 120_000, body: () => (path === "repair" ? { time_limit: 10 } : {}) });
  const approve = act("approve");
  const publish = act("publish");
  const repair = act("repair");
  const reallocate = act("reallocate");
  const remove = useRoutineAction<void>("delete", () => `/admin/exam-routines/${id}`);

  const d = q.data;
  const near = useMemo(() => (d ? neighbours(d) : new Map()), [d]);
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!d) return <Skeleton className="h-[70vh]" />;
  const s = d.schedule;
  const editable = s.status === "draft" || s.status === "approved";
  const errors = d.issues.filter((i) => i.severity === "error");
  const conflictCourses = new Set(errors.flatMap((i) => i.course_ids));

  async function doMove(e: ExamEntry, slot: ExamSlot) {
    try {
      const res = await move.mutateAsync({ entry: e.id, body: { slot_id: slot.id } });
      const bad = res.issues.some((i) => i.severity === "error" && i.course_ids.includes(e.course_id));
      if (bad) toast.error(`${e.course_code} now breaks a rule. See the issues list.`);
      else toast.success(`${e.course_code} moved to ${dayLabel(slot.day)} ${hhmm(slot.start)}. Rooms, seats and duties were rebuilt.`);
    } catch (err) { toast.error(errorMessage(err)); }
  }
  async function run(a: ReturnType<typeof act>, done: (x: ExamDetail | ExamSummary) => void) {
    try { done(await a.mutateAsync()); } catch (err) { toast.error(errorMessage(err)); }
  }
  const dl = (path: string, name: string) => downloadFile(`/admin/exam-routines/${id}/${path}`, name).catch((e) => toast.error(errorMessage(e)));

  return (
    <div className="flex flex-col gap-6">
      <Link to="/admin/exam-routine" className="inline-flex items-center gap-1 self-start text-sm text-muted hover:text-ink">
        <ArrowLeft size={15} /> All exam schedules
      </Link>
      <PageHeader
        eyebrow={`${EXAM_TYPE_LABEL[s.exam_type]} exam · variant ${s.variant} · ${s.departments.join(", ")}`}
        title={<span className="flex flex-wrap items-center gap-3">{s.title}<Badge tone={STATUS_TONE[s.status]}>{s.status}</Badge></span>}
        description={editable
          ? "Drag an exam to another slot. Slots that would give a student two exams at once, or too little gap, turn red. Rooms, seats and invigilators are rebuilt after each move."
          : "Published and archived schedules are read-only. Invigilators can still be changed under Seat plan & duty."}
        actions={
          <>
            <Button variant="secondary" onClick={() => dl("routine.pdf", "exam-routine.pdf")}><Download size={16} /> Routine PDF</Button>
            <Link to={`/admin/seat-plan?schedule=${id}`} className="inline-flex h-10 items-center gap-2 rounded-lg border border-line bg-surface px-4 font-semibold hover:border-brand-sky/60 hover:bg-sunken">
              <Armchair size={16} /> Seats & duty
            </Link>
            {errors.length > 0 && editable && (
              <Button variant="secondary" disabled={repair.isPending} onClick={() => run(repair, (x) => toast.success(`Repaired: ${(x as ExamDetail).schedule.stats.moved ?? 0} exam(s) moved.`))}>
                <Wrench size={16} /> {repair.isPending ? "Repairing…" : "Repair"}
              </Button>
            )}
            {editable && (
              <Button variant="ghost" disabled={reallocate.isPending} title="Rebuild rooms, seats and invigilators (after room or leave changes)"
                      onClick={() => run(reallocate, () => toast.success("Rooms, seats and invigilators rebuilt."))}>
                <RefreshCw size={16} className={reallocate.isPending ? "animate-spin" : ""} /> Rebuild rooms
              </Button>
            )}
            {s.status === "draft" && (
              <Button variant="secondary" disabled={errors.length > 0 || approve.isPending} onClick={() => run(approve, () => toast.success("Exam schedule approved."))}>
                <CheckCircle2 size={16} /> Approve
              </Button>
            )}
            {editable && <Button disabled={errors.length > 0} onClick={() => setConfirm("publish")}><Send size={16} /> Publish</Button>}
            {s.status !== "published" && (
              <button className="rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger" aria-label="Delete exam schedule" onClick={() => setConfirm("delete")}><Trash2 size={18} /></button>
            )}
          </>
        }
      />

      <div className="grid grid-cols-1 gap-6 2xl:grid-cols-[1fr_340px]">
        <div className="min-w-0">
          <Tabs tabs={[{ key: "calendar", label: "Calendar" }, { key: "clashes", label: "Clash matrix" }]}>
            {(tab) => tab === "calendar" ? (
              <ExamCalendar d={d} editable={editable} conflict={conflictCourses} focus={focus} near={near}
                            onMove={doMove} onSelect={setSelected} />
            ) : <ClashMatrix d={d} />}
          </Tabs>
        </div>
        <aside className="flex flex-col gap-6">
          <Panel title="Issues" meta={`${errors.length} to fix`}>
            {d.issues.length === 0 ? (
              <p className="flex items-center gap-2 text-sm text-brand-green"><CheckCircle2 size={16} /> Every rule holds. Ready to publish.</p>
            ) : (
              <ul className="flex max-h-[26rem] flex-col gap-2 overflow-y-auto">
                {d.issues.map((i, n) => (
                  <li key={n}>
                    <button onClick={() => setFocus(new Set(i.course_ids))} className={`w-full rounded-lg border px-3 py-2 text-left text-sm ${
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
                ["Exam days", s.stats.exam_days], ["Avg. free days", s.stats.avg_gap_days], ["Fewest free days", s.stats.min_gap_days],
                ["Core prep. day", pct(s.stats.core_prep_rate)], ["Rooms used", s.stats.room_uses], ["Shared rooms", s.stats.shared_rooms],
                ["Seat fill", pct(s.stats.seat_fill)], ["Duties / teacher", `${s.stats.duties_min ?? "—"}–${s.stats.duties_max ?? "—"}`],
              ].map(([k, v]) => (
                <div key={String(k)} className="flex flex-col"><dt className="text-xs text-muted">{k}</dt><dd className="font-mono font-semibold">{v ?? "—"}</dd></div>
              ))}
            </dl>
          </Panel>
          <Panel title="Student groups" meta={`${d.groups.length}`}>
            <ul className="flex flex-col gap-1.5 text-sm">
              {d.groups.map((g) => (
                <li key={g.label}>
                  <button className="flex w-full items-center justify-between gap-2 rounded-md px-1.5 py-1 text-left hover:bg-sunken" onClick={() => setFocus(new Set(g.course_ids))}>
                    <span className={g.label.includes("+") ? "text-brand-sky" : ""}>{g.label}</span>
                    <span className="font-mono text-xs text-muted">{g.size} · {g.course_ids.length} exams</span>
                  </button>
                </li>
              ))}
            </ul>
            <p className="text-xs text-muted">Click a group to highlight its exams on the calendar.</p>
          </Panel>
        </aside>
      </div>

      <ExamDialog d={d} entry={selected} editable={editable} near={near} onClose={() => setSelected(null)}
                  onSave={async (e, slotId, locked) => {
                    try {
                      await move.mutateAsync({ entry: e.id, body: { ...(slotId !== e.slot_id ? { slot_id: slotId } : {}), is_locked: locked } });
                      toast.success(`${e.course_code} saved.`);
                      setSelected(null);
                    } catch (err) { toast.error(errorMessage(err)); }
                  }} />
      <ConfirmDialog
        open={confirm === "publish"} title={`Publish ${s.title}?`} confirmLabel="Publish and issue admit cards" busy={publish.isPending}
        message={`${s.stats.students ?? "All"} students get their exam routine, room, seat and admit card; ${d.teachers.filter((t) => t.duties > 0).length} teachers get their invigilation duties. Any ${EXAM_TYPE_LABEL[s.exam_type].toLowerCase()} schedule published earlier this semester is archived.`}
        onCancel={() => setConfirm(null)}
        onConfirm={() => run(publish, () => { toast.success("Published. Admit cards issued; students and invigilators notified."); setConfirm(null); })}
      />
      <ConfirmDialog
        open={confirm === "delete"} title={`Delete ${s.title}?`} confirmLabel="Delete" tone="danger" busy={remove.isPending}
        message="The schedule, its seat plan and invigilator duties are removed permanently."
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          try { await remove.mutateAsync(); toast.success("Exam schedule deleted."); navigate("/admin/exam-routine"); }
          catch (err) { toast.error(errorMessage(err)); setConfirm(null); }
        }}
      />
    </div>
  );
}

/* ------------------------------------------------------------- Calendar --- */

function ExamCalendar(p: {
  d: ExamDetail; editable: boolean; conflict: Set<number>; focus: Set<number>; near: Map<number, Map<number, number>>;
  onMove: (e: ExamEntry, s: ExamSlot) => void; onSelect: (e: ExamEntry) => void;
}) {
  const { d } = p;
  const [dragged, setDragged] = useState<ExamEntry | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const blocked = useMemo(() => (dragged ? blockedSlots(d, dragged, p.near) : new Set<number>()), [dragged, d, p.near]);
  const allBatches = useMemo(() => [...new Set(d.entries.map((e) => e.batches[0] ?? ""))].sort(), [d.entries]);

  // Columns: distinct slot times; rows: every calendar day of the period.
  const times = [...new Set(d.slots.map((s) => `${hhmm(s.start)}–${hhmm(s.end)}`))].sort();
  const slotAt = new Map(d.slots.map((s) => [`${s.day}|${hhmm(s.start)}–${hhmm(s.end)}`, s]));
  const off = new Map(d.days_off.map((x) => [x.day, x.title]));
  const days: string[] = [];
  for (let t = Date.parse(`${d.schedule.start_date}T00:00:00Z`); t <= Date.parse(`${d.schedule.end_date}T00:00:00Z`); t += 86_400_000) {
    days.push(new Date(t).toISOString().slice(0, 10));
  }
  const bySlot = new Map<number, ExamEntry[]>();
  for (const e of d.entries) if (e.slot_id) bySlot.set(e.slot_id, [...(bySlot.get(e.slot_id) ?? []), e]);
  const seated = (id: number) => (bySlot.get(id) ?? []).reduce((a, e) => a + e.students, 0);

  const drop = (slot: ExamSlot) => {
    if (dragged && dragged.slot_id !== slot.id) p.onMove(dragged, slot);
    setDragged(null);
    setOver(null);
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="overflow-x-auto rounded-xl border border-line bg-surface">
        <div className="grid min-w-[44rem]" style={{ gridTemplateColumns: `minmax(7.5rem, 9rem) repeat(${times.length}, minmax(14rem, 1fr))` }}>
          <div className="sticky left-0 z-10 border-b border-r border-line bg-sunken" />
          {times.map((t) => (
            <div key={t} className="border-b border-r border-line bg-sunken px-3 py-2 text-center font-mono text-xs font-semibold">{t}</div>
          ))}
          {days.map((day) => {
            const offTitle = off.get(day);
            return (
              <Fragment key={day}>
                <div className={`sticky left-0 z-10 flex flex-col justify-center border-b border-r border-line px-3 py-2 ${offTitle ? "bg-sunken/60 text-muted" : "bg-sunken"}`}>
                  <span className="text-sm font-semibold">{dayLabel(day, { weekday: "short", day: "numeric", month: "short" })}</span>
                  {offTitle && <span className="truncate text-[0.68rem]">{offTitle}</span>}
                </div>
                {offTitle ? (
                  <div className="border-b border-r border-line bg-[repeating-linear-gradient(135deg,transparent,transparent_6px,rgb(var(--line)/0.5)_6px,rgb(var(--line)/0.5)_7px)]"
                       style={{ gridColumn: `span ${times.length}` }} />
                ) : times.map((t) => {
                  const slot = slotAt.get(`${day}|${t}`);
                  if (!slot) return <div key={t} className="border-b border-r border-line bg-sunken/40" />;
                  const isBlocked = dragged !== null && blocked.has(slot.id);
                  const items = bySlot.get(slot.id) ?? [];
                  return (
                    <div key={t}
                         className={`flex min-h-[4.5rem] flex-col gap-1.5 border-b border-r border-line p-1.5 transition-colors ${
                           over === slot.id ? (isBlocked ? "bg-danger/15" : "bg-soft-green") : isBlocked ? "bg-danger/[0.06]" : ""}`}
                         onDragOver={p.editable ? (e) => { e.preventDefault(); setOver(slot.id); } : undefined}
                         onDragLeave={p.editable ? () => setOver((o) => (o === slot.id ? null : o)) : undefined}
                         onDrop={p.editable ? (e) => { e.preventDefault(); drop(slot); } : undefined}>
                      {items.map((e) => (
                        <ExamChip key={e.id} e={e} tone={batchTone(e.batches, allBatches)} conflict={p.conflict.has(e.course_id)}
                                  dim={p.focus.size > 0 && !p.focus.has(e.course_id)} draggable={p.editable}
                                  passThrough={dragged !== null} dragging={dragged?.id === e.id}
                                  onDragStart={() => setDragged(e)} onDragEnd={() => { setDragged(null); setOver(null); }}
                                  onSelect={() => p.onSelect(e)} />
                      ))}
                      {items.length > 1 && <span className="mt-auto self-end font-mono text-[0.62rem] text-muted">{seated(slot.id)} seated</span>}
                    </div>
                  );
                })}
              </Fragment>
            );
          })}
        </div>
      </div>
      <p className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
        {allBatches.map((b) => (
          <span key={b} className="inline-flex items-center gap-1.5"><span className={`inline-block h-2.5 w-2.5 rounded-sm border ${batchTone([b], allBatches)}`} />{b}</span>
        ))}
        <span className="inline-flex items-center gap-1"><Star size={11} className="text-brand-sun" /> Core course (extra preparation day)</span>
        <span className="inline-flex items-center gap-1"><Lock size={11} /> Locked: kept in place by repairs</span>
        <span className="inline-flex items-center gap-1"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-danger/10 ring-1 ring-danger" />Breaks a rule</span>
      </p>
    </div>
  );
}

function ExamChip(p: {
  e: ExamEntry; tone: string; conflict: boolean; dim: boolean; draggable: boolean; passThrough: boolean; dragging: boolean;
  onDragStart: () => void; onDragEnd: () => void; onSelect: () => void;
}) {
  const e = p.e;
  return (
    <button type="button" draggable={p.draggable}
            onDragStart={(ev) => { ev.dataTransfer.setData("text/plain", String(e.id)); ev.dataTransfer.effectAllowed = "move"; p.onDragStart(); }}
            onDragEnd={p.onDragEnd} onClick={p.onSelect}
            title={`${e.course_code} ${e.course_title}\n${e.batches.join(", ")} · ${e.students} students · ${e.rooms.map((r) => `${r.room_code} (${r.seats})`).join(", ")}`}
            className={`${p.passThrough ? "pointer-events-none" : ""} flex w-full flex-col rounded-lg border border-l-[3px] px-2.5 py-1.5 text-left text-xs transition hover:shadow-md ${
              p.conflict ? "border-danger bg-danger/10 ring-2 ring-danger/40" : p.tone} ${p.dim ? "opacity-30" : ""} ${p.dragging ? "opacity-40" : ""} ${
              p.draggable ? "cursor-grab active:cursor-grabbing" : ""}`}>
      <span className="flex w-full items-center gap-1.5">
        <span className="font-mono text-[0.8rem] font-semibold">{e.course_code}</span>
        {e.is_core && <Star size={11} className="fill-brand-sun text-brand-sun" aria-label="Core course" />}
        <span className="ml-auto font-mono text-[0.65rem] text-muted">{e.students}</span>
        {e.is_locked && <Lock size={11} className="text-muted" aria-label="Locked" />}
      </span>
      <span className="w-full truncate text-muted">{e.batches.join(", ")} · {e.rooms.map((r) => r.room_code).join(", ") || "no room"}</span>
    </button>
  );
}

function ExamDialog(p: {
  d: ExamDetail; entry: ExamEntry | null; editable: boolean; near: Map<number, Map<number, number>>;
  onClose: () => void; onSave: (e: ExamEntry, slotId: number, locked: boolean) => void;
}) {
  const e = p.entry;
  const [slot, setSlot] = useState<number | null>(null);
  const [locked, setLocked] = useState<boolean | null>(null);
  if (!e) return null;
  const sv = slot ?? e.slot_id ?? p.d.slots[0]?.id, lv = locked ?? e.is_locked;
  const blocked = blockedSlots(p.d, e, p.near);
  const code = new Map(p.d.entries.map((x) => [x.course_id, x.course_code]));
  const shared = [...(p.near.get(e.course_id) ?? new Map()).entries()].sort((a, b) => b[1] - a[1]);
  const close = () => { setSlot(null); setLocked(null); p.onClose(); };
  return (
    <Modal open onClose={close} title={`${e.course_code} · ${e.course_title}`}
           description={`${e.batches.join(", ")} · ${e.students} students${e.is_core ? " · core course" : ""}`}
           footer={p.editable ? <>
             <Button variant="ghost" onClick={close}>Cancel</Button>
             <Button onClick={() => { if (sv) p.onSave(e, sv, lv); close(); }}>Save</Button>
           </> : <Button variant="ghost" onClick={close}>Close</Button>}>
      <div className="flex flex-col gap-4">
        <Field id="x-slot" label="Exam slot" hint="Slots marked ✕ would break a student rule.">
          <Select id="x-slot" value={sv} disabled={!p.editable} onChange={(v) => setSlot(Number(v))}
                  options={p.d.slots.map((s) => ({ value: s.id, label: `${blocked.has(s.id) ? "✕ " : ""}${dayLabel(s.day)} · ${hhmm(s.start)}–${hhmm(s.end)}` }))} />
        </Field>
        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-semibold">Rooms</span>
          <div className="flex flex-wrap gap-1.5">
            {e.rooms.map((r) => <Badge key={r.room_id} tone="sky">{r.room_code} · {r.seats}</Badge>)}
            {e.rooms.length === 0 && <span className="text-sm text-muted">Not seated yet</span>}
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-semibold">Shares students with</span>
          <p className="text-sm text-muted">
            {shared.length === 0 ? "No other exam." : shared.map(([cid, n]) => `${code.get(cid) ?? cid} (${n})`).join(", ")}
          </p>
        </div>
        {p.editable && (
          <label className="flex items-start gap-3 rounded-lg border border-line px-3 py-2.5">
            <input type="checkbox" checked={lv} onChange={(x) => setLocked(x.target.checked)} className="mt-1 h-4 w-4 accent-[rgb(var(--green))]" />
            <span className="flex flex-col">
              <span className="flex items-center gap-1.5 text-sm font-semibold">{lv ? <Lock size={13} /> : <Unlock size={13} />} Lock in place</span>
              <span className="text-xs text-muted">Repair keeps a locked exam where it is and moves the others.</span>
            </span>
          </label>
        )}
      </div>
    </Modal>
  );
}

/* --------------------------------------------------------- Clash matrix --- */

function ClashMatrix({ d }: { d: ExamDetail }) {
  const entries = [...d.entries].sort((a, b) => (a.batches[0] ?? "").localeCompare(b.batches[0] ?? "") || a.course_code.localeCompare(b.course_code));
  const near = neighbours(d);
  const max = Math.max(1, ...d.clashes.map((c) => c.students));
  return (
    <div className="flex flex-col gap-3">
      <p className="max-w-[70ch] text-sm text-muted">
        How many students sit both exams. Any pair with a number can't share a slot and needs the gap between them. Retake students create the off-diagonal links between batches.
      </p>
      <div className="overflow-auto rounded-xl border border-line bg-surface p-3">
        <table className="border-separate border-spacing-[3px] text-[0.7rem]">
          <thead>
            <tr>
              <th />
              {entries.map((e) => (
                <th key={e.id} className="h-24 w-7 align-bottom font-mono font-semibold text-muted">
                  <span className="inline-block -rotate-90 whitespace-nowrap [transform-origin:50%_50%] translate-y-[-1.6rem]">{e.course_code}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {entries.map((r) => (
              <tr key={r.id}>
                <th className="whitespace-nowrap pr-2 text-right font-mono font-semibold text-muted">{r.course_code}</th>
                {entries.map((c) => {
                  const n = r.id === c.id ? null : near.get(r.course_id)?.get(c.course_id) ?? 0;
                  const alpha = n ? 0.12 + 0.88 * (n / max) : 0;
                  return (
                    <td key={c.id} title={n ? `${r.course_code} × ${c.course_code}: ${n} students` : undefined}
                        className={`h-7 w-7 rounded text-center font-mono ${r.id === c.id ? "bg-sunken" : ""} ${n && n / max > 0.5 ? "text-white" : ""}`}
                        style={n ? { backgroundColor: `rgb(var(--sky) / ${alpha})` } : undefined}>
                      {n || ""}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
