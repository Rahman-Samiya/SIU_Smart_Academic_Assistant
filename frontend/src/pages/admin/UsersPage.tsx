import { GraduationCap, KeyRound, Power, UserRound } from "lucide-react";
import { useState } from "react";
import { useAdminAction, useAdminSave, useLookup, type Batch, type Department, type Section, type Student, type Teacher } from "@/api/admin";
import { errorMessage } from "@/api/client";
import { CrudSection, type CrudConfig } from "@/components/admin/CrudSection";
import { Badge, PageHeader } from "@/components/ui";
import { Select } from "@/components/ui/form";
import { ConfirmDialog, toast } from "@/components/ui/overlay";
import { Tabs } from "@/components/ui/table";

const DESIGNATIONS = ["Professor", "Associate Professor", "Assistant Professor", "Senior Lecturer", "Lecturer"]
  .map((d) => ({ value: d, label: d }));

export default function UsersPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Academic data"
        title="Teachers & students"
        description="Accounts are deactivated rather than deleted, so attendance, duties and results stay on record."
      />
      <Tabs tabs={[{ key: "teachers", label: "Teachers" }, { key: "students", label: "Students" }]}>
        {(tab) => (tab === "teachers" ? <TeachersTab /> : <StudentsTab />)}
      </Tabs>
    </div>
  );
}

/** Shared row actions: activate/deactivate and reset password. */
function AccountActions({ user, resource }: { user: { id: number; full_name: string; is_active: boolean }; resource: "teachers" | "students" }) {
  const [confirm, setConfirm] = useState<"toggle" | "reset" | null>(null);
  const save = useAdminSave(resource);
  const reset = useAdminAction<{ id: number }, { message: string }>((b) => `/admin/users/${b.id}/reset-password`);
  const busy = save.isPending || reset.isPending;
  return (
    <>
      <button className="rounded-lg p-1.5 text-muted hover:bg-sunken hover:text-ink" title="Reset password"
              aria-label={`Reset password for ${user.full_name}`} onClick={() => setConfirm("reset")}>
        <KeyRound size={16} />
      </button>
      <button className={`rounded-lg p-1.5 hover:bg-sunken ${user.is_active ? "text-muted hover:text-danger" : "text-brand-green"}`}
              title={user.is_active ? "Deactivate" : "Activate"} aria-label={`${user.is_active ? "Deactivate" : "Activate"} ${user.full_name}`}
              onClick={() => setConfirm("toggle")}>
        <Power size={16} />
      </button>
      <ConfirmDialog
        open={confirm !== null}
        busy={busy}
        title={confirm === "reset" ? `Reset ${user.full_name}'s password?` : `${user.is_active ? "Deactivate" : "Activate"} ${user.full_name}?`}
        message={confirm === "reset"
          ? `The password goes back to their ${resource === "students" ? "student ID" : "employee code"}, and they are signed out on every device.`
          : user.is_active
            ? "They won't be able to sign in, and they are signed out now. Their records stay. You can activate the account again later."
            : "They will be able to sign in again."}
        confirmLabel={confirm === "reset" ? "Reset password" : user.is_active ? "Deactivate" : "Activate"}
        tone={confirm === "toggle" && user.is_active ? "danger" : "primary"}
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          try {
            if (confirm === "reset") {
              const r = await reset.mutateAsync({ id: user.id });
              toast.success(r.message);
            } else {
              await save.mutateAsync({ id: user.id, body: { is_active: !user.is_active } });
              toast.success(`${user.full_name} ${user.is_active ? "deactivated" : "activated"}.`);
            }
          } catch (err) {
            toast.error(errorMessage(err));
          }
          setConfirm(null);
        }}
      />
    </>
  );
}

function Status({ active }: { active: boolean }) {
  return active ? <Badge tone="green">Active</Badge> : <Badge tone="danger">Inactive</Badge>;
}

/* --------------------------------------------------------------- Teachers --- */

