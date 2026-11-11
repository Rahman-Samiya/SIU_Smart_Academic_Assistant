# ER Diagram — SIU Smart Academic Assistant

MySQL 8 · InnoDB · utf8mb4 / utf8mb4_unicode_ci · 51 tables in six domains.
Diagrams show key columns; the SQLAlchemy models in `backend/app/models/` are the source of truth.
Day-of-week everywhere uses Python `weekday()`: 0 = Monday … 4 = Friday … 6 = Sunday.

## Palette</h3>
      <div class="swatches">
        <div class="sw"><i style="background:var(--ink)"></i><b>Crest navy</b><span>Text, sidebar, headers</span></div>
        <div class="sw"><i style="background:var(--green)"></i><b>Campus green</b><span>Present, approved, published</span></div>
        <div class="sw"><i style="background:var(--sky)"></i><b>Sky</b><span>Classes, links, info</span></div>
        <div class="sw"><i style="background:var(--sun)"></i><b>Sunflower</b><span>“Now”, unread, focus</span></div>
      </div>
      <p class="lead" style="font-size:.9rem">Red appears only for real problems: routine clashes and attendance below 75%. Dark mode uses the same roles on a deep navy background.</p>
    </div>
    <div class="panel spec">
      <h3>Type</h3>
      <div><small>Display · Bricolage Grotesque</small><div class="d">Exam Routine, Final 2026</div></div>
      <div><small>Body · Hind Siliguri (Latin + বাংলা)</small><div class="b">Your next exam is CSE 301 on Sunday.</div><div class="bn">আমার আজকের ক্লাস কয়টা?</div></div>
      <div><small>Data · JetBrains Mono</small><div class="m">CSE-301 · Room 402 · Seat B-17 · 10:00–12:00</div></div>
    </div>
  </div>

  <div class="app" aria-label="Preview of the student dashboard">
    <aside class="side">
      <div class="brand"><img src="__LOGO__" alt=""><div><b>SIU Smart<br>Assistant</b><span>Student</span></div></div>
      <nav class="nav">
        <a class="on" href="#a">Dashboard</a>
        <a href="#a">Class routine</a>
        <a href="#a">Exam routine <em>new</em></a>
        <a href="#a">Question bank</a>
        <a href="#a">Practice quiz</a>
        <a href="#a">Study planner</a>
        <div class="grp">Campus</div>
        <a href="#a">Attendance</a>
        <a href="#a">Notices <em>3</em></a>
        <a href="#a">Ask SIU Assistant</a>
      </nav>
    </aside>
    <div class="main">
      <div class="topbar">
        <div><h3>Good morning, Nusrat</h3><p>CSE · Batch 52 · Section A · Fall 2026</p></div>
        <span class="pill">Sunday, 8 Nov · Week 11</span>
      </div>
      <div class="grid2">
        <div class="card">
          <h4>Today's classes <span>4 classes · 1 lab</span></h4>
          <div class="strip">
            <div class="slot c"><span class="t">09:00</span><b>CSE 301</b>Operating Systems<span class="r">Room 402</span></div>
            <div class="slot c now"><span class="t">10:00 · now</span><b>CSE 303</b>Database Systems<span class="r">Room 405</span></div>
            <div class="slot"><span class="t">11:00</span>Free</div>
            <div class="slot c lab"><span class="t">12:00–13:50</span><b>CSE 304</b>Database Lab<span class="r">Lab 2 · 2 slots</span></div>
            <div class="slot c"><span class="t">14:30</span><b>MAT 301</b>Numerical Methods<span class="r">Room 310</span></div>
          </div>
        </div>
        <div class="card">
          <h4>Next exam <span>Mid-term</span></h4>
          <div class="exam">
            <div class="date"><div>NOV</div><div>15</div></div>
            <p><b>CSE 301</b> Operating Systems<br>Sunday · 10:00–12:00</p>
          </div>
          <div class="seat"><div>Room<b>402</b></div><div>Seat<b>B-17</b></div></div>
        </div>
      </div>
      <div class="grid2">
        <div class="card">
          <h4>Ask SIU Assistant <span>Bangla · English · Banglish</span></h4>
          <div class="chat">
            <div class="msg u">Aj amar kon class ache?</div>
            <div class="msg a">Aj tomar 4 ta class ache. Ekhon CSE 303 cholche Room 405 e. Er por 12:00 te CSE 304 lab, Lab 2 te.<div class="src">Source: routine_entries · Fall 2026 v3</div></div>
          </div>
          <div class="chips"><span>Today's routine</span><span>Next exam</span><span>Notices</span><span>Question bank</span></div>
        </div>
        <div class="card">
          <h4>Attendance <span>75% required</span></h4>
          <div class="meter">CSE 301 · 88%<div class="bar"><i style="width:88%"></i></div></div>
          <div class="meter">CSE 303 · 81%<div class="bar"><i style="width:81%"></i></div></div>
          <div class="meter">MAT 301 · 69%, below limit<div class="bar low"><i style="width:69%"></i></div></div>
        </div>
      </div>
    </div>
  </div>
  <p class="lead" style="font-size:.88rem">Example data for the preview. The teacher and admin panels use the same frame with their own menus. Admin screens add the routine editor and charts.</p>
