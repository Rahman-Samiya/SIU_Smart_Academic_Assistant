import { Fragment, type ReactNode } from "react";

/**
 * The small Markdown subset the assistant writes: paragraphs, "- " / "1. " lists, **bold**,
 * *italic*, `code` and [n] document citations. Rendered as React elements (never as HTML), so
 * nothing in an answer can inject markup.
 */
export function Markdown({ text, onCite }: { text: string; onCite?: (n: number) => void }) {
  const blocks: ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let para: string[] = [];

  const flushPara = () => {
    if (para.length) blocks.push(<p key={blocks.length}>{inline(para.join("\n"), onCite)}</p>);
    para = [];
  };
  const flushList = () => {
    if (list) {
      const Tag = list.ordered ? "ol" : "ul";
      blocks.push(
        <Tag key={blocks.length} className={`${list.ordered ? "list-decimal" : "list-disc"} flex flex-col gap-1 pl-5 marker:text-muted`}>
          {list.items.map((it, i) => <li key={i}>{inline(it, onCite)}</li>)}
        </Tag>,
      );
    }
    list = null;
  };

  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    const bullet = /^\s*[-*•]\s+(.*)$/.exec(line);
    const numbered = /^\s*\d+[.)]\s+(.*)$/.exec(line);
    if (bullet || numbered) {
      flushPara();
      const ordered = !!numbered;
      if (!list || list.ordered !== ordered) { flushList(); list = { ordered, items: [] }; }
      list.items.push((bullet ?? numbered)![1]);
    } else if (!line.trim()) {
      flushPara();
      flushList();
    } else {
      flushList();
      para.push(line.replace(/^#{1,6}\s+(.*)$/, "**$1**"));
    }
  }
  flushPara();
  flushList();
  return <div className="flex flex-col gap-2 break-words">{blocks}</div>;
}

function inline(text: string, onCite?: (n: number) => void): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[\d{1,2}\]|\n)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    const key = out.length;
    if (tok === "\n") out.push(<br key={key} />);
    else if (tok.startsWith("**")) out.push(<strong key={key} className="font-semibold">{tok.slice(2, -2)}</strong>);
    else if (tok.startsWith("`")) out.push(<code key={key} className="rounded bg-sunken px-1 font-mono text-[0.85em]">{tok.slice(1, -1)}</code>);
    else if (tok.startsWith("[")) {
      const n = Number(tok.slice(1, -1));
      out.push(
        <button key={key} type="button" onClick={() => onCite?.(n)} title={`Source ${n}`}
                className="mx-0.5 inline-grid h-[1.15rem] min-w-[1.15rem] place-items-center rounded bg-soft-sky px-1 align-text-top font-mono text-[0.65rem] font-semibold text-ink hover:bg-brand-sky hover:text-white">
          {n}
        </button>,
      );
    } else out.push(<em key={key}>{tok.slice(1, -1)}</em>);
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out.map((x, i) => (typeof x === "string" ? <Fragment key={`t${i}`}>{x}</Fragment> : x));
}