function TeachersTab() {
  const [dept, setDept] = useState("");
  const { rows: depts } = useLookup<Department>("departments");
  const deptOptions = depts.map((d) => ({ value: d.id, label: `${d.code} · ${d.name}` }));
  const config: CrudConfig<Teacher> = {
    resource: "teachers", noun: "teacher", label: (t) => t.full_name, importKind: "teachers", canDelete: false,
    searchPlaceholder: "Search name, email or code",
    formDescription: "New teachers sign in with their email. The first password is the employee code unless you set one.",
    columns: [
      {
        key: "name", header: "Teacher", render: (t) => (
          <>
            <div className="font-semibold">{t.full_name}</div>
            <div className="text-muted">{t.designation} · {t.department_code}</div>
            {t.aliases.length > 0 && <div className="text-xs text-muted">Also called: {t.aliases.join(", ")}</div>}
          </>
        ),
      },
      { key: "code", header: "Employee code", render: (t) => <><div className="font-mono">{t.employee_code}</div><div className="text-xs text-muted">{t.email}</div></> },
      {
        key: "load", header: "Load (slots/week)", render: (t) => {
          const pct = Math.min(100, (t.weekly_slots / t.max_weekly_slots) * 100);
          const over = t.weekly_slots > t.max_weekly_slots;
          return (
            <div className="flex w-44 flex-col gap-1">
              <span className="whitespace-nowrap font-mono text-xs">{t.weekly_slots} / {t.max_weekly_slots} · {t.sections} sections</span>
              <span className="h-1.5 overflow-hidden rounded-full bg-sunken">
                <span className={`block h-full rounded-full ${over ? "bg-danger" : "bg-brand-sky"}`} style={{ width: `${pct}%` }} />
              </span>
            </div>
          );
        },
      },
      { key: "status", header: "Status", render: (t) => <Status active={t.is_active} /> },
    ],
    fields: [
      { name: "full_name", label: "Full name", required: true, placeholder: "Karim Uddin" },
      { name: "full_name_bn", label: "Name in Bangla", placeholder: "করিম উদ্দিন" },
      { name: "email", label: "Email", type: "email", required: true, placeholder: "karim@siu.edu.bd" },
      { name: "employee_code", label: "Employee code", required: true, placeholder: "SIU-T-201" },
      { name: "department_id", label: "Department", type: "select", required: true, options: deptOptions },
      { name: "designation", label: "Designation", type: "select", required: true, options: DESIGNATIONS },
      { name: "max_weekly_slots", label: "Max class slots per week", type: "number", min: 1, max: 40,
        hint: "The routine generator won't go above this." },
      { name: "phone", label: "Phone", placeholder: "01XXXXXXXXX" },
      { name: "aliases", label: "Names students use", type: "list", wide: true, placeholder: "Karim sir; করিম স্যার",
        hint: "Helps the chatbot answer questions like “Karim sir ke kokhon pabo?”. Separate with ';'." },
      { name: "password", label: "First password", createOnly: true, wide: true,
        hint: "Optional. Leave blank to use the employee code. At least 8 characters." },
    ],
    defaults: { full_name: "", full_name_bn: "", email: "", employee_code: "", department_id: "", designation: "Lecturer",
                max_weekly_slots: 18, phone: "", aliases: "", password: "" },
    toForm: (t) => ({ ...t, full_name_bn: t.full_name_bn ?? "", phone: t.phone ?? "", aliases: t.aliases.join("; ") }),
    rowActions: (t) => <AccountActions user={t} resource="teachers" />,
  };
  return (
    <CrudSection config={config} params={{ department_id: dept }} emptyIcon={<UserRound size={28} />}
                 filters={<Select id="t-dept" aria-label="Department" value={dept} onChange={setDept} className="sm:w-44"
                                  placeholder="All departments" options={depts.map((d) => ({ value: d.id, label: d.code }))} />} />
  );
}

/* --------------------------------------------------------------- Students --- */

