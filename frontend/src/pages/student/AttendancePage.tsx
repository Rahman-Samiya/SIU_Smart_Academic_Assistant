import { AlertTriangle, CheckCircle2, ClipboardList, QrCode, Radio } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { errorMessage } from "@/api/client";
import {
  dayText, pct, STATUS_LABEL, STATUS_TONE, useAction, useMyAttendance, type CheckInResult, type MyCourseAttendance,
} from "@/api/engagement";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { inputClass } from "@/components/ui/form";
import { Button } from "@/components/ui/overlay";
import { PercentBar } from "@/pages/teacher/AttendancePage";

const MARK_STYLE = { present: "bg-soft-green", late: "bg-soft-sun", absent: "bg-danger/15 text-danger" } as const;

export default function StudentAttendancePage() {
  const q = useMyAttendance();
  const data = q.data;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Campus"
        title="Attendance"
        description={data ? `Your attendance in each course this semester. You need at least ${data.threshold}% in every course to sit its final exam.` : undefined}
      />
      <CheckIn open={data?.open_checkins ?? []} />
      {q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !data ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2"><Skeleton className="h-48" /><Skeleton className="h-48" /></div>
      ) : data.courses.length === 0 ? (
        <EmptyState icon={<ClipboardList size={28} />} title="No courses this semester" />
      ) : (
        <ul className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {data.courses.map((c) => <CourseCard key={c.offering_id} c={c} threshold={data.threshold} />)}
        </ul>
      )}
    </div>
  );
}

function CheckIn({ open }: { open: string[] }) {
  const [params, setParams] = useSearchParams();
  const [code, setCode] = useState("");
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const send = useAction<{ code: string; token?: string }, CheckInResult>("post", () => "/student/attendance/check-in");
  const fromQr = useRef(false);
  // Own busy flag: the check-in from a scanned link starts on mount, and React's development
  // double-mount can leave the mutation's own isPending stuck on the first observer.
  const [busy, setBusy] = useState(false);

  async function submit(c: string, token?: string) {
    setResult(null);
    setBusy(true);
    try {
      const r = await send.mutateAsync({ code: c, token });
      setResult({ ok: true, text: `${r.message} ${r.course_code} · ${dayText(r.class_date)} · ${r.slot_text}` });
      setCode("");
    } catch (e) {
      setResult({ ok: false, text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }

  // Scanning the QR opens this page with ?t=<token>&c=<code>: check in once, then tidy the address bar.
  useEffect(() => {
    const t = params.get("t"), c = params.get("c");
    if (!t || !c || fromQr.current) return;
    fromQr.current = true;
    const next = new URLSearchParams(params);
    next.delete("t"); next.delete("c");
    setParams(next, { replace: true });
    void submit(c, t);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Panel title="Check in to a class" meta={open.length ? "open now" : undefined}>
      <div className="flex flex-col gap-3 md:flex-row md:items-center">
        <p className="flex-1 text-sm text-muted">
          <QrCode size={15} className="mr-1 inline align-[-2px]" />
          Scan the QR code on the screen with your phone camera, or type the six-digit code shown under it.
          {open.length > 0 && <span className="mt-1 flex items-center gap-1.5 font-semibold text-ink"><Radio size={14} className="text-brand-green" /> Open now: {open.join(", ")}</span>}
        </p>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (code.length === 6) void submit(code); }}>
          <input inputMode="numeric" autoComplete="one-time-code" maxLength={6} placeholder="000000" aria-label="Six-digit check-in code"
                 value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                 className={`${inputClass} w-36 text-center font-mono text-lg tracking-[0.3em]`} />
          <Button type="submit" disabled={code.length !== 6 || busy}>{busy ? "Checking…" : "Check in"}</Button>
        </form>
      </div>
      {result && (
        <div role="status" className={`flex items-start gap-2 rounded-lg px-3 py-2 text-sm ${result.ok ? "bg-soft-green" : "bg-danger/10 text-danger"}`}>
          {result.ok ? <CheckCircle2 size={17} className="mt-0.5 shrink-0 text-brand-green" /> : <AlertTriangle size={17} className="mt-0.5 shrink-0" />}
          <span>{result.text}</span>
        </div>
      )}
    </Panel>
  );
}

function CourseCard({ c, threshold }: { c: MyCourseAttendance; threshold: number }) {
  const attended = c.present + c.late;
  let advice: string | null = null;
  if (c.can_miss !== null) {
    if (c.can_miss < 0) advice = `You can't reach ${threshold}% this semester any more. Talk to ${c.teacher ?? "your course teacher"} or the department.`;
    else if (c.can_miss === 0) advice = `Attend every one of the ${c.remaining} classes left to finish at ${threshold}% or more.`;
    else if (c.remaining > 0) advice = `You can miss at most ${c.can_miss} of the ${c.remaining} classes left in the routine.`;
  }
  return (
    <li className={`card flex flex-col gap-3 p-5 ${c.status === "low" ? "border-danger/40" : ""}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-lg font-bold">{c.course_code}</span>
            {c.course_type === "lab" && <Badge tone="green">Lab</Badge>}
            <Badge tone={STATUS_TONE[c.status]}>{STATUS_LABEL[c.status]}</Badge>
          </div>
          <div className="truncate text-muted">{c.course_title}</div>
          {c.teacher && <div className="text-xs text-muted">{c.teacher}</div>}
        </div>
        <span className={`font-display text-4xl font-extrabold tabular-nums ${c.status === "low" ? "text-danger" : ""}`}>{pct(c.percent)}</span>
      </div>
      <PercentBar value={c.percent} threshold={threshold} />
      <div className="flex flex-wrap gap-x-4 font-mono text-xs text-muted">
        <span><b className="text-ink">{attended}</b> of {c.held} attended</span>
        {c.late > 0 && <span><b className="text-ink">{c.late}</b> late</span>}
        <span><b className="text-ink">{c.absent}</b> absent</span>
      </div>
      {advice && <p className={`text-sm ${c.can_miss !== null && c.can_miss <= 0 ? "font-semibold text-danger" : ""}`}>{advice}</p>}
      {c.records.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label="Recent classes">
          {c.records.map((r, i) => (
            <li key={i} title={`${r.slot_text} · ${r.status}${r.source === "qr" ? " (QR)" : ""}`}
                className={`rounded-md px-2 py-0.5 font-mono text-[0.7rem] ${MARK_STYLE[r.status]}`}>
              {dayText(r.class_date, { day: "numeric", month: "short" })} · {r.status[0].toUpperCase()}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}
