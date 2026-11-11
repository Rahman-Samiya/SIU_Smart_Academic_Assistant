import { BookOpen, Building2, CalendarRange, DoorOpen, Layers, Users2 } from "lucide-react";
import { useState } from "react";
import {
  useLookup, type Batch, type Course, type Department, type Room, type Section, type Semester,
} from "@/api/admin";
import { CrudSection, type CrudConfig } from "@/components/admin/CrudSection";
import { Badge, PageHeader } from "@/components/ui";
import { Select } from "@/components/ui/form";
import { Tabs } from "@/components/ui/table";
import { shortDate } from "@/lib/format";

type TabKey = "departments" | "batches" | "sections" | "courses" | "rooms" | "semesters";
const TABS: { key: TabKey; label: string }[] = [
  { key: "departments", label: "Departments" },
  { key: "batches", label: "Batches" },
  { key: "sections", label: "Sections" },
  { key: "courses", label: "Courses" },
  { key: "rooms", label: "Rooms" },
  { key: "semesters", label: "Semesters" },
];

const Mono = ({ children }: { children: React.ReactNode }) => <span className="whitespace-nowrap font-mono font-semibold">{children}</span>;
const Sub = ({ children }: { children: React.ReactNode }) => <div className="text-muted">{children}</div>;

export default function AcademicPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Academic data"
        title="Departments & courses"
        description="The building blocks both routine makers use: who studies what, and where."
      />
      <Tabs tabs={TABS}>
        {(tab) => {
          switch (tab) {
            case "departments": return <DepartmentsTab />;
            case "batches": return <BatchesTab />;
            case "sections": return <SectionsTab />;
            case "courses": return <CoursesTab />;
            case "rooms": return <RoomsTab />;
            case "semesters": return <SemestersTab />;
          }
        }}
      </Tabs>
    </div>
  );
}

function useDeptOptions() {
  const { rows } = useLookup<Department>("departments");
  return rows.map((d) => ({ value: d.id, label: `${d.code} · ${d.name}` }));
}