</section>

<!-- B. Folder structure -->
<section>
  <div class="sec-head">
    <div class="eyebrow">B · Folder structure</div>
    <h2>Project layout</h2>
    <p class="lead">Follows section 10 of the spec. HTTP routes call services, and services call the solvers and AI modules, so the routine makers can be tested without starting the API.</p>
  </div>
  <div class="tree-wrap"><pre class="tree"><span class="d">siu-smart-academic-assistant/</span>
├── <span class="d">backend/</span>
│   ├── <span class="d">app/</span>
│   │   ├── main.py                    <span class="c"># FastAPI app, CORS, router registration</span>
│   │   ├── <span class="d">core/</span>                      <span class="c"># config (pydantic-settings, .env), JWT + password hashing, rate limiter</span>
│   │   ├── <span class="d">db/</span>                        <span class="c"># engine/session, declarative Base, utf8mb4 + naming conventions</span>
│   │   ├── <span class="d">models/</span>                    <span class="c"># SQLAlchemy 2.0 models, one file per domain</span>
│   │   │   └── user.py  academic.py  routine.py  exam.py  question.py  engagement.py  system.py
│   │   ├── <span class="d">schemas/</span>                   <span class="c"># Pydantic v2 request/response models</span>
│   │   ├── <span class="d">api/</span>
│   │   │   ├── deps.py                <span class="c"># get_db, get_current_user, require_roles(...)</span>
│   │   │   └── <span class="d">v1/</span>                    <span class="c"># auth, admin/*, teacher/*, student/*, routines, exams, questions, chat</span>
│   │   ├── <span class="d">services/</span>                  <span class="c"># business logic: csv_import, notifications, audit, reports</span>
│   │   ├── <span class="d">solver/</span>
│   │   │   ├── <span class="d">class_routine/</span>         <span class="c"># data_loader, model (CP-SAT vars), constraints, objectives, solve, validator</span>
│   │   │   └── <span class="d">exam_routine/</span>          <span class="c"># clash_matrix, scheduler, room_allocator, seat_plan, invigilation, validator</span>
│   │   ├── <span class="d">ai/</span>
│   │   │   ├── claude_client.py       <span class="c"># Anthropic SDK wrapper (model + key from .env)</span>
│   │   │   ├── vector_store.py        <span class="c"># ChromaDB collection, multilingual embeddings</span>
│   │   │   ├── question_gen.py        <span class="c"># generation, auto-tagging, solutions, duplicate check</span>
│   │   │   └── <span class="d">chatbot/</span>               <span class="c"># language detect, intent classifier, retrievers, prompts (few-shot Banglish)</span>
│   │   ├── <span class="d">pdf/</span>                       <span class="c"># HTML templates + Bangla fonts → routine, seat plan, duty chart, admit card</span>
│   │   └── <span class="d">utils/</span>                     <span class="c"># ical export, dates, pagination</span>
│   ├── <span class="d">alembic/</span>                       <span class="c"># env.py + versions/ (migrations)</span>
│   ├── <span class="d">scripts/</span>seed.py                <span class="c"># demo admin/teacher/student, courses, rooms, enrollments</span>
│   ├── <span class="d">tests/</span>                         <span class="c"># class solver, clash matrix, seat plan, intent classifier</span>
│   ├── alembic.ini  requirements.txt  Dockerfile
├── <span class="d">frontend/</span>
│   ├── <span class="d">public/</span>                        <span class="c"># siu-logo.png, PWA manifest + icons</span>
│   ├── <span class="d">src/</span>
│   │   ├── <span class="d">api/</span>                       <span class="c"># axios client with refresh-token interceptor, one module per resource</span>
│   │   ├── <span class="d">components/</span>
│   │   │   ├── <span class="d">ui/</span>                    <span class="c"># Button, Card, DataTable, Modal, Badge, Toast</span>
│   │   │   ├── <span class="d">layout/</span>                <span class="c"># AppShell, Sidebar, Topbar, ThemeToggle</span>
│   │   │   ├── <span class="d">routine/</span>               <span class="c"># TimetableGrid, DragEditor, ConflictBadge</span>
│   │   │   └── <span class="d">charts/</span>  <span class="d">chat/</span>
│   │   ├── <span class="d">hooks/</span>                     <span class="c"># useAuth, useTheme, useRoutine, ...</span>
│   │   ├── <span class="d">pages/</span>
│   │   │   ├── <span class="d">auth/</span>                  <span class="c"># Login</span>
│   │   │   ├── <span class="d">admin/</span>                 <span class="c"># Dashboard, Academic CRUD, Users, ClassRoutine, ExamRoutine, Questions, Notices, Reports, AuditLog</span>
│   │   │   ├── <span class="d">teacher/</span>               <span class="c"># Dashboard, MyRoutine, Availability, ExamDuty, Questions, QuestionGenerator, PaperBuilder, Attendance</span>
│   │   │   └── <span class="d">student/</span>               <span class="c"># Dashboard, Routine, Exams, QuestionBank, Quiz, StudyPlanner, Attendance, Notices</span>
│   │   ├── <span class="d">routes/</span>                    <span class="c"># role-guarded route tree</span>
│   │   ├── <span class="d">store/</span>                     <span class="c"># auth + UI state (Zustand)</span>
│   │   ├── <span class="d">styles/</span>                    <span class="c"># tokens.css (light/dark), index.css</span>
│   │   └── main.tsx  App.tsx
│   ├── index.html  tailwind.config.ts  vite.config.ts  Dockerfile
├── <span class="d">docs/</span>                              <span class="c"># er-diagram.md (Mermaid), api.md, architecture.md</span>
├── docker-compose.yml                 <span class="c"># mysql:8, backend, frontend; Chroma data on a volume</span>
├── .env.example
└── README.md</pre></div>
</section>

