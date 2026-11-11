import { X } from "lucide-react";
import { NavLink } from "react-router-dom";
import type { Role } from "@/api/types";
import { NAVIGATION, ROLE_LABEL } from "@/routes/navigation";

export function Sidebar({ role, onClose }: { role: Role; onClose?: () => void }) {
  return (
    <aside className="flex h-full flex-col gap-6 overflow-y-auto bg-side px-3 py-5 text-side-ink">
      <div className="flex items-center justify-between gap-2 px-2">
        <div className="flex items-center gap-3">
          <img src="/siu-logo.png" alt="SIU logo" className="h-10 w-10 rounded-full bg-white p-0.5" />
          <div className="leading-tight">
            <div className="font-display text-[0.95rem] font-bold">SIU Smart Assistant</div>
            <div className="text-xs text-side-muted">{ROLE_LABEL[role]} panel</div>
          </div>
        </div>
        {onClose && (
          <button onClick={onClose} className="rounded-md p-1.5 text-side-muted hover:bg-white/10 hover:text-side-ink" aria-label="Close menu">
            <X size={18} />
          </button>
        )}
      </div>

      <nav className="flex flex-col gap-4" aria-label={`${ROLE_LABEL[role]} navigation`}>
        {NAVIGATION[role].map((group, gi) => (
          <div key={gi} className="flex flex-col gap-0.5">
            {group.title && (
              <div className="px-3 pb-1 font-mono text-[0.66rem] uppercase tracking-[0.12em] text-side-muted">{group.title}</div>
            )}
            {group.items.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.path}
                  to={item.path === "" ? `/${role}` : `/${role}/${item.path}`}
                  end={item.path === ""}
                  title={item.summary}
                  className={({ isActive }) =>
                    `group flex items-center gap-3 rounded-lg px-3 py-2 text-[0.92rem] transition-colors ${
                      isActive
                        ? "bg-white/10 text-white shadow-[inset_3px_0_0_rgb(var(--sun))]"
                        : "text-side-ink/90 hover:bg-white/5 hover:text-white"
                    }`
                  }
                >
                  <Icon size={17} strokeWidth={1.9} className="shrink-0 opacity-80 group-hover:opacity-100" />
                  <span className="flex-1 truncate">{item.label}</span>
                </NavLink>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="mt-auto px-3 text-[0.72rem] leading-snug text-side-muted">
        Sylhet International University
        <br />
        Estd 2001
      </div>
    </aside>
  );
}
