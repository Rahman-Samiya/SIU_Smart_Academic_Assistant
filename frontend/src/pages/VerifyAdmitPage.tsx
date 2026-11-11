import { useQuery } from "@tanstack/react-query";
import { BadgeCheck, ShieldAlert } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { api, errorMessage } from "@/api/client";
import type { AdmitCheck } from "@/api/exam";
import { Skeleton } from "@/components/ui";
import { shortDate } from "@/lib/format";

/** Public page behind the QR code on every admit card: is this card genuine and current? */
export default function VerifyAdmitPage() {
  const serial = useParams().serial ?? "";
  const q = useQuery({
    queryKey: ["verify", serial],
    queryFn: async () => (await api.get<AdmitCheck>(`/verify/admit/${encodeURIComponent(serial)}`)).data,
    retry: false,
  });
  const v = q.data;
  return (
    <main className="grid min-h-screen place-items-center bg-bg px-4 py-10">
      <div className="card w-full max-w-md overflow-hidden p-0">
        <div className="flex items-center gap-3 bg-brand-navy px-6 py-4 text-white">
          <img src="/siu-logo.png" alt="" className="h-11 w-11 rounded-full bg-white p-0.5" />
          <div>
            <div className="font-display font-bold">Sylhet International University</div>
            <div className="text-sm text-white/70">Admit card check</div>
          </div>
        </div>
        <div className="flex flex-col gap-4 p-6">
          {q.isLoading ? <Skeleton className="h-40" /> : q.error ? (
            <p className="text-sm text-danger" role="alert">{errorMessage(q.error)}</p>
          ) : v && v.student_name ? (
            <>
              <div className={`flex items-center gap-3 rounded-xl px-4 py-3 ${v.valid ? "bg-soft-green" : "bg-danger/10"}`}>
                {v.valid ? <BadgeCheck size={28} className="text-brand-green" /> : <ShieldAlert size={28} className="text-danger" />}
                <div>
                  <div className="font-display text-lg font-bold">{v.valid ? "Genuine admit card" : "Not valid any more"}</div>
                  <div className="text-sm text-muted">{v.valid ? "Issued by the academic office." : `This card was ${v.status}.`}</div>
                </div>
              </div>
              <dl className="grid grid-cols-[8rem_1fr] gap-y-2 text-sm">
                {[["Student", v.student_name], ["Student ID", v.student_no], ["Batch & section", v.section], ["Exam", v.exam_title],
                  ["Semester", v.semester], ["Issued", shortDate(v.issued_at)], ["Serial", v.serial]].map(([k, val]) => (
                  <div key={k} className="contents">
                    <dt className="text-muted">{k}</dt>
                    <dd className={`font-semibold ${k === "Serial" || k === "Student ID" ? "font-mono" : ""}`}>{val}</dd>
                  </div>
                ))}
              </dl>
              <p className="text-xs text-muted">Compare the name and ID with the student's university ID card.</p>
            </>
          ) : (
            <div className="flex items-center gap-3 rounded-xl bg-danger/10 px-4 py-3">
              <ShieldAlert size={28} className="text-danger" />
              <div>
                <div className="font-display text-lg font-bold">No admit card with this serial</div>
                <div className="font-mono text-sm text-muted">{serial}</div>
              </div>
            </div>
          )}
          <Link to="/" className="self-start text-sm font-semibold text-brand-sky hover:underline">Go to the portal</Link>
        </div>
      </div>
    </main>
  );
}