<!-- C. ER diagram -->
<section>
  <div class="sec-head">
    <div class="eyebrow">C · ER diagram</div>
    <h2>Database schema in six domains</h2>
    <p class="lead">All tables use InnoDB with utf8mb4_unicode_ci and BIGINT keys. Lookup values are stored as MySQL ENUMs. Each diagram repeats the tables it links to from other domains so you can read it on its own.</p>
  </div>
  <div class="er-grid">

    <article class="er">
      <header><h3>1 · People & academic structure (12 tables)

A `course_offering` is one course taught to one section by one teacher in one semester. It is what the class routine schedules. Retake and irregular students enroll in another section's offering, which is how the exam clash matrix finds them.

```mermaid
erDiagram
  roles ||--o{ users : assigns
  users ||--o| teacher_profiles : "is teacher"
  users ||--o| student_profiles : "is student"
  departments ||--o{ teacher_profiles : employs
  departments ||--o{ batches : has
  departments ||--o{ courses : owns
  batches ||--o{ sections : "split into"
  sections ||--o{ student_profiles : "home section"
  semesters ||--o{ course_offerings : runs
  courses ||--o{ course_offerings : "offered as"
  sections ||--o{ course_offerings : attends
  teacher_profiles ||--o{ course_offerings : teaches
  course_offerings ||--o{ enrollments : contains
  student_profiles ||--o{ enrollments : takes
  users ||--o{ refresh_tokens : holds

  roles {
    tinyint id PK
    varchar name UK "admin teacher student"
  }
  users {
    bigint id PK
    tinyint role_id FK
    varchar email UK
    varchar password_hash
    varchar full_name
    varchar full_name_bn
    varchar phone
    bool is_active
    datetime last_login_at
  }
  teacher_profiles {
    bigint user_id PK,FK
    bigint department_id FK
    varchar employee_code UK
    varchar designation
    json aliases "e.g. Rahim sir"
    tinyint max_weekly_slots
  }
  student_profiles {
    bigint user_id PK,FK
    varchar student_no UK
    bigint section_id FK
    smallint roll_no
    bool is_irregular
  }
  departments {
    bigint id PK
    varchar code UK "CSE"
    varchar name
    varchar name_bn
  }
  batches {
    bigint id PK
    bigint department_id FK
    varchar code UK "CSE-52"
    smallint intake_year
  }
  sections {
    bigint id PK
    bigint batch_id FK
    varchar name "A, B"
    smallint student_count
  }
  courses {
    bigint id PK
    bigint department_id FK
    varchar code UK "CSE-301"
    varchar title
    decimal credit
    enum course_type "theory lab"
    tinyint weekly_classes
    tinyint lab_slot_span "2 or 3"
    bool is_core
  }
  semesters {
    bigint id PK
    varchar name UK "Fall 2026"
    date start_date
    date end_date
    bool is_current
  }
  course_offerings {
    bigint id PK
    bigint semester_id FK
    bigint course_id FK
    bigint section_id FK
    bigint teacher_id FK
    smallint expected_students
  }
  enrollments {
    bigint id PK
    bigint student_id FK
    bigint offering_id FK
    enum enroll_type "regular retake improvement"
  }
  refresh_tokens {
    bigint id PK
    bigint user_id FK
    varchar jti UK
    datetime expires_at
    datetime revoked_at
  }
```

