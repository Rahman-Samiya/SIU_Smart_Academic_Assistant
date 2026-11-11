import { Lock } from "lucide-react";
import { Fragment, useMemo, useState, type ReactNode } from "react";
import type { Day, Entry, Slot } from "@/api/routine";
import { hhmm } from "@/api/routine";

export type GridView = "section" | "teacher" | "room";

/** What the second and third line of a class card say, depending on whose timetable it is. */
function detailLines(e: Entry, view: GridView): string[] {
  if (view === "section") return [`Room ${e.room_code}`, e.teacher_name ?? "No teacher"];
  if (view === "teacher") return [e.section_label, `Room ${e.room_code}`];
  return [e.section_label, e.teacher_name ?? ""];
}

export interface GridProps {
  days: Day[];
  slots: Slot[];
  entries: Entry[];
  view: GridView;
  conflictIds?: Set<number>;
  highlightDay?: number; // today
  cancelled?: Map<number, string>; // entry id -> label shown on the card (e.g. "Cancelled 9 Nov")
  editable?: boolean;
  /** Cells the dragged class can't go to (its teacher or section is busy). */
  blockedCells?: (dragged: Entry) => Set<string>;
  onMove?: (entry: Entry, day: number, slotIndex: number) => void;
  onSelect?: (entry: Entry) => void;
  empty?: ReactNode;
}

/**
 * Weekly timetable: days down the side, slots across, with a narrow column for each break.
 * Labs span several slots. Classes in the same cell are stacked (that's a clash).
 * When `editable`, cards can be dragged to another cell; cells that would clash turn red.
 */
export function TimetableGrid(p: GridProps) {
  const days = p.days.filter((d) => d.working);
  const [dragged, setDragged] = useState<Entry | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const blocked = useMemo(() => (dragged && p.blockedCells ? p.blockedCells(dragged) : new Set<string>()), [dragged, p]);

  // Grid columns: day label, then each slot, plus a thin column after every break.
  const colOf: number[] = [];
  const template: string[] = ["minmax(5.5rem,7rem)"];
  for (const s of p.slots) {
    template.push("minmax(7.5rem,1fr)");
    colOf[s.index] = template.length;
    if (s.break_after) template.push("1.1rem");
  }

  const groups = new Map<string, Entry[]>();
  for (const e of p.entries) {
    const key = `${e.day}:${e.start_index}`;
    groups.set(key, [...(groups.get(key) ?? []), e]);
  }

  const drop = (day: number, slotIndex: number) => {
    if (dragged && p.onMove && (dragged.day !== day || dragged.start_index !== slotIndex)) p.onMove(dragged, day, slotIndex);
    setDragged(null);
    setOver(null);
  };

  return (
    <div className="relative overflow-x-auto rounded-xl border border-line bg-surface">
      <div className="grid min-w-[52rem]" style={{ gridTemplateColumns: template.join(" "), gridTemplateRows: `auto repeat(${days.length}, minmax(5.5rem, auto))` }}>
        {/* Header row */}
        <div className="sticky left-0 z-10 border-b border-r border-line bg-sunken" style={{ gridColumn: 1, gridRow: 1 }} />
        {p.slots.map((s) => (
          <Fragment key={s.id}>
            <div className="border-b border-r border-line bg-sunken px-2 py-2 text-center" style={{ gridColumn: colOf[s.index], gridRow: 1 }}>
              <div className="text-xs font-semibold">{s.label}</div>
              <div className="font-mono text-[0.7rem] text-muted">{hhmm(s.start)}–{hhmm(s.end)}</div>
            </div>
            {s.break_after && (
              <div className="flex items-center justify-center border-b border-r border-line bg-sunken"
                   style={{ gridColumn: colOf[s.index] + 1, gridRow: `1 / span ${days.length + 1}` }}>
                <span className="rotate-180 font-mono text-[0.6rem] uppercase tracking-[0.2em] text-muted [writing-mode:vertical-rl]">Break</span>
              </div>
            )}
          </Fragment>
        ))}

        {/* Day labels and empty cells (drop targets) */}
        {days.map((d, r) => (
          <Fragment key={d.day}>
            <div className={`sticky left-0 z-10 flex items-center border-b border-r border-line px-3 text-sm font-semibold ${
              d.day === p.highlightDay ? "bg-soft-sun" : "bg-sunken"}`} style={{ gridColumn: 1, gridRow: r + 2 }}>
              {d.name}
              {d.day === p.highlightDay && <span className="ml-auto font-mono text-[0.6rem] uppercase text-muted">Today</span>}
            </div>
            {p.slots.map((s) => {
              const key = `${d.day}:${s.index}`;
              const isBlocked = dragged !== null && blocked.has(key);
              return (
                <div
                  key={key}
                  className={`border-b border-r border-line transition-colors ${d.day === p.highlightDay ? "bg-soft-sun/30" : ""} ${
                    over === key ? (isBlocked ? "bg-danger/15" : "bg-soft-green") : isBlocked ? "bg-danger/[0.06]" : ""}`}
                  style={{ gridColumn: colOf[s.index], gridRow: r + 2 }}
                  onDragOver={p.editable ? (e) => { e.preventDefault(); setOver(key); } : undefined}
                  onDragLeave={p.editable ? () => setOver((o) => (o === key ? null : o)) : undefined}
                  onDrop={p.editable ? (e) => { e.preventDefault(); drop(d.day, s.index); } : undefined}
                />
              );
            })}
          </Fragment>
        ))}

        {/* Classes */}
        {[...groups.entries()].map(([key, items]) => {
          const [day, start] = key.split(":").map(Number);
          const row = days.findIndex((d) => d.day === day);
          if (row < 0 || colOf[start] === undefined) return null;
          const span = Math.max(...items.map((i) => i.span));
          const endCol = colOf[Math.min(p.slots.length - 1, start + span - 1)] + 1;
          return (
            <div key={key} className="pointer-events-none z-[5] flex flex-col gap-1 p-1"
                 style={{ gridColumn: `${colOf[start]} / ${endCol}`, gridRow: row + 2 }}>
              {items.map((e) => (
                <ClassCard key={e.id} entry={e} view={p.view} conflict={p.conflictIds?.has(e.id) ?? false}
                           cancelled={p.cancelled?.get(e.id)} draggable={Boolean(p.editable)} dragging={dragged?.id === e.id}
                           passThrough={dragged !== null}
                           onDragStart={() => setDragged(e)} onDragEnd={() => { setDragged(null); setOver(null); }}
                           onSelect={p.onSelect} />
              ))}
            </div>
          );
        })}
      </div>
      {p.entries.length === 0 && p.empty && (
        <div className="absolute inset-0 grid place-items-center bg-surface/70 p-6 backdrop-blur-[1px]">{p.empty}</div>
      )}
    </div>
  );
}

