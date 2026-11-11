import { Bell, CheckCheck, Mail } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAction, usePreferences } from "@/api/engagement";
import { useNotifications, useRoutineAction } from "@/api/routine";

function ago(iso: string): string {
  const t = new Date(/[zZ]$/.test(iso) ? iso : `${iso}Z`).getTime();
  const m = Math.max(0, Math.round((Date.now() - t) / 60000));
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  return h < 24 ? `${h} h ago` : `${Math.round(h / 24)} d ago`;
}

export function NotificationBell() {
  const q = useNotifications();
  const read = useRoutineAction<{ ids?: number[] }>("post", () => "/me/notifications/read");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const unread = q.data?.unread ?? 0;
  const prefs = usePreferences(open);
  const setPrefs = useAction<{ email_notifications: boolean }>("put", () => "/me/preferences", { refresh: [["me", "preferences"]] });

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    window.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); window.removeEventListener("keydown", esc); };
  }, [open]);

  return (
    <div className="relative" ref={box}>
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`}
              className="relative rounded-lg p-2 text-muted hover:bg-sunken hover:text-ink">
        <Bell size={18} />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 grid h-[18px] min-w-[18px] place-items-center rounded-full bg-brand-sun px-1 font-mono text-[0.62rem] font-bold text-[#0E2341]">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 top-11 z-40 flex w-[min(92vw,380px)] flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-window">
          <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
            <span className="font-semibold">Notifications</span>
            {unread > 0 && (
              <button className="flex items-center gap-1 text-xs font-semibold text-brand-sky hover:underline" onClick={() => read.mutate({})}>
                <CheckCheck size={14} /> Mark all read
              </button>
            )}
          </div>
          <ul className="max-h-[60vh] divide-y divide-line overflow-y-auto">
            {(q.data?.items ?? []).length === 0 && <li className="px-4 py-6 text-center text-sm text-muted">Nothing yet.</li>}
            {q.data?.items.map((n) => (
              <li key={n.id}>
                <button className={`flex w-full gap-3 px-4 py-3 text-left hover:bg-sunken ${n.is_read ? "" : "bg-soft-sun/30"}`}
                        onClick={() => {
                          if (!n.is_read) read.mutate({ ids: [n.id] });
                          setOpen(false);
                          if (n.link) navigate(n.link);
                        }}>
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${n.is_read ? "bg-transparent" : "bg-brand-sun"}`} />
                  <span className="flex min-w-0 flex-col">
                    <span className="text-sm font-semibold">{n.title}</span>
                    {n.body && <span className="text-sm text-muted">{n.body}</span>}
                    <span className="mt-0.5 font-mono text-[0.68rem] text-muted">{ago(n.created_at)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {prefs.data?.email_available && (
            <label className="flex cursor-pointer items-center gap-2 border-t border-line px-4 py-2.5 text-sm">
              <Mail size={15} className="text-muted" />
              <span className="flex-1">Also email me at <span className="font-mono text-xs">{prefs.data.email}</span></span>
              <input type="checkbox" checked={prefs.data.email_notifications} disabled={setPrefs.isPending}
                     onChange={(e) => setPrefs.mutate({ email_notifications: e.target.checked })} />
            </label>
          )}
        </div>
      )}
    </div>
  );
}
