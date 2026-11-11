import { CheckCircle2, X, XCircle } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { create } from "zustand";

/* ---------------------------------------------------------------- Modal --- */

export function Modal(props: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  size?: "md" | "lg" | "xl";
}) {
  const { open, onClose } = props;
  const titleId = useId();
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    // Focus the first field (or the panel) when opening.
    requestAnimationFrame(() => {
      const first = panel.current?.querySelector<HTMLElement>("input, select, textarea, button[data-autofocus]");
      (first ?? panel.current)?.focus();
    });
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
      previous?.focus();
    };
  }, [open, onClose]);

  if (!open) return null;
  const width = { md: "max-w-lg", lg: "max-w-2xl", xl: "max-w-4xl" }[props.size ?? "md"];
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-6" role="presentation">
      <button className="absolute inset-0 bg-[#06101c]/50" aria-label="Close dialog" onClick={onClose} tabIndex={-1} />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className={`relative flex max-h-[92vh] w-full ${width} flex-col rounded-t-2xl border border-line bg-surface shadow-window outline-none sm:rounded-2xl`}
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-4">
          <div className="flex flex-col gap-0.5">
            <h2 id={titleId} className="text-lg font-bold">{props.title}</h2>
            {props.description && <p className="text-sm text-muted">{props.description}</p>}
          </div>
          <button onClick={onClose} className="-mr-2 rounded-lg p-1.5 text-muted hover:bg-sunken hover:text-ink" aria-label="Close">
            <X size={18} />
          </button>
        </div>
        <div className="overflow-y-auto px-6 py-5">{props.children}</div>
        {props.footer && (
          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-6 py-4">{props.footer}</div>
        )}
      </div>
    </div>
  );
}

export function ConfirmDialog(props: {
  open: boolean;
  title: string;
  message: ReactNode;
  confirmLabel: string;
  tone?: "danger" | "primary";
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Modal
      open={props.open}
      onClose={props.onCancel}
      title={props.title}
      footer={
        <>
          <Button variant="ghost" onClick={props.onCancel}>Cancel</Button>
          <Button variant={props.tone === "danger" ? "danger" : "primary"} onClick={props.onConfirm} disabled={props.busy} data-autofocus>
            {props.busy ? "Working…" : props.confirmLabel}
          </Button>
        </>
      }
    >
      <div className="text-muted">{props.message}</div>
    </Modal>
  );
}

/* --------------------------------------------------------------- Button --- */

type Variant = "primary" | "secondary" | "ghost" | "danger";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-brand-navy text-white hover:bg-brand-navy/90 dark:bg-brand-sky dark:text-[#06101c] dark:hover:bg-brand-sky/90",
  secondary: "border border-line bg-surface text-ink hover:border-brand-sky/60 hover:bg-sunken",
  ghost: "text-muted hover:bg-sunken hover:text-ink",
  danger: "bg-danger text-white hover:bg-danger/90",
};

export function Button({
  variant = "primary", size = "md", className = "", ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" }) {
  const sizing = size === "sm" ? "h-8 px-3 text-sm gap-1.5" : "h-10 px-4 gap-2";
  return (
    <button
      type="button"
      className={`inline-flex shrink-0 items-center justify-center rounded-lg font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${sizing} ${VARIANTS[variant]} ${className}`}
      {...rest}
    />
  );
}

/* --------------------------------------------------------------- Toasts --- */

interface Toast { id: number; tone: "success" | "error"; message: string }
interface ToastState { toasts: Toast[]; push: (tone: Toast["tone"], message: string) => void; dismiss: (id: number) => void }

let nextId = 1;
export const useToasts = create<ToastState>((set, get) => ({
  toasts: [],
  push: (tone, message) => {
    const id = nextId++;
    set({ toasts: [...get().toasts, { id, tone, message }] });
    setTimeout(() => get().dismiss(id), tone === "error" ? 7000 : 4000);
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
}));

export const toast = {
  success: (m: string) => useToasts.getState().push("success", m),
  error: (m: string) => useToasts.getState().push("error", m),
};

export function Toaster() {
  const { toasts, dismiss } = useToasts();
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(92vw,380px)] flex-col gap-2" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} role={t.tone === "error" ? "alert" : "status"}
             className="pointer-events-auto flex items-start gap-3 rounded-xl border border-line bg-surface px-4 py-3 shadow-window">
          {t.tone === "success"
            ? <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-brand-green" />
            : <XCircle size={18} className="mt-0.5 shrink-0 text-danger" />}
          <p className="flex-1 text-sm">{t.message}</p>
          <button onClick={() => dismiss(t.id)} className="text-muted hover:text-ink" aria-label="Dismiss"><X size={16} /></button>
        </div>
      ))}
    </div>
  );
}
