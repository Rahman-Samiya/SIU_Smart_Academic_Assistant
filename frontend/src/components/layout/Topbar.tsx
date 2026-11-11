import { Bot, LogOut, Menu, Moon, Sun } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { logout } from "@/api/auth";
import type { Role } from "@/api/types";
import { useTheme } from "@/hooks/useTheme";
import { todayLabel } from "@/lib/format";
import { ROLE_LABEL } from "@/routes/navigation";
import { useAuth } from "@/store/auth";
import { queryClient } from "@/lib/queryClient";
import { NotificationBell } from "./NotificationBell";

export function Topbar({ role, onMenu }: { role: Role; onMenu: () => void }) {
  const user = useAuth((s) => s.user);
  const clear = useAuth((s) => s.clear);
  const { theme, toggle } = useTheme();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const assistant = `/${role}/assistant`;
  const [signingOut, setSigningOut] = useState(false);

  async function handleLogout() {
    setSigningOut(true);
    try {
      await logout();
    } catch {
      /* Even if the server is unreachable, sign out locally. */
    }
    queryClient.clear();
    clear();
    navigate("/login", { replace: true });
  }

  const initials = (user?.full_name ?? "?").split(" ").map((p) => p[0]).slice(0, 2).join("");

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-bg/85 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4 sm:px-6 lg:px-8">
        <button onClick={onMenu} className="-ml-1 rounded-lg p-2 hover:bg-sunken lg:hidden" aria-label="Open menu">
          <Menu size={20} />
        </button>
        <span className="hidden font-mono text-xs text-muted sm:inline">{todayLabel()}</span>

        <div className="ml-auto flex items-center gap-2">
          {pathname !== assistant && (
            <Link to={assistant} title="Ask SIU Assistant"
                  className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-sm font-semibold text-ink hover:border-brand-sky hover:bg-soft-sky">
              <Bot size={16} className="text-brand-sky" /> <span className="hidden sm:inline">Ask</span>
            </Link>
          )}
          <NotificationBell />
          <button
            onClick={toggle}
            className="rounded-lg p-2 text-muted hover:bg-sunken hover:text-ink"
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            title={theme === "dark" ? "Light mode" : "Dark mode"}
          >
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </button>

          <div className="flex items-center gap-3 border-l border-line pl-3">
            <div className="hidden text-right leading-tight sm:block">
              <div className="text-sm font-semibold">{user?.full_name}</div>
              <div className="text-xs text-muted">{ROLE_LABEL[role]}</div>
            </div>
            <span className="grid h-9 w-9 place-items-center rounded-full bg-brand-navy font-display text-sm font-bold text-white ring-2 ring-brand-sun/70 dark:bg-soft-sky dark:text-ink">
              {initials}
            </span>
            <button
              onClick={handleLogout}
              disabled={signingOut}
              className="rounded-lg p-2 text-muted hover:bg-sunken hover:text-ink disabled:opacity-50"
              aria-label="Sign out"
              title="Sign out"
            >
              <LogOut size={18} />
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
