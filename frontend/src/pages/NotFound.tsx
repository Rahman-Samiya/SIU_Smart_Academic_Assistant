import { Link } from "react-router-dom";
import { roleHome } from "@/lib/format";
import { useAuth } from "@/store/auth";

export default function NotFound({ inPanel = false }: { inPanel?: boolean }) {
  const user = useAuth((s) => s.user);
  const home = user ? roleHome[user.role] : "/login";
  return (
    <div className={`grid place-items-center px-4 text-center ${inPanel ? "py-20" : "min-h-screen"}`}>
      <div className="flex max-w-sm flex-col items-center gap-3">
        <span className="font-mono text-sm text-muted">404</span>
        <h1 className="text-2xl font-bold">This page doesn't exist</h1>
        <p className="text-muted">The link may be old, or the address has a typo.</p>
        <Link to={home} className="mt-2 font-semibold text-brand-sky hover:underline">
          {user ? "Back to your dashboard" : "Go to sign in"}
        </Link>
      </div>
    </div>
  );
}
