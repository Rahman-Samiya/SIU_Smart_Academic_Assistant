import { BookOpenCheck, Target, TrendingUp } from "lucide-react";
import { Link } from "react-router-dom";
import { useWeakTopics, type TopicStat } from "@/api/questions";
import { EmptyState, ErrorState, PageHeader, Panel, Skeleton, StatTile } from "@/components/ui";
import { shortDate } from "@/lib/format";

export default function WeakTopicsPage() {
  const q = useWeakTopics();
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  const weak = d?.topics.filter((t) => t.weak) ?? [];
  const rest = d?.topics.filter((t) => !t.weak) ?? [];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader eyebrow="Study" title="Weak topics"
                  description="Built from your practice quiz answers. A topic counts as weak when you've answered at least 3 questions on it and got under 60% right." />
      {!d ? <Skeleton className="h-72" /> : d.answered === 0 ? (
        <EmptyState icon={<Target size={28} />} title="No quiz answers yet">
          Take a <Link to="/student/quiz" className="font-semibold text-brand-sky hover:underline">practice quiz</Link> and your strong and weak topics show up here.
        </EmptyState>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <StatTile label="Quizzes" value={d.quizzes} />
            <StatTile label="Questions answered" value={d.answered} />
            <StatTile label="Overall accuracy" value={d.accuracy !== null ? `${Math.round(d.accuracy * 100)}%` : "—"} />
          </div>
          <Panel title="Practise these first" meta={`${weak.length} weak`}>
            {weak.length === 0 ? (
              <p className="flex items-center gap-2 text-sm text-brand-green"><TrendingUp size={16} /> No weak topics right now. Keep it up.</p>
            ) : <TopicList items={weak} />}
          </Panel>
          {rest.length > 0 && <Panel title="Other topics" meta={`${rest.length}`}><TopicList items={rest} /></Panel>}
        </>
      )}
    </div>
  );
}

function TopicList({ items }: { items: TopicStat[] }) {
  return (
    <ul className="flex flex-col divide-y divide-line">
      {items.map((t) => {
        const pct = Math.round(t.accuracy * 100);
        const bar = t.weak ? "bg-brand-sun" : pct >= 80 ? "bg-brand-green" : "bg-brand-sky";
        return (
          <li key={`${t.course_id}-${t.topic}`} className="grid grid-cols-1 items-center gap-x-4 gap-y-1.5 py-3 first:pt-0 last:pb-0 sm:grid-cols-[1fr_12rem_auto]">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="font-semibold">{t.topic}</span>
                <span className="font-mono text-xs text-muted">{t.course_code}</span>
              </div>
              <div className="text-xs text-muted">{t.correct} of {t.answered} right · last practised {shortDate(t.last_seen)} · {t.bank_questions} in the bank</div>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2 flex-1 overflow-hidden rounded-full bg-sunken"><span className={`block h-full rounded-full ${bar}`} style={{ width: `${pct}%` }} /></span>
              <span className="w-10 text-right font-mono text-sm">{pct}%</span>
            </div>
            <Link to={`/student/quiz?course=${t.course_id}&topic=${encodeURIComponent(t.topic)}`}
                  className="inline-flex items-center gap-1.5 justify-self-start whitespace-nowrap text-sm font-semibold text-brand-sky hover:underline sm:justify-self-end">
              <BookOpenCheck size={14} /> Practise
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