## 2 · Class routine (8 tables)

Each solver run saves up to three `routines` (variants A, B, C) as drafts. A lab is one entry with a `slot_span` of 2 or 3. One-off cancellations and reschedules go in `routine_exceptions` so the published weekly routine stays unchanged.

```mermaid
erDiagram
  semesters ||--o{ routines : "generated for"
  routines ||--o{ routine_entries : contains
  course_offerings ||--o{ routine_entries : "scheduled as"
  rooms ||--o{ routine_entries : hosts
  time_slots ||--o{ routine_entries : "starts at"
  teacher_profiles ||--o{ teacher_availability : sets
  time_slots ||--o{ teacher_availability : covers
  routine_entries ||--o{ routine_exceptions : "cancel or move"
  routine_entries ||--o{ routine_change_requests : "asked to change"
  teacher_profiles ||--o{ routine_change_requests : sends
  semesters ||--o{ calendar_days_off : has
  departments ||--o{ rooms : "owns lab"

  rooms {
    bigint id PK
    varchar code UK "402, Lab-2"
    varchar building
    tinyint floor
    smallint capacity
    smallint exam_capacity
    enum room_type "classroom lab hall"
    bigint department_id FK "labs only"
    bool is_active
  }
  time_slots {
    bigint id PK
    varchar label
    time start_time
    time end_time
    tinyint sort_order UK
  }
  teacher_availability {
    bigint id PK
    bigint teacher_id FK
    bigint semester_id FK
    tinyint day_of_week
    bigint time_slot_id FK
    enum status "preferred available unavailable"
  }
  routines {
    bigint id PK
    bigint semester_id FK
    char variant "A B C"
    enum status "draft approved published archived"
    int score
    json solver_stats
    bigint generated_by FK
    datetime published_at
  }
  routine_entries {
    bigint id PK
    bigint routine_id FK
    bigint offering_id FK
    bigint room_id FK
    tinyint day_of_week
    bigint start_slot_id FK
    tinyint slot_span
    bool is_locked "pinned by manual edit"
  }
  routine_exceptions {
    bigint id PK
    bigint routine_entry_id FK
    date class_date
    enum kind "cancel reschedule"
    date new_date
    bigint new_slot_id FK
    bigint new_room_id FK
  }
  routine_change_requests {
    bigint id PK
    bigint teacher_id FK
    bigint routine_entry_id FK
    text reason
    enum status "pending approved rejected"
    bigint reviewed_by FK
  }
  calendar_days_off {
    bigint id PK
    bigint semester_id FK
    date day UK
    varchar title
    enum kind "holiday exam_off other"
  }
```

## 3 · Exam routine (9 tables)

The exam period, gap rules and seat strategy are stored on `exam_schedules`. A course split across rooms has one `exam_rooms` row per room. Unique keys stop the database itself from accepting a double-booked seat, a student seated twice in one exam, or a teacher with two duties in the same slot.

