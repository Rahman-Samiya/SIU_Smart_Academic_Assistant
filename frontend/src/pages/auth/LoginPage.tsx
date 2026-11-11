import { ArrowRight, CalendarDays, Eye, EyeOff, FileQuestion, MessageSquareText } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { login } from "@/api/auth";
import { errorMessage } from "@/api/client";
import { roleHome } from "@/lib/format";
import { useAuth } from "@/store/auth";

// Demo accounts from the seed script; shown only in development builds.
const DEMO = [
  { role: "Admin", email: "admin@siu.edu.bd" },
  { role: "Teacher", email: "rahim@siu.edu.bd" },
  { role: "Student", email: "student@siu.edu.bd" },
];
const DEMO_PASSWORD = "Siu@12345";

const FEATURES = [
  { icon: CalendarDays, title: "Class & exam routines", text: "Generated without clashes, with your room and seat." },
  { icon: FileQuestion, title: "Question bank", text: "Past questions by course, year and topic, plus AI practice." },
  { icon: MessageSquareText, title: "SIU Assistant", text: "Ask in Bangla, English or Banglish." },
];

export default function LoginPage() {
  const setSession = useAuth((s) => s.setSession);
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const data = await login(email, password);
      setSession(data);
      const home = roleHome[data.user.role];
      navigate(from && from.startsWith(home) ? from : home, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen grid-cols-1 lg:grid-cols-[1.05fr_1fr]">
      {/* Brand panel */}
      <aside className="relative hidden overflow-hidden border-r border-white/5 bg-side px-12 py-12 text-side-ink lg:flex lg:flex-col">
        <div
          aria-hidden
          className="pointer-events-none absolute -right-40 -top-40 h-[520px] w-[520px] rounded-full opacity-[0.07]"
          style={{ background: "radial-gradient(circle, rgb(var(--sun)) 0%, transparent 70%)" }}
        />
        <div className="flex items-center gap-4">
          <div className="grid h-16 w-16 place-items-center rounded-full bg-white ring-4 ring-white/10">
            <img src="/siu-logo.png" alt="Sylhet International University logo" className="h-14 w-14" />
          </div>
          <div className="leading-tight">
            <div className="font-display text-lg font-bold text-white">Sylhet International University</div>
            <div className="font-mono text-xs uppercase tracking-[0.14em] text-side-muted">Estd 2001</div>
          </div>
        </div>

        <div className="my-auto flex max-w-lg flex-col gap-8 py-12">
          <div className="flex flex-col gap-3">
            <h1 className="font-display text-[2.6rem] font-extrabold leading-[1.05] tracking-tight text-white">
              SIU Smart <span className="text-brand-sun">Academic</span> Assistant
            </h1>
            <p className="text-lg text-side-ink/85">আপনার ক্লাস, পরীক্ষা আর প্রশ্নব্যাংক এক জায়গায়।</p>
          </div>
          <ul className="flex flex-col gap-5">
            {FEATURES.map(({ icon: Icon, title, text }) => (
              <li key={title} className="flex gap-4">
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-white/[0.07] text-brand-sun">
                  <Icon size={19} />
                </span>
                <div>
                  <div className="font-semibold text-white">{title}</div>
                  <div className="text-sm text-side-muted">{text}</div>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <div className="max-w-sm rounded-xl bg-white/[0.06] p-4 text-sm">
          <div className="ml-auto w-fit rounded-xl rounded-br-sm bg-white px-3 py-1.5 text-[#0E2341]">Amar next exam kobe?</div>
          <div className="mt-2 w-fit max-w-[90%] rounded-xl rounded-bl-sm bg-white/10 px-3 py-1.5">
            Tomar next exam CSE-301, Sunday 10:00 e, Room 402, Seat B-17.
          </div>
        </div>
      </aside>

      {/* Form */}
      <main className="flex min-w-0 items-center justify-center px-4 py-12 sm:px-8">
        <div className="flex w-full max-w-sm flex-col gap-8">
          <div className="flex items-center gap-3 lg:hidden">
            <img src="/siu-logo.png" alt="SIU logo" className="h-12 w-12 rounded-full bg-white p-0.5 ring-1 ring-line" />
            <div className="font-display text-lg font-bold leading-tight">SIU Smart Academic Assistant</div>
          </div>

          <div className="flex flex-col gap-1">
            <h2 className="text-2xl font-bold tracking-tight">Sign in</h2>
            <p className="text-muted">Use your SIU email and password.</p>
          </div>

          <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
            <label className="flex flex-col gap-1.5" htmlFor="email">
              <span className="text-sm font-semibold">Email</span>
              <input
                id="email" type="email" autoComplete="username" required value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="h-11 rounded-lg border border-line bg-surface px-3 outline-none transition focus:border-brand-sky focus:ring-2 focus:ring-brand-sky/20"
                placeholder="you@siu.edu.bd"
              />
            </label>
            <label className="flex flex-col gap-1.5" htmlFor="password">
              <span className="text-sm font-semibold">Password</span>
              <div className="relative">
                <input
                  id="password" type={showPassword ? "text" : "password"} autoComplete="current-password" required
                  value={password} onChange={(e) => setPassword(e.target.value)}
                  className="h-11 w-full rounded-lg border border-line bg-surface px-3 pr-11 outline-none transition focus:border-brand-sky focus:ring-2 focus:ring-brand-sky/20"
                />
                <button
                  type="button" onClick={() => setShowPassword((v) => !v)}
                  className="absolute inset-y-0 right-0 grid w-11 place-items-center text-muted hover:text-ink"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </label>

            {error && (
              <p className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">{error}</p>
            )}

            <button
              type="submit" disabled={busy || !email || !password}
              className="mt-1 inline-flex h-11 items-center justify-center gap-2 rounded-lg bg-brand-navy font-semibold text-white transition hover:bg-brand-navy/90 disabled:cursor-not-allowed disabled:opacity-60 dark:bg-brand-sky dark:text-[#06101c] dark:hover:bg-brand-sky/90"
            >
              {busy ? "Signing in…" : <>Sign in <ArrowRight size={17} /></>}
            </button>
            <p className="text-center text-sm text-muted">Forgot your password? Contact the academic office.</p>
          </form>

          {import.meta.env.DEV && (
            <div className="flex flex-col gap-2 rounded-xl border border-dashed border-line p-4">
              <span className="eyebrow">Demo accounts · password {DEMO_PASSWORD}</span>
              <div className="flex flex-wrap gap-2">
                {DEMO.map((d) => (
                  <button
                    key={d.email} type="button"
                    onClick={() => { setEmail(d.email); setPassword(DEMO_PASSWORD); setError(null); }}
                    className="rounded-full border border-line bg-surface px-3 py-1 text-sm hover:border-brand-sky"
                  >
                    {d.role}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
