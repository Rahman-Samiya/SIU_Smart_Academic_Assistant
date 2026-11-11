import { Search } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

export const inputClass =
  "h-10 w-full rounded-lg border border-line bg-surface px-3 text-[0.95rem] outline-none transition " +
  "placeholder:text-muted/70 focus:border-brand-sky focus:ring-2 focus:ring-brand-sky/20 disabled:opacity-60";

export function Field(props: { id: string; label: string; required?: boolean; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={`flex min-w-0 flex-col gap-1.5 ${props.className ?? ""}`}>
      <label htmlFor={props.id} className="text-sm font-semibold">
        {props.label}
        {props.required && <span className="text-danger"> *</span>}
      </label>
      {props.children}
      {props.hint && <p className="text-xs text-muted">{props.hint}</p>}
    </div>
  );
}

export interface Option { value: string | number; label: string }

export function Select(props: {
  id: string; value: string | number | null | undefined; onChange: (v: string) => void;
  options: Option[]; placeholder?: string; className?: string; disabled?: boolean; "aria-label"?: string;
}) {
  return (
    <select
      id={props.id}
      value={props.value ?? ""}
      onChange={(e) => props.onChange(e.target.value)}
      disabled={props.disabled}
      aria-label={props["aria-label"]}
      className={`${inputClass} pr-8 ${props.className ?? ""}`}
    >
      {props.placeholder !== undefined && <option value="">{props.placeholder}</option>}
      {props.options.map((o) => (
        <option key={o.value} value={o.value}>{o.label}</option>
      ))}
    </select>
  );
}

/** Search box that reports its value 300 ms after typing stops. */
export function SearchInput({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  useEffect(() => {
    if (text === value) return;
    const t = setTimeout(() => onChange(text), 300);
    return () => clearTimeout(t);
  }, [text, value, onChange]);
  return (
    <div className="relative w-full sm:w-72">
      <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
      <input
        type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder}
        aria-label={placeholder} className={`${inputClass} pl-9`}
      />
    </div>
  );
}
