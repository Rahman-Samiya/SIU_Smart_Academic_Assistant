import { Navigate, Outlet, useLocation } from "react-router-dom";
import type { Role } from "@/api/types";
import { FullPageLoader } from "@/components/ui/FullPageLoader";
import { roleHome } from "@/lib/format";
import { useAuth } from "@/store/auth";

/** Panel guard: signed-in users of `role` only. Others go to login or their own panel. */
export function RequireRole({ role }: { role: Role }) {
  const { status, user } = useAuth();
  const location = useLocation();
  if (status === "loading") return <FullPageLoader />;
  if (status === "anonymous" || !user) {
    // Keep the query too: a scanned attendance QR link (?t=&c=) must survive signing in.
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }
  if (user.role !== role) return <Navigate to={roleHome[user.role]} replace />;
  return <Outlet />;
}

/** "/" sends each user to their panel. */
export function HomeRedirect() {
  const { status, user } = useAuth();
  if (status === "loading") return <FullPageLoader />;
  return <Navigate to={user ? roleHome[user.role] : "/login"} replace />;
}

/** Login page is for signed-out users only. */
export function PublicOnly() {
  const { status, user } = useAuth();
  const location = useLocation();
  if (status === "loading") return <FullPageLoader />;
  if (user) {
    // Same target as the login page's own redirect, so a deep link (e.g. a scanned attendance QR)
    // isn't replaced by the dashboard when this guard re-renders after sign-in.
    const from = (location.state as { from?: string } | null)?.from;
    const home = roleHome[user.role];
    return <Navigate to={from && from.startsWith(home) ? from : home} replace />;
  }
  return <Outlet />;
}
