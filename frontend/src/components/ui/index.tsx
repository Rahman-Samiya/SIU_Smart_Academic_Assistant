import { AlertTriangle, Pin } from "lucide-react";
import type { ReactNode } from "react";
import type { Notice } from "@/api/types";
import { errorMessage } from "@/api/client";
import { shortDate } from "@/lib/format";

/** Page title block: eyebrow, heading, optional description and actions. */
export function PageHeader(props: { eyebrow?: string; title: ReactNode; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="flex min-w-0 flex-col gap-1">
        {props.eyebrow && <span className="eyebrow">{props.eyebrow}</span>}
        <h1 className="text-2xl font-bold tracking-tight sm:text-[1.75rem]">{props.title}</h1>
        {props.description && <p className="max-w-[65ch] text-muted">{props.description}</p>}
      </div>
      {props.actions && <div className="flex flex-wrap items-center gap-2">{props.actions}</div>}
    </div>
  );
}

/** Bordered section with a title row. */
export function Panel(props: { title: ReactNode; meta?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card flex min-w-0 flex-col gap-4 p-5 ${props.className ?? ""}`}>
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-base font-bold">{props.title}</h2>
        {props.meta && <span className="font-mono text-xs text-muted">{props.meta}</span>}
      </div>
      {props.children}
    </section>
  );
}

export function StatTile(props: { label: string; value: number | string; hint?: string }) {
  return (
    <div className="card flex flex-col gap-1 px-5 py-4">
      <span className="eyebrow">{props.label}</span>
      <span className="font-display text-3xl font-extrabold tabular-nums tracking-tight">{props.value}</span>
      {props.hint && <span className="text-sm text-muted">{props.hint}</span>}
    </div>
  );
}

type Tone = "neutral" | "green" | "sky" | "sun" | "danger";
const TONES: Record<Tone, string> = {
  neutral: "bg-sunken text-muted",
  green: "bg-soft-green text-ink",
  sky: "bg-soft-sky text-ink",
  sun: "bg-soft-sun text-ink",
  danger: "bg-danger/10 text-danger",
};

export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-mono text-[0.68rem] uppercase tracking-wide ${TONES[tone]}`}>
      {children}
    </span>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`animate-pulse rounded-lg bg-sunken ${className}`} />;
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div className="card flex items-start gap-3 border-danger/30 p-5" role="alert">
      <AlertTriangle className="mt-0.5 shrink-0 text-danger" size={20} />
      <div className="flex flex-col gap-2">
        <p className="font-semibold">This page couldn't load.</p>
        <p className="text-sm text-muted">{errorMessage(error)}</p>
        {onRetry && (
          <button onClick={onRetry} className="self-start text-sm font-semibold text-brand-sky hover:underline">
            Try again
          </button>
        )}
      </div>
    </div>
  );
}

export function EmptyState({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed border-line px-6 py-8 text-center">
      <div className="text-muted">{icon}</div>
      <p className="font-semibold">{title}</p>
      {children && <p className="max-w-[48ch] text-sm text-muted">{children}</p>}
    </div>
  );
}

const TARGET_LABEL: Record<Notice["target_type"], string> = {
  all: "Everyone", department: "Department", batch: "Batch", section: "Section", offering: "Course",
};

export function NoticeList({ notices }: { notices: Notice[] }) {
  if (notices.length === 0) {
    return <p className="text-sm text-muted">No notices right now.</p>;
  }
  return (
    <ul className="flex flex-col divide-y divide-line">
      {notices.map((n) => (
        <li key={n.id} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0">
          <div className="flex flex-wrap items-center gap-2">
            {n.is_pinned && <Pin size={13} className="text-brand-sun" aria-label="Pinned" />}
            <span className="font-semibold">{n.title}</span>
          </div>
          <p className="line-clamp-3 whitespace-pre-line text-sm text-muted">{n.body}</p>
          <div className="flex gap-2 text-xs text-muted">
            <Badge>{n.target_label ?? TARGET_LABEL[n.target_type]}</Badge>
            <span className="font-mono">{shortDate(n.published_at)}</span>
          </div>
        </li>
      ))}
    </ul>
  );
}
