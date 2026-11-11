import { useEffect, useId, useState, type FormEvent } from "react";
import { errorMessage } from "@/api/client";
import { Field, inputClass, Select, type Option } from "@/components/ui/form";
import { Button, Modal } from "@/components/ui/overlay";

export type FieldType = "text" | "email" | "number" | "date" | "select" | "checkbox" | "list";

export interface FieldDef {
  name: string;
  label: string;
  type?: FieldType;
  required?: boolean;
  options?: Option[];
  hint?: string;
  placeholder?: string;
  createOnly?: boolean; // shown only when creating
  wide?: boolean; // spans both columns
  step?: number;
  min?: number;
  max?: number;
  showIf?: (values: Values) => boolean;
}

export type Values = Record<string, unknown>;

/** Turn form state into the JSON body: numbers as numbers, "a; b" lists as arrays, blanks as null. */
function toPayload(fields: FieldDef[], values: Values): Values {
  const out: Values = {};
  for (const f of fields) {
    const v = values[f.name];
    if (f.type === "checkbox") out[f.name] = Boolean(v);
    else if (f.type === "number" || (f.type === "select" && typeof v === "string" && /^\d+$/.test(v) && f.name.endsWith("_id")))
      out[f.name] = v === "" || v === undefined || v === null ? null : Number(v);
    else if (f.type === "list")
      out[f.name] = String(v ?? "").split(/[;,]/).map((s) => s.trim()).filter(Boolean);
    else out[f.name] = v === "" || v === undefined ? null : v;
  }
  return out;
}

/**
 * Create / edit dialog driven by field definitions. On edit, only changed fields
 * are sent (PATCH). Server validation messages are shown at the top.
 */
export function EntityFormDialog(props: {
  open: boolean;
  title: string;
  description?: string;
  fields: FieldDef[];
  initial: Values;
  editing: boolean;
  submitLabel: string;
  onClose: () => void;
  onSubmit: (body: Values) => Promise<unknown>;
}) {
  const formId = useId();
  const [values, setValues] = useState<Values>(props.initial);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (props.open) {
      setValues(props.initial);
      setError(null);
      setBusy(false);
    }
    // Reset only when the dialog opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.open]);

  const visible = props.fields.filter((f) => (!f.createOnly || !props.editing) && (!f.showIf || f.showIf(values)));
  const set = (name: string, v: unknown) => setValues((s) => ({ ...s, [name]: v }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const body = toPayload(visible, values);
    let payload = body;
    if (props.editing) {
      const before = toPayload(visible, props.initial);
      payload = Object.fromEntries(Object.entries(body).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(before[k])));
      if (Object.keys(payload).length === 0) {
        props.onClose();
        return;
      }
    }
    setBusy(true);
    try {
      await props.onSubmit(payload);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <Modal
      open={props.open}
      onClose={props.onClose}
      title={props.title}
      description={props.description}
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={props.onClose}>Cancel</Button>
          <Button type="submit" form={formId} disabled={busy}>{busy ? "Saving…" : props.submitLabel}</Button>
        </>
      }
    >
      <form id={formId} onSubmit={submit} className="grid grid-cols-1 gap-4 sm:grid-cols-2" noValidate>
        {error && (
          <p className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger sm:col-span-2" role="alert">{error}</p>
        )}
        {visible.map((f) => {
          const id = `${formId}-${f.name}`;
          const v = values[f.name];
          if (f.type === "checkbox") {
            return (
              <label key={f.name} htmlFor={id} className={`flex items-start gap-3 rounded-lg border border-line px-3 py-2.5 ${f.wide ? "sm:col-span-2" : ""}`}>
                <input id={id} type="checkbox" checked={Boolean(v)} onChange={(e) => set(f.name, e.target.checked)}
                       className="mt-1 h-4 w-4 accent-[rgb(var(--green))]" />
                <span className="flex flex-col">
                  <span className="text-sm font-semibold">{f.label}</span>
                  {f.hint && <span className="text-xs text-muted">{f.hint}</span>}
                </span>
              </label>
            );
          }
          return (
            <Field key={f.name} id={id} label={f.label} required={f.required} hint={f.hint} className={f.wide ? "sm:col-span-2" : ""}>
              {f.type === "select" ? (
                <Select id={id} value={v as string} onChange={(x) => set(f.name, x)} options={f.options ?? []}
                        placeholder={f.placeholder ?? "Choose…"} />
              ) : (
                <input
                  id={id}
                  type={f.type === "list" ? "text" : f.type ?? "text"}
                  value={(Array.isArray(v) ? v.join("; ") : (v as string | number | undefined)) ?? ""}
                  onChange={(e) => set(f.name, e.target.value)}
                  placeholder={f.placeholder}
                  step={f.step}
                  min={f.min}
                  max={f.max}
                  required={f.required}
                  className={inputClass}
                />
              )}
            </Field>
          );
        })}
      </form>
    </Modal>
  );
}
