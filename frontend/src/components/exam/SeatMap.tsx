import { DoorOpen, MapPin } from "lucide-react";
import type { SeatMap as SeatMapData } from "@/api/exam";
import { dayLabel } from "@/api/exam";
import { hhmm } from "@/api/routine";

const COURSE_TONES = [
  "border-brand-sky/50 bg-soft-sky text-ink",
  "border-brand-green/50 bg-soft-green text-ink",
  "border-brand-sun/60 bg-soft-sun text-ink",
];

/**
 * A room seen from the back: the front (board and invigilator desk) at the top, rows A, B, C…
 * and an aisle after every bench of two. Admins see who sits where; a student sees their own
 * seat highlighted and only the course codes of everyone else.
 */
export function SeatMap({ map, compact = false }: { map: SeatMapData; compact?: boolean }) {
  const codes = map.door_list.map((d) => d.course_code);
  const tone = (code: string) => COURSE_TONES[Math.max(0, codes.indexOf(code)) % COURSE_TONES.length];
  const at = new Map(map.seats.map((s) => [`${s.row}:${s.col}`, s]));
  const aisles = map.cols >= 6;
  const mine = map.seats.find((s) => s.mine);
  const template: string[] = [];
  for (let c = 0; c < map.cols; c++) {
    template.push("minmax(0, 1fr)");
    if (aisles && c % 2 === 1 && c < map.cols - 1) template.push(compact ? "0.4rem" : "0.9rem");
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <div className="font-display text-lg font-bold">Room {map.room.code}</div>
          <div className="flex items-center gap-1 text-sm text-muted">
            <MapPin size={13} /> {map.room.building} · floor {map.room.floor} · {dayLabel(map.slot.day)} {hhmm(map.slot.start)}–{hhmm(map.slot.end)}
          </div>
        </div>
        {mine ? (
          <span className="rounded-lg bg-brand-navy px-3 py-1.5 font-mono text-sm font-semibold text-white dark:bg-brand-sun dark:text-[#06101c]">
            Your seat {mine.seat_no}
          </span>
        ) : (
          <span className="font-mono text-xs text-muted">{map.seats.length} / {map.room.seats} seats</span>
        )}
      </div>

      <div className="overflow-x-auto">
        <div className={compact ? "min-w-[18rem]" : "min-w-[30rem]"}>
          <div className="mx-auto mb-3 w-3/4 rounded-md bg-brand-navy py-1 text-center font-mono text-[0.65rem] uppercase tracking-[0.18em] text-white dark:bg-sunken dark:text-muted">
            Front · board & invigilator desk
          </div>
          <div className="flex flex-col gap-1.5">
            {Array.from({ length: map.rows }, (_, r) => (
              <div key={r} className="flex items-stretch gap-2">
                <span className="w-5 shrink-0 self-center text-center font-mono text-xs text-muted">{String.fromCharCode(65 + (r % 26))}</span>
                <div className="grid flex-1 gap-1.5" style={{ gridTemplateColumns: template.join(" ") }}>
                  {Array.from({ length: map.cols }, (_, c) => {
                    const s = at.get(`${r}:${c}`);
                    const cell = s ? (
                      <div key={c} title={s.name ? `${s.seat_no} · ${s.student_no} · ${s.name} · ${s.course_code}` : `${s.seat_no} · ${s.course_code}`}
                           className={`flex flex-col items-center justify-center rounded-md border px-1 ${compact ? "py-1" : "py-1.5"} ${
                             s.mine ? "border-brand-navy bg-brand-sun text-[#06101c] ring-2 ring-brand-navy/40 dark:border-brand-sun" : tone(s.course_code)}`}>
                        <span className="font-mono text-[0.58rem] text-muted">{s.seat_no}</span>
                        {s.student_no ? (
                          <span className={`truncate font-mono font-semibold ${compact ? "text-[0.6rem]" : "text-[0.7rem]"}`}>{s.mine ? "You" : s.student_no}</span>
                        ) : null}
                        <span className="font-mono text-[0.58rem]">{s.course_code}</span>
                      </div>
                    ) : (
                      <div key={c} className={`rounded-md border border-dashed border-line ${compact ? "min-h-[2.4rem]" : "min-h-[3.2rem]"}`} />
                    );
                    return aisles && c % 2 === 1 && c < map.cols - 1 ? [cell, <span key={`a${c}`} aria-hidden />] : cell;
                  })}
                </div>
              </div>
            ))}
          </div>
          <div className="mt-3 flex items-center justify-end gap-1 font-mono text-[0.65rem] uppercase tracking-wider text-muted">
            <DoorOpen size={13} /> Back of room
          </div>
        </div>
      </div>

      {!compact && map.door_list.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-left">
                {["Course", "Title", "Students", "IDs"].map((h) => <th key={h} className="eyebrow pb-1.5 pr-3 font-semibold">{h}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {map.door_list.map((d) => (
                <tr key={d.course_code}>
                  <td className="py-1.5 pr-3"><span className={`rounded border px-1.5 py-0.5 font-mono text-xs ${tone(d.course_code)}`}>{d.course_code}</span></td>
                  <td className="py-1.5 pr-3">{d.course_title}</td>
                  <td className="py-1.5 pr-3 font-mono">{d.count}</td>
                  <td className="py-1.5 font-mono text-xs text-muted">{d.first} – {d.last}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {map.invigilators.length > 0 && <p className="mt-2 text-sm text-muted">Invigilators: {map.invigilators.join(", ")}</p>}
        </div>
      )}
    </div>
  );
}
