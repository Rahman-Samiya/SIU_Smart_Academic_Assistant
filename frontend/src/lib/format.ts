const TZ = "Asia/Dhaka";

/** Good morning / afternoon / evening, by Dhaka time. */
export function greeting(now = new Date()): string {
  const hour = Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hourCycle: "h23", timeZone: TZ }).format(now));
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

/** "Friday, 6 Nov" in Dhaka time. */
export function todayLabel(now = new Date()): string {
  return new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "short", timeZone: TZ }).format(now);
}

/** "6 Nov 2026" from an ISO string (API timestamps are UTC without a zone). */
export function shortDate(iso: string | null): string {
  if (!iso) return "";
  const normalised = /^\d{4}-\d{2}-\d{2}$/.test(iso)
    ? `${iso}T06:00:00Z` // a calendar date: noon in Dhaka, so it never shifts a day
    : /[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`;
  const d = new Date(normalised);
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: TZ }).format(d);
}

export function firstName(fullName: string): string {
  return fullName.split(" ")[0] ?? fullName;
}

export const roleHome = { admin: "/admin", teacher: "/teacher", student: "/student" } as const;