```mermaid
erDiagram
  semesters ||--o{ exam_schedules : "planned for"
  exam_schedules ||--o{ exam_schedule_departments : covers
  departments ||--o{ exam_schedule_departments : included
  exam_schedules ||--o{ exam_slots : defines
  exam_schedules ||--o{ exam_entries : includes
  courses ||--o{ exam_entries : "examined in"
  exam_slots ||--o{ exam_entries : "placed in"
  exam_entries ||--o{ exam_rooms : "split across"
  rooms ||--o{ exam_rooms : used
  exam_rooms ||--o{ seat_plans : seats
  student_profiles ||--o{ seat_plans : "sits at"
  exam_slots ||--o{ invigilator_duties : needs
  rooms ||--o{ invigilator_duties : "guarded in"
  teacher_profiles ||--o{ invigilator_duties : performs
  teacher_profiles ||--o{ teacher_unavailable_dates : marks
  exam_schedules ||--o{ admit_cards : issues
  student_profiles ||--o{ admit_cards : receives

  exam_schedules {
    bigint id PK
    bigint semester_id FK
    enum exam_type "ct mid final"
    date start_date
    date end_date
    json weekly_off_days "e.g. Fri"
    tinyint min_gap_days
    tinyint max_exams_per_day
    bool allow_shared_rooms
    enum seat_strategy "roll random"
    char variant "A B C"
    enum status "draft approved published"
    json stats "gaps clashes rooms"
  }
  exam_schedule_departments {
    bigint schedule_id PK,FK
    bigint department_id PK,FK
  }
  exam_slots {
    bigint id PK
    bigint schedule_id FK
    date exam_date
    time start_time
    time end_time
  }
  exam_entries {
    bigint id PK
    bigint schedule_id FK
    bigint course_id FK
    bigint exam_slot_id FK "null until solved"
    smallint duration_min
    smallint student_count
    bool is_core
    bool is_locked
  }
  exam_rooms {
    bigint id PK
    bigint exam_entry_id FK
    bigint room_id FK
    smallint allocated_seats
  }
  seat_plans {
    bigint id PK
    bigint exam_room_id FK
    bigint exam_entry_id FK "UK with student_id"
    bigint student_id FK
    varchar seat_no "B-17"
    tinyint row_no
    tinyint col_no
  }
  invigilator_duties {
    bigint id PK
    bigint exam_slot_id FK "UK with teacher_id"
    bigint room_id FK
    bigint teacher_id FK
    enum duty_role "chief assistant"
  }
  teacher_unavailable_dates {
    bigint id PK
    bigint teacher_id FK
    date day
    varchar reason
    enum status "pending approved rejected"
  }
  admit_cards {
    bigint id PK
    bigint schedule_id FK
    bigint student_id FK
    varchar serial_no UK
    varchar file_path
    datetime issued_at
  }
```

## 4 · Question bank, quiz & AI (12 tables)

`questions.body` has a MySQL FULLTEXT index for keyword search. Each question's vector lives in ChromaDB under the same id, and `question_embeddings_ref` records which model and content hash produced it, so edited questions get re-embedded.

```mermaid
erDiagram
  courses ||--o{ questions : "belongs to"
  users ||--o{ questions : uploads
  questions ||--o{ question_tags : tagged
  tags ||--o{ question_tags : labels
  questions ||--o| question_embeddings_ref : "vector in Chroma"
  questions ||--o{ question_bookmarks : saved
  users ||--o{ question_bookmarks : saves
  question_papers ||--o{ question_paper_items : lists
  questions ||--o{ question_paper_items : "used in"
  student_profiles ||--o{ quiz_attempts : takes
  quiz_attempts ||--o{ quiz_answers : records
  questions ||--o{ quiz_answers : answered
  student_profiles ||--o{ study_plans : follows
  users ||--o{ chat_sessions : opens
  chat_sessions ||--o{ chat_logs : contains

  questions {
    bigint id PK
    bigint course_id FK
    bigint semester_id FK
    enum exam_type "ct mid final practice"
    smallint exam_year
    enum q_type "mcq short long"
    text body "FULLTEXT"
    json options
    text answer
    text solution
    decimal marks
    enum difficulty "easy medium hard"
    varchar chapter
    enum source "upload ai manual"
    enum status "pending approved rejected"
    bigint uploaded_by FK
    bigint reviewed_by FK
    char content_hash
  }
  tags {
    bigint id PK
    varchar name UK
    enum kind "topic chapter"
  }
  question_tags {
    bigint question_id PK,FK
    bigint tag_id PK,FK
  }
  question_embeddings_ref {
    bigint question_id PK,FK
    varchar chroma_id UK
    varchar model_name
    char content_hash
  }
  question_bookmarks {
    bigint user_id PK,FK
    bigint question_id PK,FK
  }
  question_papers {
    bigint id PK
    bigint teacher_id FK
    bigint offering_id FK
    varchar title
    char set_label "A B"
    decimal total_marks
  }
  question_paper_items {
    bigint paper_id PK,FK
    bigint question_id PK,FK
    smallint position
  }
  quiz_attempts {
    bigint id PK
    bigint student_id FK
    bigint course_id FK
    smallint total
    smallint score
    datetime finished_at
  }
  quiz_answers {
    bigint id PK
    bigint attempt_id FK
    bigint question_id FK
    text chosen
    bool is_correct
  }
  study_plans {
    bigint id PK
    bigint student_id FK
    bigint exam_schedule_id FK
    json plan
  }
  chat_sessions {
    bigint id PK
    bigint user_id FK
    varchar title
  }
  chat_logs {
    bigint id PK
    bigint session_id FK
    enum sender "user assistant"
    text content
    enum lang "bn en banglish"
    varchar intent
    json sources
    tinyint feedback "-1 0 1"
    int tokens_in
    int tokens_out
  }
```

