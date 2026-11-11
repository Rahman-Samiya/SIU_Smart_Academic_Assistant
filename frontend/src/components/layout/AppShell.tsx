import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import type { Role } from "@/api/types";
import { Sidebar } from "./Sidebar";
import { Topbar } from "./Topbar";

/**
 * Panel frame shared by all three roles: navy sidebar (drawer on small screens),
 * top bar, and the routed page.
 */
export function AppShell({ role }: { role: Role }) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const location = useLocation();

  useEffect(() => setDrawerOpen(false), [location.pathname]); // close drawer after navigating

  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setDrawerOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[264px_1fr]">
      {/* Desktop sidebar */}
      <div className="hidden bg-side lg:block">
        <div className="sticky top-0 h-screen">
          <Sidebar role={role} />
        </div>
      </div>

      {/* Mobile drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <button className="absolute inset-0 bg-black/40" aria-label="Close menu" onClick={() => setDrawerOpen(false)} />
          <div className="relative h-full w-[280px] max-w-[85vw] shadow-window">
            <Sidebar role={role} onClose={() => setDrawerOpen(false)} />
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-col">
        <Topbar role={role} onMenu={() => setDrawerOpen(true)} />
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 pb-16 pt-6 sm:px-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