function DeptFilter({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { rows } = useLookup<Department>("departments");
  return (
    <Select id="dept-filter" aria-label="Department" value={value} onChange={onChange} className="sm:w-44"
            placeholder="All departments" options={rows.map((d) => ({ value: d.id, label: d.code }))} />
  );
}

/* ------------------------------------------------------------ Departments --- */

function DepartmentsTab() {
  const config: CrudConfig<Department> = {
    resource: "departments", noun: "department", label: (d) => d.code,
    searchPlaceholder: "Search code or name",
    columns: [
      { key: "code", header: "Code", render: (d) => <Mono>{d.code}</Mono> },
      { key: "name", header: "Name", render: (d) => <><div>{d.name}</div>{d.name_bn && <Sub>{d.name_bn}</Sub>}</> },
      { key: "batches", header: "Batches", className: "font-mono tabular-nums", render: (d) => d.batches },
      { key: "courses", header: "Courses", className: "font-mono tabular-nums", render: (d) => d.courses },
      { key: "teachers", header: "Teachers", className: "font-mono tabular-nums", render: (d) => d.teachers },
    ],
    fields: [
      { name: "code", label: "Code", required: true, placeholder: "CSE", hint: "2–10 capital letters." },
      { name: "name", label: "Name", required: true, placeholder: "Computer Science and Engineering" },
      { name: "name_bn", label: "Name in Bangla", wide: true, placeholder: "কম্পিউটার সায়েন্স অ্যান্ড ইঞ্জিনিয়ারিং" },
    ],
    defaults: { code: "", name: "", name_bn: "" },
    toForm: (d) => ({ code: d.code, name: d.name, name_bn: d.name_bn ?? "" }),
  };
  return <CrudSection config={config} emptyIcon={<Building2 size={28} />} />;
}

/* ---------------------------------------------------------------- Batches --- */

function BatchesTab() {
  const [dept, setDept] = useState("");
  const deptOptions = useDeptOptions();
  const config: CrudConfig<Batch> = {
    resource: "batches", noun: "batch", label: (b) => b.code, searchPlaceholder: "Search batch code",
    columns: [
      { key: "code", header: "Batch", render: (b) => <><Mono>{b.code}</Mono><Sub>Intake {b.intake_year}</Sub></> },
      { key: "dept", header: "Department", render: (b) => b.department_code },
      {
        key: "sections", header: "Sections", render: (b) => (
          <div className="flex flex-wrap gap-1.5">
            {b.sections.length === 0 && <span className="text-muted">None yet</span>}
            {b.sections.map((x) => <Badge key={x.id} tone="sky">{x.name} · {x.students}</Badge>)}
          </div>
        ),
      },
      { key: "students", header: "Students", className: "font-mono tabular-nums", render: (b) => b.students },
    ],
    fields: [
      { name: "department_id", label: "Department", type: "select", required: true, options: deptOptions },
      { name: "code", label: "Batch code", required: true, placeholder: "CSE-56" },
      { name: "intake_year", label: "Intake year", type: "number", required: true, min: 1990, max: 2100 },
      { name: "sections", label: "Sections", type: "list", createOnly: true, placeholder: "A; B",
        hint: "Separate with ';'. You can add more later in the Sections tab." },
    ],
    defaults: { department_id: "", code: "", intake_year: new Date().getFullYear(), sections: "A; B" },
    toForm: (b) => ({ department_id: b.department_id, code: b.code, intake_year: b.intake_year }),
  };
  return (
    <CrudSection config={config} params={{ department_id: dept }} emptyIcon={<Layers size={28} />}
                 filters={<DeptFilter value={dept} onChange={setDept} />} />
  );
}

/* --------------------------------------------------------------- Sections --- */

function SectionsTab() {
  const [batch, setBatch] = useState("");
  const { rows: batches } = useLookup<Batch>("batches");
  const batchOptions = batches.map((b) => ({ value: b.id, label: b.code }));
  const config: CrudConfig<Section> = {
    resource: "sections", noun: "section", label: (x) => x.label, pageSize: 50,
    columns: [
      { key: "label", header: "Section", render: (x) => <Mono>{x.label}</Mono> },
      { key: "dept", header: "Department", render: (x) => x.department_code },
      { key: "students", header: "Students", className: "font-mono tabular-nums", render: (x) => x.students },
    ],
    fields: [
      { name: "batch_id", label: "Batch", type: "select", required: true, options: batchOptions, createOnly: true },
      { name: "name", label: "Section name", required: true, placeholder: "C" },
    ],
    defaults: { batch_id: batch, name: "" },
    toForm: (x) => ({ name: x.name }),
  };
  return (
    <CrudSection config={config} params={{ batch_id: batch }} emptyIcon={<Users2 size={28} />}
                 filters={<Select id="batch-filter" aria-label="Batch" value={batch} onChange={setBatch}
                                  className="sm:w-44" placeholder="All batches" options={batchOptions} />} />
  );
}

/* ---------------------------------------------------------------- Courses --- */

function CoursesTab() {
  const [dept, setDept] = useState("");
  const [type, setType] = useState("");
  const deptOptions = useDeptOptions();
  const config: CrudConfig<Course> = {
    resource: "courses", noun: "course", label: (c) => c.code, importKind: "courses",
    searchPlaceholder: "Search code or title",
    columns: [
      {
        key: "course", header: "Course", render: (c) => (
          <>
            <div className="flex items-center gap-2">
              <Mono>{c.code}</Mono>
              {c.course_type === "lab" && <Badge tone="green">Lab</Badge>}
              {c.is_core && <Badge tone="sun">Core</Badge>}
            </div>
            <Sub>{c.title}</Sub>
          </>
        ),
      },
      { key: "dept", header: "Dept", render: (c) => c.department_code },
      { key: "credit", header: "Credit", className: "font-mono tabular-nums", render: (c) => c.credit.toFixed(1) },
      {
        key: "week", header: "Per week", className: "font-mono whitespace-nowrap",
        render: (c) => (c.course_type === "lab" ? `${c.weekly_classes} × ${c.lab_slot_span} slots` : `${c.weekly_classes} classes`),
      },
      { key: "offerings", header: "Sections", className: "font-mono tabular-nums", render: (c) => c.offerings },
    ],
    fields: [
      { name: "code", label: "Course code", required: true, placeholder: "CSE-401" },
      { name: "department_id", label: "Department", type: "select", required: true, options: deptOptions },
      { name: "title", label: "Title", required: true, wide: true, placeholder: "Artificial Intelligence" },
      { name: "course_type", label: "Type", type: "select", required: true,
        options: [{ value: "theory", label: "Theory" }, { value: "lab", label: "Lab" }] },
      { name: "credit", label: "Credit", type: "number", required: true, step: 0.5, min: 0.5, max: 6 },
      { name: "weekly_classes", label: "Classes / sessions per week", type: "number", required: true, min: 1, max: 6 },
      { name: "lab_slot_span", label: "Continuous slots per lab", type: "select",
        options: [{ value: 2, label: "2 slots" }, { value: 3, label: "3 slots" }],
        showIf: (v) => v.course_type === "lab", hint: "A lab occupies this many back-to-back slots in a lab room." },
      { name: "is_core", label: "Core course", type: "checkbox", wide: true,
        hint: "Core courses get a longer preparation gap before them in the exam routine." },
    ],
    defaults: { code: "", department_id: "", title: "", course_type: "theory", credit: 3, weekly_classes: 3, lab_slot_span: 2, is_core: false },
    toForm: (c) => ({ ...c, lab_slot_span: c.course_type === "lab" ? c.lab_slot_span : 2 }),
  };
  return (
    <CrudSection
      config={config}
      params={{ department_id: dept, course_type: type }}
      emptyIcon={<BookOpen size={28} />}
      filters={
        <>
          <DeptFilter value={dept} onChange={setDept} />
          <Select id="type-filter" aria-label="Type" value={type} onChange={setType} className="sm:w-36" placeholder="All types"
                  options={[{ value: "theory", label: "Theory" }, { value: "lab", label: "Lab" }]} />
        </>
      }
    />
  );
}

/* ------------------------------------------------------------------ Rooms --- */

const ROOM_TYPES = [
  { value: "classroom", label: "Classroom" }, { value: "lab", label: "Lab" }, { value: "hall", label: "Exam hall" },
];

function RoomsTab() {
  const [type, setType] = useState("");
  const deptOptions = useDeptOptions();
  const config: CrudConfig<Room> = {
    resource: "rooms", noun: "room", label: (r) => r.code, importKind: "rooms",
    searchPlaceholder: "Search room or building",
    columns: [
      {
        key: "room", header: "Room", render: (r) => (
          <>
            <div className="flex items-center gap-2">
              <Mono>{r.code}</Mono>
              {!r.is_active && <Badge tone="danger">Inactive</Badge>}
            </div>
            <Sub>{r.building} · floor {r.floor}</Sub>
          </>
        ),
      },
      {
        key: "type", header: "Type", render: (r) => (
          <Badge tone={r.room_type === "lab" ? "green" : r.room_type === "hall" ? "sun" : "sky"}>
            {ROOM_TYPES.find((t) => t.value === r.room_type)?.label}
          </Badge>
        ),
      },
      { key: "cap", header: "Seats", className: "font-mono tabular-nums", render: (r) => r.capacity },
      { key: "exam", header: "Exam seats", className: "font-mono tabular-nums", render: (r) => r.exam_capacity || "—" },
      { key: "dept", header: "Belongs to", render: (r) => r.department_code ?? <span className="text-muted">Shared</span> },
    ],
    fields: [
      { name: "code", label: "Room code", required: true, placeholder: "503" },
      { name: "room_type", label: "Type", type: "select", required: true, options: ROOM_TYPES },
      { name: "building", label: "Building", required: true, placeholder: "Academic Building 1" },
      { name: "floor", label: "Floor", type: "number", min: 0, max: 50 },
      { name: "capacity", label: "Class seats", type: "number", required: true, min: 1 },
      { name: "exam_capacity", label: "Exam seats", type: "number", min: 0,
        hint: "Spaced seating for exams. Use 0 for labs." },
      { name: "department_id", label: "Department", type: "select", options: deptOptions, placeholder: "Shared by all",
        hint: "Set for labs that belong to one department." },
      { name: "is_active", label: "Available for scheduling", type: "checkbox" },
    ],
    defaults: { code: "", room_type: "classroom", building: "", floor: 0, capacity: 50, exam_capacity: 30, department_id: "", is_active: true },
    toForm: (r) => ({ ...r, department_id: r.department_id ?? "" }),
  };
  return (
    <CrudSection config={config} params={{ room_type: type }} emptyIcon={<DoorOpen size={28} />}
                 filters={<Select id="room-type" aria-label="Room type" value={type} onChange={setType} className="sm:w-40"
                                  placeholder="All types" options={ROOM_TYPES} />} />
  );
}

/* -------------------------------------------------------------- Semesters --- */

function SemestersTab() {
  const config: CrudConfig<Semester> = {
    resource: "semesters", noun: "semester", label: (x) => x.name, searchPlaceholder: "Search semesters",
    columns: [
      {
        key: "name", header: "Semester", render: (x) => (
          <div className="flex items-center gap-2"><span className="font-semibold">{x.name}</span>{x.is_current && <Badge tone="green">Current</Badge>}</div>
        ),
      },
      { key: "dates", header: "Dates", className: "font-mono whitespace-nowrap",
        render: (x) => `${shortDate(x.start_date)} – ${shortDate(x.end_date)}` },
      { key: "offerings", header: "Course sections", className: "font-mono tabular-nums", render: (x) => x.offerings },
    ],
    fields: [
      { name: "name", label: "Name", required: true, placeholder: "Spring 2027", wide: true },
      { name: "start_date", label: "Starts", type: "date", required: true },
      { name: "end_date", label: "Ends", type: "date", required: true },
      { name: "is_current", label: "Current semester", type: "checkbox", wide: true,
        hint: "Dashboards, enrollment and the routine makers use the current semester. Only one can be current." },
    ],
    defaults: { name: "", start_date: "", end_date: "", is_current: false },
    toForm: (x) => ({ ...x }),
  };
  return <CrudSection config={config} emptyIcon={<CalendarRange size={28} />} />;
}