function ClassCard(props: {
  entry: Entry; view: GridView; conflict: boolean; cancelled?: string; draggable: boolean; dragging: boolean;
  passThrough: boolean; // while dragging, let drops reach the cell underneath
  onDragStart: () => void; onDragEnd: () => void; onSelect?: (e: Entry) => void;
}) {
  const e = props.entry;
  const lab = e.course_type === "lab";
  const tone = props.conflict
    ? "border-danger bg-danger/10 ring-2 ring-danger/40"
    : lab ? "border-brand-green/50 bg-soft-green" : "border-brand-sky/40 bg-soft-sky";
  const Tag = props.onSelect ? "button" : "div";
  return (
    <Tag
      type={props.onSelect ? "button" : undefined}
      draggable={props.draggable}
      onDragStart={(ev: React.DragEvent) => { ev.dataTransfer.setData("text/plain", String(e.id)); ev.dataTransfer.effectAllowed = "move"; props.onDragStart(); }}
      onDragEnd={props.onDragEnd}
      onClick={props.onSelect ? () => props.onSelect!(e) : undefined}
      title={`${e.course_code} ${e.course_title}\n${e.section_label} · Room ${e.room_code} · ${e.teacher_name ?? "No teacher"} · ${e.students} students`}
      className={`${props.passThrough ? "pointer-events-none" : "pointer-events-auto"} relative flex min-h-[4.6rem] w-full flex-1 flex-col items-start rounded-lg border border-l-[3px] px-2.5 py-1.5 text-left text-xs transition ${tone} ${
        props.draggable ? "cursor-grab active:cursor-grabbing" : ""} ${props.dragging ? "opacity-40" : ""} ${props.cancelled ? "opacity-60" : ""} ${
        props.onSelect ? "hover:shadow-md focus-visible:shadow-md" : ""}`}
    >
      <span className="flex w-full items-center gap-1.5">
        <span className={`font-mono text-[0.8rem] font-semibold ${props.cancelled ? "line-through" : ""}`}>{e.course_code}</span>
        {lab && <span className="font-mono text-[0.6rem] uppercase text-brand-green">Lab</span>}
        {e.is_locked && <Lock size={11} className="ml-auto text-muted" aria-label="Locked" />}
      </span>
      {detailLines(e, props.view).filter(Boolean).map((l) => (
        <span key={l} className="w-full truncate text-muted">{l}</span>
      ))}
      {props.cancelled && <span className="mt-0.5 font-mono text-[0.62rem] font-semibold uppercase text-danger">{props.cancelled}</span>}
    </Tag>
  );
}

/** Cells another class of the same teacher or section already occupies (for drag feedback). */
export function busyCellsFor(entries: Entry[]) {
  return (dragged: Entry) => {
    const out = new Set<string>();
    for (const e of entries) {
      if (e.id === dragged.id) continue;
      if (e.section_id !== dragged.section_id && (!dragged.teacher_id || e.teacher_id !== dragged.teacher_id)) continue;
      // A start cell s is blocked if [s, s+span) overlaps e's cells.
      for (let s = e.start_index - dragged.span + 1; s < e.start_index + e.span; s++) out.add(`${e.day}:${s}`);
    }
    return out;
  };
}
