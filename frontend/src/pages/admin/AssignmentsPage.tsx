import { ListPlus, Trash2, UserPlus, Users } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import {
  useAdminAction, useEnrollments, useLookup, useOfferings, useTeacherLoad,
  type Batch, type Course, type Department, type EnrollType, type Offering, type Semester, type TeacherLoad,
} from "@/api/admin";
import { errorMessage } from "@/api/client";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Skeleton } from "@/components/ui";
import { Field, inputClass, Select } from "@/components/ui/form";
import { Button, ConfirmDialog, Modal, toast } from "@/components/ui/overlay";

export default function AssignmentsPage() {
  const { rows: semesters } = useLookup<Semester>("semesters");
  const { rows: departments } = useLookup<Department>("departments");
  const { rows: batches } = useLookup<Batch>("batches");
  const current = semesters.find((s) => s.is_current);

  const [semesterId, setSemesterId] = useState("");
  const [dept, setDept] = useState("");
  const [batch, setBatch] = useState("");
  const [onlyUnassigned, setOnlyUnassigned] = useState(false);
  const [roster, setRoster] = useState<Offering | null>(null);
  const [removing, setRemoving] = useState<Offering | null>(null);
  const [generating, setGenerating] = useState(false);

  const sem = semesterId || (current ? String(current.id) : "");
  const params = { semester_id: sem, department_id: dept, batch_id: batch, unassigned: onlyUnassigned || undefined };
  const offerings = useOfferings(params, sem !== "");
  const load = useTeacherLoad({ semester_id: sem, department_id: dept }, sem !== "");
  const assign = useAdminAction<{ id: number; teacher_id: number | null }, Offering>((b) => `/admin/offerings/${b.id}`, "patch");
  const remove = useAdminAction<{ id: number }>((b) => `/admin/offerings/${b.id}`, "delete");

  const groups = useMemo(() => {
    const map = new Map<string, Offering[]>();
    for (const o of offerings.data ?? []) map.set(o.section_label, [...(map.get(o.section_label) ?? []), o]);
    return [...map.entries()];
  }, [offerings.data]);

  const all = offerings.data ?? [];
  const assigned = all.filter((o) => o.teacher).length;
  const loadById = new Map((load.data ?? []).map((t) => [t.teacher_id, t]));

  async function onAssign(o: Offering, value: string) {
    const teacherId = value ? Number(value) : null;
    try {
      const saved = await assign.mutateAsync({ id: o.id, teacher_id: teacherId });
      const t = teacherId ? loadById.get(teacherId) : undefined;
      const over = t && t.weekly_slots + o.weekly_slots > t.max_weekly_slots;
      toast.success(saved.teacher
        ? `${o.course.code} · ${o.section_label} → ${saved.teacher.full_name}${over ? " (now above their weekly limit)" : ""}.`
        : `${o.course.code} · ${o.section_label} has no teacher now.`);
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Academic data"
        title="Course assignment"
        description="Choose who teaches each course section this semester, and manage retake students."
        actions={<Button onClick={() => setGenerating(true)} disabled={!sem}><ListPlus size={17} /> Offer courses to a batch</Button>}
      />

      <div className="flex flex-wrap items-center gap-3">
        <Select id="a-sem" aria-label="Semester" value={sem} onChange={setSemesterId} className="sm:w-56"
                options={semesters.map((s) => ({ value: s.id, label: `${s.name}${s.is_current ? " (current)" : ""}` }))} />
        <Select id="a-dept" aria-label="Department" value={dept} onChange={(v) => { setDept(v); setBatch(""); }} className="sm:w-40"
                placeholder="All departments" options={departments.map((d) => ({ value: d.id, label: d.code }))} />
        <Select id="a-batch" aria-label="Batch" value={batch} onChange={setBatch} className="sm:w-36" placeholder="All batches"
                options={batches.filter((b) => !dept || String(b.department_id) === dept).map((b) => ({ value: b.id, label: b.code }))} />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={onlyUnassigned} onChange={(e) => setOnlyUnassigned(e.target.checked)}
                 className="h-4 w-4 accent-[rgb(var(--green))]" />
          Only sections without a teacher
        </label>
      </div>

      {!onlyUnassigned && all.length > 0 && (
        <div className="card flex flex-col gap-2 px-5 py-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <span><strong className="font-display text-xl tabular-nums">{assigned}</strong> <span className="text-muted">of {all.length} course sections have a teacher</span></span>
            {assigned < all.length && <Badge tone="sun">{all.length - assigned} to assign</Badge>}
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-sunken">
            <div className="h-full rounded-full bg-brand-green" style={{ width: `${(assigned / all.length) * 100}%` }} />
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[1fr_300px]">
        <div className="flex min-w-0 flex-col gap-5">
          {offerings.error && <ErrorState error={offerings.error} onRetry={() => offerings.refetch()} />}
          {offerings.isLoading && <Skeleton className="h-72" />}
          {offerings.data && groups.length === 0 && (
            <div className="card p-5">
              <EmptyState icon={<Users size={28} />} title={onlyUnassigned ? "Every course section has a teacher" : "No course sections yet"}>
                {onlyUnassigned ? "Nothing left to assign for these filters." : "Use “Offer courses to a batch” to add this semester's courses."}
              </EmptyState>
            </div>
          )}
          {groups.map(([label, rows]) => (
            <SectionCard key={label} label={label} rows={rows} load={load.data ?? []} busyId={assign.isPending ? assign.variables?.id : undefined}
                         onAssign={onAssign} onRoster={setRoster} onRemove={setRemoving} />
          ))}
        </div>

        <aside className="xl:sticky xl:top-24">
          <Panel title="Teacher load" meta="slots / week">
            {load.isLoading && <Skeleton className="h-48" />}
            <ul className="flex flex-col gap-3">
              {[...(load.data ?? [])].sort((a, b) => b.weekly_slots - a.weekly_slots).map((t) => {
                const over = t.weekly_slots > t.max_weekly_slots;
                return (
                  <li key={t.teacher_id} className="flex flex-col gap-1">
                    <div className="flex justify-between gap-2 text-sm">
                      <span className="truncate">{t.full_name}</span>
                      <span className={`font-mono text-xs ${over ? "text-danger" : "text-muted"}`}>{t.weekly_slots}/{t.max_weekly_slots}</span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-sunken">
                      <div className={`h-full rounded-full ${over ? "bg-danger" : "bg-brand-sky"}`}
                           style={{ width: `${Math.min(100, (t.weekly_slots / t.max_weekly_slots) * 100)}%` }} />
                    </div>
                  </li>
                );
              })}
            </ul>
          </Panel>
        </aside>
      </div>

      <RosterDialog offering={roster} onClose={() => setRoster(null)} />
      <GenerateDialog open={generating} onClose={() => setGenerating(false)} semesterId={sem} />
      <ConfirmDialog
        open={removing !== null}
        title={`Remove ${removing?.course.code} from ${removing?.section_label}?`}
        message="The course section and its enrollments are removed. This is blocked once it's in a class routine or has attendance."
        confirmLabel="Remove" tone="danger" busy={remove.isPending}
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          try {
            await remove.mutateAsync({ id: removing.id });
            toast.success(`${removing.course.code} removed from ${removing.section_label}.`);
          } catch (err) {
            toast.error(errorMessage(err));
          }
          setRemoving(null);
        }}
      />
    </div>
  );
}

function SectionCard(props: {
  label: string; rows: Offering[]; load: TeacherLoad[]; busyId?: number;
  onAssign: (o: Offering, teacherId: string) => void; onRoster: (o: Offering) => void; onRemove: (o: Offering) => void;
}) {
  const students = Math.max(...props.rows.map((r) => r.enrolled - r.retakes));
  return (
    <Panel title={<span className="font-mono">{props.label}</span>} meta={`${props.rows.length} courses · ${students} students`}>
      <div className="-mx-5 overflow-x-auto">
        <table className="w-full min-w-[640px] text-sm">
          <thead>
            <tr className="border-b border-line text-left">
              {["Course", "Slots", "Students", "Teacher", ""].map((h, i) => (
                <th key={i} className="eyebrow px-5 pb-2 font-semibold">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {props.rows.map((o) => (
              <tr key={o.id} className={o.teacher ? "" : "bg-soft-sun/40"}>
                <td className="px-5 py-3">
                  <div className="flex items-center gap-2">
                    <span className="whitespace-nowrap font-mono font-semibold">{o.course.code}</span>
                    {o.course.course_type === "lab" && <Badge tone="green">Lab</Badge>}
                  </div>
                  <div className="text-muted">{o.course.title}</div>
                </td>
                <td className="px-5 py-3 font-mono tabular-nums">{o.weekly_slots}</td>
                <td className="px-5 py-3">
                  <span className="font-mono tabular-nums">{o.enrolled}</span>
                  {o.retakes > 0 && <span className="ml-2"><Badge tone="sun">{o.retakes} retake</Badge></span>}
                </td>
                <td className="px-5 py-3">
                  <Select
                    id={`t-${o.id}`} aria-label={`Teacher for ${o.course.code} ${o.section_label}`}
                    value={o.teacher?.id ?? ""} disabled={props.busyId === o.id}
                    onChange={(v) => props.onAssign(o, v)}
                    placeholder="Not assigned" className="min-w-[220px]"
                    options={props.load.map((t) => ({ value: t.teacher_id, label: `${t.full_name} · ${t.weekly_slots}/${t.max_weekly_slots}` }))}
                  />
                </td>
                <td className="whitespace-nowrap px-5 py-3 text-right">
                  <button className="rounded-lg p-1.5 text-muted hover:bg-sunken hover:text-ink" title="Enrolled students"
                          aria-label={`Enrolled students in ${o.course.code} ${o.section_label}`} onClick={() => props.onRoster(o)}>
                    <Users size={16} />
                  </button>
                  <button className="rounded-lg p-1.5 text-muted hover:bg-danger/10 hover:text-danger" title="Remove"
                          aria-label={`Remove ${o.course.code} from ${o.section_label}`} onClick={() => props.onRemove(o)}>
                    <Trash2 size={16} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

const ENROLL_TYPES: { value: EnrollType; label: string }[] = [
  { value: "retake", label: "Retake" }, { value: "improvement", label: "Improvement" }, { value: "regular", label: "Regular" },
];

function RosterDialog({ offering, onClose }: { offering: Offering | null; onClose: () => void }) {
  const rows = useEnrollments(offering?.id ?? null);
  const [studentNo, setStudentNo] = useState("");
  const [type, setType] = useState<EnrollType>("retake");
  const add = useAdminAction<{ student_no: string; enroll_type: EnrollType }>(`/admin/offerings/${offering?.id}/enrollments`);
  const drop = useAdminAction<{ id: number }>((b) => `/admin/enrollments/${b.id}`, "delete");

  async function onAdd(e: FormEvent) {
    e.preventDefault();
    try {
      await add.mutateAsync({ student_no: studentNo, enroll_type: type });
      toast.success(`${studentNo.toUpperCase()} enrolled in ${offering?.course.code}.`);
      setStudentNo("");
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  const list = rows.data ?? [];
  const extra = list.filter((r) => r.enroll_type !== "regular");
  return (
    <Modal open={offering !== null} onClose={onClose} size="lg"
           title={offering ? `${offering.course.code} · ${offering.section_label}` : ""}
           description={offering ? `${offering.course.title} · ${list.length} students, ${extra.length} retake or improvement` : undefined}>
      <div className="flex flex-col gap-5">
        <form onSubmit={onAdd} className="flex flex-col gap-3 rounded-xl bg-sunken p-4 sm:flex-row sm:items-end">
          <Field id="r-no" label="Add a student by ID" className="flex-1">
            <input id="r-no" className={inputClass} value={studentNo} onChange={(e) => setStudentNo(e.target.value)} placeholder="CSE52012" />
          </Field>
          <Field id="r-type" label="As" className="sm:w-40">
            <Select id="r-type" value={type} onChange={(v) => setType(v as EnrollType)} options={ENROLL_TYPES} />
          </Field>
          <Button type="submit" disabled={!studentNo.trim() || add.isPending}><UserPlus size={16} /> Enroll</Button>
        </form>

        {rows.isLoading ? <Skeleton className="h-40" /> : (
          <div className="max-h-[50vh] overflow-y-auto rounded-lg border border-line">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-surface">
                <tr className="border-b border-line text-left">
                  {["Student ID", "Name", "Home section", "Type", ""].map((h, i) => <th key={i} className="eyebrow px-3 py-2">{h}</th>)}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {list.map((r) => (
                  <tr key={r.id}>
                    <td className="px-3 py-2 font-mono">{r.student_no}</td>
                    <td className="px-3 py-2">{r.full_name}</td>
                    <td className="px-3 py-2 font-mono text-muted">{r.section_label}</td>
                    <td className="px-3 py-2">{r.enroll_type === "regular" ? <span className="text-muted">Regular</span> : <Badge tone="sun">{r.enroll_type}</Badge>}</td>
                    <td className="px-3 py-2 text-right">
                      <button className="rounded-lg p-1 text-muted hover:bg-danger/10 hover:text-danger" aria-label={`Remove ${r.student_no}`}
                              title="Remove from this course"
                              onClick={async () => {
                                try { await drop.mutateAsync({ id: r.id }); toast.success(`${r.student_no} removed from ${offering?.course.code}.`); }
                                catch (err) { toast.error(errorMessage(err)); }
                              }}>
                        <Trash2 size={15} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Modal>
  );
}

function GenerateDialog({ open, onClose, semesterId }: { open: boolean; onClose: () => void; semesterId: string }) {
  const { rows: batches } = useLookup<Batch>("batches");
  const [batchId, setBatchId] = useState("");
  const batch = batches.find((b) => String(b.id) === batchId);
  const { rows: courses } = useLookup<Course>("courses", { department_id: batch?.department_id });
  const existing = useOfferings({ semester_id: semesterId, batch_id: batchId }, open && batchId !== "");
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [enroll, setEnroll] = useState(true);
  const generate = useAdminAction<object, { created: number; skipped: number; enrolled: number }>("/admin/offerings/generate");
  const offered = new Set((existing.data ?? []).map((o) => o.course.id));

  const close = () => { setPicked(new Set()); setBatchId(""); onClose(); };
  const toggle = (id: number) => setPicked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  return (
    <Modal open={open} onClose={close} size="lg" title="Offer courses to a batch"
           description="Creates the course for every section of the batch. Assign teachers afterwards."
           footer={
             <>
               <Button variant="ghost" onClick={close}>Cancel</Button>
               <Button disabled={!batch || picked.size === 0 || generate.isPending} onClick={async () => {
                 try {
                   const r = await generate.mutateAsync({ semester_id: Number(semesterId), batch_id: Number(batchId), course_ids: [...picked], enroll_section: enroll });
                   toast.success(`${r.created} course sections created${r.enrolled ? `, ${r.enrolled} enrollments added` : ""}.`);
                   close();
                 } catch (err) { toast.error(errorMessage(err)); }
               }}>
                 {generate.isPending ? "Creating…" : `Offer ${picked.size || ""} course${picked.size === 1 ? "" : "s"}`}
               </Button>
             </>
           }>
      <div className="flex flex-col gap-4">
        <Field id="g-batch" label="Batch" required>
          <Select id="g-batch" value={batchId} onChange={(v) => { setBatchId(v); setPicked(new Set()); }} placeholder="Choose a batch"
                  options={batches.map((b) => ({ value: b.id, label: `${b.code} · sections ${b.sections.map((x) => x.name).join(", ") || "none"}` }))} />
        </Field>
        {batch && (
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-sm font-semibold">{batch.department_code} courses</legend>
            <div className="grid grid-cols-1 max-h-72 gap-1 overflow-y-auto rounded-lg border border-line p-2 sm:grid-cols-2">
              {courses.map((c) => {
                const already = offered.has(c.id);
                return (
                  <label key={c.id} className={`flex items-start gap-2 rounded-md px-2 py-1.5 text-sm ${already ? "opacity-50" : "hover:bg-sunken"}`}>
                    <input type="checkbox" disabled={already} checked={picked.has(c.id)} onChange={() => toggle(c.id)}
                           className="mt-1 h-4 w-4 accent-[rgb(var(--green))]" />
                    <span><span className="font-mono font-semibold">{c.code}</span> {c.title}{already && <span className="text-muted"> (already offered)</span>}</span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        )}
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={enroll} onChange={(e) => setEnroll(e.target.checked)} className="h-4 w-4 accent-[rgb(var(--green))]" />
          Enroll each section's students right away
        </label>
      </div>
    </Modal>
  );
}
