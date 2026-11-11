import { MessageCircleQuestion, ThumbsDown } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { INTENT_LABEL, LANG_LABEL, useChatInsights, type ChatQA, type CountRow } from "@/api/chat";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton, StatTile } from "@/components/ui";
import { shortDate } from "@/lib/format";

export default function ChatInsightsPage() {
  const q = useChatInsights();
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Assistant" title="Chat insights"
                  description="What people ask the assistant, in which language, and which questions it couldn't answer. Use the gaps to add documents to the knowledge base." />
      {!d ? <Skeleton className="h-96" /> : d.questions === 0 ? (
        <EmptyState icon={<MessageCircleQuestion size={28} />} title="No questions yet">
          Once students and teachers use Ask SIU Assistant, their questions are summarised here.
        </EmptyState>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile label="Questions" value={d.questions.toLocaleString()} hint={`${d.users} people · ${d.sessions} conversations`} />
            <StatTile label="Answered" value={d.answered_rate !== null ? `${Math.round(d.answered_rate * 100)}%` : "—"} hint="found in data or documents" />
            <StatTile label="Rated helpful" value={`${d.feedback_up} / ${d.feedback_up + d.feedback_down}`} hint={`${d.feedback_down} marked not helpful`} />
            <StatTile label="Avg. answer time" value={d.avg_latency_ms !== null ? `${(d.avg_latency_ms / 1000).toFixed(1)} s` : "—"} hint={`${d.ai_answers} written by AI`} />
          </div>

          <Panel title="Questions per day" meta="last 14 days"><DayColumns days={d.per_day} /></Panel>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Panel title="Topics"><BarList rows={d.by_intent} label={(k) => INTENT_LABEL[k] ?? k} /></Panel>
            <Panel title="Languages"><BarList rows={d.by_lang} label={(k) => LANG_LABEL[k as keyof typeof LANG_LABEL] ?? k} /></Panel>
            <Panel title="Asked by"><BarList rows={d.by_role} label={(k) => k[0].toUpperCase() + k.slice(1)} /></Panel>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Panel title="Not answered" meta={`${d.unanswered.length}`}>
              <QAList rows={d.unanswered} empty="Every recent question was answered from data or documents." />
              {d.unanswered.length > 0 && (
                <p className="text-xs text-muted">
                  Cover these in the <Link to="/admin/knowledge" className="font-semibold text-brand-sky hover:underline">knowledge base</Link>.
                </p>
              )}
            </Panel>
            <Panel title="Marked not helpful" meta={`${d.disliked.length}`}>
              <QAList rows={d.disliked} empty="No answers have been marked not helpful." />
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}

/** One series, so one colour; the count is printed beside each bar (that's also the table view). */
function BarList({ rows, label }: { rows: CountRow[]; label: (k: string) => string }) {
  const max = Math.max(1, ...rows.map((r) => r.count));
  const total = rows.reduce((a, r) => a + r.count, 0) || 1;
  return (
    <ul className="flex flex-col gap-2.5">
      {rows.map((r) => (
        <li key={r.key} className="grid grid-cols-[minmax(0,8.5rem)_1fr_auto] items-center gap-3 text-sm"
            title={`${label(r.key)}: ${r.count} (${Math.round((r.count / total) * 100)}%)`}>
          <span className="truncate">{label(r.key)}</span>
          <span className="h-2.5 overflow-hidden rounded-r bg-sunken">
            <span className="block h-full rounded-r bg-brand-sky" style={{ width: `${(r.count / max) * 100}%` }} />
          </span>
          <span className="w-8 text-right font-mono text-xs tabular-nums text-muted">{r.count}</span>
        </li>
      ))}
    </ul>
  );
}

function DayColumns({ days }: { days: { day: string; count: number }[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...days.map((d) => d.count));
  const shown = hover !== null ? days[hover] : null;
  return (
    <div className="flex flex-col gap-2">
      <p className="h-5 text-sm text-muted" aria-live="polite">
        {shown ? <><span className="font-semibold text-ink">{shown.count}</span> question{shown.count === 1 ? "" : "s"} on {shortDate(shown.day)}</> : "Hover a day to see its count."}
      </p>
      <div className="flex h-32 items-end gap-[2px] border-b border-line" onMouseLeave={() => setHover(null)}>
        {days.map((d, i) => (
          <button key={d.day} type="button" onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)}
                  aria-label={`${shortDate(d.day)}: ${d.count} questions`}
                  className="group flex h-full flex-1 items-end justify-center focus-visible:outline-none">
            <span className={`block w-full max-w-[2.25rem] rounded-t transition ${hover === i ? "bg-brand-navy dark:bg-brand-sky/70" : "bg-brand-sky"}`}
                  style={{ height: d.count ? `${Math.max(4, (d.count / max) * 100)}%` : "0" }} />
          </button>
        ))}
      </div>
      <div className="flex justify-between font-mono text-[0.65rem] text-muted">
        <span>{shortDate(days[0]?.day ?? null)}</span><span>{shortDate(days[days.length - 1]?.day ?? null)}</span>
      </div>
    </div>
  );
}

function QAList({ rows, empty }: { rows: ChatQA[]; empty: string }) {
  if (rows.length === 0) return <p className="text-sm text-muted">{empty}</p>;
  return (
    <ul className="flex flex-col divide-y divide-line">
      {rows.map((r) => (
        <li key={r.message_id} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-semibold">“{r.question}”</span>
            {r.feedback === -1 && <ThumbsDown size={13} className="text-danger" aria-label="Not helpful" />}
          </div>
          <p className="line-clamp-2 text-xs text-muted">{r.answer}</p>
          <div className="flex flex-wrap items-center gap-1.5">
            {r.role && <Badge>{r.role}</Badge>}
            {r.lang && <Badge tone="sky">{LANG_LABEL[r.lang]}</Badge>}
            {r.intent && <Badge>{INTENT_LABEL[r.intent] ?? r.intent}</Badge>}
            <span className="font-mono text-[0.65rem] text-muted">{shortDate(r.created_at)}</span>
          </div>
        </li>
      ))}
    </ul>
  );
}