## 5 · Attendance, notices & system (8 tables)

An attendance session is one class meeting. While a QR check-in is open it holds a random token, and the code on screen is derived from it every 20 seconds. Each student gets one row per session, with `source` saying whether they checked in by QR or were marked by the teacher. A notice's `notified_at` records when its audience was told (scheduled notices are announced when they go live). `reminder_log` keeps one row per reminder sent (exam tomorrow, today's study plan), so none is sent twice. `audit_logs` stores before/after JSON for every admin change and every routine publish.

```mermaid
erDiagram
  course_offerings ||--o{ attendance_sessions : meets
  attendance_sessions ||--o{ attendance : records
  student_profiles ||--o{ attendance : marked
  course_offerings ||--o{ materials : shares
  users ||--o{ notices : posts
  users ||--o{ notifications : receives
  users ||--o{ audit_logs : performs

  attendance_sessions {
    bigint id PK
    bigint offering_id FK
    date class_date
    bigint time_slot_id FK
    enum method "manual qr"
    varchar qr_token
    datetime qr_expires_at
    bigint taken_by FK
  }
  attendance {
    bigint id PK
    bigint session_id FK "UK with student_id"
    bigint student_id FK
    enum status "present absent late"
    varchar source "qr manual"
  }
  materials {
    bigint id PK
    bigint offering_id FK
    bigint uploaded_by FK
    varchar title
    varchar file_path
    varchar file_name
    int file_size
  }
  notices {
    bigint id PK
    bigint author_id FK
    varchar title
    text body
    enum target_type "all department batch section offering"
    bigint target_id
    bool is_pinned
    datetime published_at
    datetime expires_at
    datetime notified_at
  }
  notifications {
    bigint id PK
    bigint user_id FK
    varchar kind
    varchar title
    text body
    varchar link
    bool is_read
    datetime emailed_at
  }
  audit_logs {
    bigint id PK
    bigint actor_id FK
    varchar action
    varchar entity_type
    bigint entity_id
    json before_data
    json after_data
    varchar ip
  }
  system_settings {
    varchar setting_key PK
    json setting_value
  }
  reminder_log {
    bigint id PK
    varchar reminder_key UK
    datetime created_at
  }
```

## 6 · Chatbot knowledge base (2 tables)

Documents the assistant answers rules and procedures from (handbooks, exam rules, FAQs). Each document is split into chunks of about 900 characters at headings and paragraphs. Chunks have a FULLTEXT index for keyword search. When vector search is on, each chunk is also embedded in ChromaDB as `chunk-<id>`, a rebuildable cache under `backend/data/chroma`. Chatbot questions and answers are logged in `chat_logs` (section 4).

```mermaid
erDiagram
  users ||--o{ kb_documents : writes
  kb_documents ||--o{ kb_chunks : "split into"

  kb_documents {
    bigint id PK
    varchar title
    varchar category
    mediumtext body
    varchar source_name
    bool is_published
    bigint created_by FK
  }
  kb_chunks {
    bigint id PK
    bigint document_id FK
    int position
    varchar heading "FULLTEXT (heading, content)"
    text content
  }
```