function StudentsTab() {
  const [batch, setBatch] = useState("");
  const [section, setSection] = useState("");
  const [status, setStatus] = useState("");
  const { rows: batches } = useLookup<Batch>("batches");
  const { rows: sections } = useLookup<Section>("sections");
  const sectionOptions = sections.map((x) => ({ value: x.id, label: x.label }));
  const config: CrudConfig<Student> = {
    resource: "students", noun: "student", label: (s) => s.student_no, importKind: "students", canDelete: false,
    searchPlaceholder: "Search ID, name or email",
    formDescription: "The student is enrolled in their section's courses for the current semester.",
    columns: [
      { key: "id", header: "Student ID", render: (s) => <><div className="font-mono font-semibold">{s.student_no}</div><div className="text-xs text-muted">Roll {s.roll_no}</div></> },
      {
        key: "name", header: "Name", render: (s) => (
          <>
            <div className="font-semibold">{s.full_name}</div>
            {s.full_name_bn && <div className="text-muted">{s.full_name_bn}</div>}
            <div className="text-xs text-muted">{s.email}</div>
          </>
        ),
      },
      { key: "section", header: "Section", render: (s) => <span className="font-mono">{s.section_label}</span> },
      { key: "courses", header: "Courses", className: "font-mono tabular-nums", render: (s) => s.courses },
      {
        key: "status", header: "Status", render: (s) => (
          <div className="flex flex-wrap gap-1.5"><Status active={s.is_active} />{s.is_irregular && <Badge tone="sun">Irregular</Badge>}</div>
        ),
      },
    ],
    fields: [
      { name: "full_name", label: "Full name", required: true, placeholder: "Sadia Islam" },
      { name: "full_name_bn", label: "Name in Bangla", placeholder: "সাদিয়া ইসলাম" },
      { name: "student_no", label: "Student ID", required: true, placeholder: "CSE52081" },
      { name: "section_id", label: "Section", type: "select", required: true, options: sectionOptions,
        hint: "Changing the section moves their regular course enrollments. Retakes are kept." },
      { name: "roll_no", label: "Roll", type: "number", required: true, min: 1 },
      { name: "email", label: "Email", type: "email", placeholder: "Leave blank for <id>@student.siu.edu.bd" },
      { name: "phone", label: "Phone", placeholder: "01XXXXXXXXX" },
      { name: "password", label: "First password", createOnly: true, hint: "Optional. Leave blank to use the student ID." },
      { name: "enroll", label: "Enroll in the section's courses now", type: "checkbox", createOnly: true, wide: true },
    ],
    defaults: { full_name: "", full_name_bn: "", student_no: "", section_id: section, roll_no: "", email: "", phone: "", password: "", enroll: true },
    toForm: (s) => ({ ...s, full_name_bn: s.full_name_bn ?? "", phone: s.phone ?? "" }),
    rowActions: (s) => <AccountActions user={s} resource="students" />,
  };
  return (
    <CrudSection
      config={config}
      params={{ batch_id: batch, section_id: section, is_active: status === "" ? undefined : status === "active" }}
      emptyIcon={<GraduationCap size={28} />}
      filters={
        <>
          <Select id="s-batch" aria-label="Batch" value={batch} onChange={(v) => { setBatch(v); setSection(""); }} className="sm:w-36"
                  placeholder="All batches" options={batches.map((b) => ({ value: b.id, label: b.code }))} />
          <Select id="s-section" aria-label="Section" value={section} onChange={setSection} className="sm:w-36" placeholder="All sections"
                  options={sections.filter((x) => !batch || String(x.batch_id) === batch).map((x) => ({ value: x.id, label: x.label }))} />
          <Select id="s-status" aria-label="Status" value={status} onChange={setStatus} className="sm:w-32" placeholder="Any status"
                  options={[{ value: "active", label: "Active" }, { value: "inactive", label: "Inactive" }]} />
        </>
      }
    />
  );
}
