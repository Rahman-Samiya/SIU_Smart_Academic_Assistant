import { AlertTriangle, RotateCw } from "lucide-react";
import { isRouteErrorResponse, Link, useRouteError } from "react-router-dom";
import { roleHome } from "@/lib/format";
import { useAuth } from "@/store/auth";

/** Shown instead of a blank screen when a page crashes or its code can't be downloaded
 * (e.g. the app was updated while the tab was open). */
export default function RouteError({ inPanel = false }: { inPanel?: boolean }) {
  const error = useRouteError();
  const user = useAuth((s) => s.user);
  const stale = error instanceof Error && /dynamically imported module|Loading chunk|Failed to fetch/i.test(error.message);
  if (import.meta.env.DEV) console.error(error);
  const detail = isRouteErrorResponse(error) ? `${error.status} ${error.statusText}` : error instanceof Error ? error.message : null;
  return (
    <div className={`grid place-items-center px-4 text-center ${inPanel ? "py-20" : "min-h-screen bg-bg"}`} role="alert">
      <div className="flex max-w-md flex-col items-center gap-3">
        <AlertTriangle size={32} className="text-danger" />
        <h1 className="text-2xl font-bold">{stale ? "The app was updated" : "Something went wrong on this page"}</h1>
        <p className="text-muted">
          {stale ? "Reload to get the latest version." : "Reload to try again. If it keeps happening, tell the academic office what you were doing."}
        </p>
        {detail && !stale && <p className="max-w-full truncate font-mono text-xs text-muted" title={detail}>{detail}</p>}
        <div className="mt-2 flex gap-4">
          <button onClick={() => window.location.reload()} className="inline-flex items-center gap-1.5 font-semibold text-brand-sky hover:underline">
            <RotateCw size={15} /> Reload
          </button>
          <Link to={user ? roleHome[user.role] : "/login"} className="font-semibold text-brand-sky hover:underline">
            {user ? "Dashboard" : "Sign in"}
          </Link>
        </div>
      </div>
    </div>
  );
}
