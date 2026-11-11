# SIU Smart Academic Assistant

A web app for Sylhet International University with three role-based panels (Admin, Teacher, Student), covering:

- **class routine maker:** generates clash-free weekly routines (OR-Tools), compares alternatives, repairs edits, and handles cancellations and make-up classes;
- **exam routine maker:** exam dates, room allocation, seat plans, invigilator duties and admit cards with a QR check;
- **AI question bank:** past questions, AI-generated and AI-extracted questions with review, Set A / Set B papers, practice quizzes and weak topics;
- **Bangla / English / Banglish chatbot:** answers from live data (classes, exams, seats, duties, free rooms, attendance) and from university documents;
- **attendance:** by checklist or rotating QR code, with low-attendance alerts;
- **study planner, notices and course materials, notifications** (in the app and by email), and **reports**.

**Stack:** React + Vite + TypeScript + Tailwind · FastAPI · MySQL/MariaDB via XAMPP (SQLAlchemy 2 + PyMySQL + Alembic) · OR-Tools CP-SAT · Claude API · ChromaDB

> **Status:** complete (all 9 build steps). See [What to try first](#what-to-try-first) for a 10-minute tour.

Everything runs locally on your computer. There is no Docker.

---

## Requirements

| Tool | Version | Used for |
|---|---|---|
| [XAMPP](https://www.apachefriends.org/) | 8.x (MariaDB 10.4+) | MySQL database and phpMyAdmin |
| [Python](https://www.python.org/downloads/) | 3.11 or newer | Backend API |
| [Node.js](https://nodejs.org/) | 20 or newer | Frontend |

## Setup, step by step

### 1. Install XAMPP and start MySQL

1. Install XAMPP. You only need the **MySQL** and **phpMyAdmin** components.
2. Open the **XAMPP Control Panel** and click **Start** next to **MySQL**. It turns green on port 3306.
3. (Optional) Click **Start** next to **Apache** and open http://localhost/phpmyadmin to browse the data.

### 2. Create the database `siu_assistant`

Pick one of these three ways:

- **phpMyAdmin:** open the **Databases** tab, enter `siu_assistant`, choose collation **utf8mb4_unicode_ci**, then click **Create**.
- **phpMyAdmin SQL tab:** run the contents of [database/create_database.sql](database/create_database.sql).
- **Command line:** after step 4 below, run `python -m scripts.create_db`.

> Use **utf8mb4_unicode_ci**. Other character sets can't store Bangla names correctly.

### 3. Create the `.env` file

In the project root folder, copy `.env.example` to `.env`:

```bash
copy .env.example .env        # Windows (PowerShell: Copy-Item .env.example .env)
```

The defaults already match a fresh XAMPP install (user `root`, empty password):

```ini
DATABASE_URL=mysql+pymysql://root:@localhost:3306/siu_assistant?charset=utf8mb4
ANTHROPIC_API_KEY=your_key_here
JWT_SECRET=change_me
```

If you've set a MySQL root password, put it after `root:`, for example `root:secret@localhost`.

`PUBLIC_APP_URL` (default `http://localhost:5173`) is the address printed in admit-card QR codes. Set it to the address phones can reach, such as your PC's LAN IP, if invigilators will scan cards.

### 4. Install the backend and run migrations

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt   # includes PyTorch for the chatbot's search: allow a few minutes
alembic upgrade head            # creates all 51 tables
```

### 5. Load the demo data

```bash
python -m scripts.seed          # use --reset to wipe and reseed
```

This creates the demo campus, then publishes a class routine and a mid-term exam routine and adds a month of activity (about half a minute; see [Demo data](#demo-data)). `--basic` loads the campus only, if you want to make the routines yourself.

### 6. Start the backend

```bash
uvicorn app.main:app --reload
```

- Health check: http://localhost:8000/api/health
- API docs: http://localhost:8000/api/docs

### 7. Start the frontend

Open a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** and sign in with a demo account. During development the login page has buttons that fill in the demo accounts.

---

## Demo accounts

The password for every account is `Siu@12345`. You can change it with `SEED_DEMO_PASSWORD` in `.env` before seeding.

| Role    | Email                | Who                                   |
|---------|----------------------|---------------------------------------|
| Admin   | `admin@siu.edu.bd`   | SIU Academic Office                   |
| Teacher | `rahim@siu.edu.bd`   | Abdur Rahim (CSE), teaches CSE-201, CSE-301, CSE-302 |
| Student | `student@siu.edu.bd` | Nusrat Jahan, CSE-52 Section A        |

Other teachers sign in as `<name>@siu.edu.bd` (farhana, mahmud, tasnim, shahid, nafisa, kamrul, sabrina, jahid, rubina, anwar, mehedi). Other students sign in as `<student_no>@student.siu.edu.bd`, for example `cse52002@student.siu.edu.bd`. Retake students include `cse52005@student.siu.edu.bd`.

The demo campus is built so that both routine solvers have real constraints to satisfy:

- 2 departments (CSE, EEE), 4 batches, 8 sections, 320 students
- 28 courses, 9 of them labs that need 2 or 3 continuous slots
- 14 rooms: 8 classrooms, 2 exam halls, 4 department labs
- 12 teachers, some with preferred or unavailable time slots
- 12 retake students enrolled in a junior batch's course, so the exam clash matrix has cross-batch clashes
- 6 class slots with a lunch break between slot 4 and slot 5, so labs can't span it
- Friday off, plus Victory Day and Christmas marked as holidays
- 8 sample questions and 2 notices (one for everyone, one for batch CSE-52)

### Demo data

On top of the campus, `python -m scripts.seed` adds activity relative to the day you run it:

- **routines:** a published class routine and a mid-term exam routine starting about 9 days later, with seat plans, invigilator duties and admit cards;
- **attendance:** every class in the routine over the last 4 weeks, about a third of them taken by QR. A few students are below 75%, and they have their alert. Nusrat Jahan (the demo student) sits at exactly 75% in CSE-305;
- **quizzes:** four practice quizzes for the demo student, so Deadlock (CSE-301) and Normalization (CSE-303) show as weak topics;
- **posts:** Abdur Rahim's CT-2 notice and two materials (links) for CSE-301;
- **assistant conversations:** 18 questions from the three demo users in all three languages over the last two weeks, answered from data. One is a question the documents can't answer, so Chat insights has something to show;
- **notifications:** older ones marked read, the last day's left unread.

If today isn't well inside the seeded semester (Fall 2026: 1 Sep to 31 Dec), the semester's dates are moved around today so the history and the exams still make sense. No AI calls are made, even with an API key.

## What to try first

1. **Admin** (`admin@siu.edu.bd`):
   - The **Dashboard** shows the semester and attendance. **Reports** shows attendance by section, room use and teacher workload.
   - **Class routine:** open the published routine, drag a class onto a clash, and press **Repair**.
   - **Exam routine** and **Seat plan & duty:** the mid-term with its seat maps and duties.
   - **Chat insights:** what people asked the assistant.
2. **Teacher** (`rahim@siu.edu.bd`):
   - **Attendance:** take today's class by checklist, or press **QR check-in** and scan the code with a phone signed in as a student.
   - **AI question generator** (needs `ANTHROPIC_API_KEY`) and **Paper builder**.
   - **Notices & materials:** post to your section.
3. **Student** (`student@siu.edu.bd`):
   - **Attendance:** CSE-305 is close to the minimum.
   - **Study planner:** press **Make my plan**.
   - **Exams & seat:** the admit card PDF.
   - **Ask SIU Assistant:** try "amar attendance koto?", "আমার পরীক্ষার সিট কোথায়?" or "kalke amar ki class ache?".


## Admin panel: managing academic data

Sign in as `admin@siu.edu.bd` to use these pages:

| Page | What you can do |
|---|---|
| **Departments & courses** | Add, edit and delete departments, batches (with their sections), sections, courses, rooms and semesters. Only one semester can be current. Labs must run for 2 or 3 continuous slots. |
| **Teachers & students** | Create and edit accounts, activate or deactivate them (accounts are never deleted, so records stay), and reset passwords. A new student is enrolled in their section's current-semester courses. Changing a student's section moves their regular enrollments and keeps retakes. |
| **Course assignment** | Pick the teacher for each course section, with every teacher's weekly load shown beside the list. Offer a set of courses to every section of a batch at once. Add or remove retake and improvement students in any course section. |
| **Audit log** | Every change made here: who made it, when, and the before and after values. Filter by record type, action and date. |

The server enforces these rules, so the same messages appear in the UI, the API and imports:

- **No duplicates:** codes, emails, student IDs and roll numbers within a section must be unique.
- **Records in use can't be deleted:** for example, a department that still has batches. The message says what is still using it.
- **One transaction per change:** each change is saved together with its audit entry, so a failed change leaves no trace.

### Bulk import (CSV or Excel)

The **Import** button appears on Teachers, Students, Courses and Rooms. Each import dialog has a **Download template** button with example rows.

1. **Check:** choosing a file runs a dry run. Every row is validated and every problem is listed by row number. Nothing is saved.
2. **Import:** this is only enabled when every row is valid. The whole file is saved in one transaction.
3. **Matching:** rows match existing records on their key (`student_no`, `employee_code`, course `code`, room `code`). A match is updated; anything else is created. Importing the same file twice doesn't create duplicates.
4. **Default passwords:** a new student's first password is their student ID, and a new teacher's is their employee code, unless the file has a `password` column.

| File | Required columns | Optional columns |
|---|---|---|
| students | `student_no, full_name, batch, section, roll_no` | `email, full_name_bn, phone, password` |
| teachers | `employee_code, full_name, email, department, designation` | `full_name_bn, phone, aliases, max_weekly_slots, password` |
| courses | `code, title, department, credit, course_type` | `weekly_classes, lab_slot_span, is_core` |
| rooms | `code, building, capacity, room_type` | `floor, exam_capacity, department, is_active` |

- **Excel CSVs:** save Bangla names as **CSV UTF-8**. Plain CSV from Excel turns them into `????`. `.xlsx` files always work.
- **Headers are flexible:** `Student No`, `student_no` and `STUDENT-NO` all match.
- **Limits:** 5 MB and 5,000 rows per file.

## Class routine maker

### Admin: Scheduling → Class routine

1. **Week & time slots:** choose the working days (Friday is off by default) and edit the class time slots. A gap of more than 15 minutes between slots counts as a break, and labs never run across one.
2. **Generate:** pick 1–3 alternatives and a search time. On the demo campus each alternative is solved to proven optimal in about 3 seconds. Problems that make a routine impossible are listed before solving, for example a course section with no teacher or a lab that no room can seat.
3. **Compare:** the table shows each routine's clashes, student gaps, maximum classes per day, teacher gaps, how many preferred slots were used, exam halls used, and solve time. The best value in each column is green.
4. **Review & edit:** view by section, teacher or room.
   - Drag a class to another cell to move it. While dragging, the cells where its teacher or section is already busy turn red.
   - Click a class to change its room or lock it in place.
   - Every clash is listed with a plain explanation, and its cards turn red.
5. **Repair clashes:** this re-solves only the classes that break a rule and keeps everything else, including locked classes, where it is. The result is saved as a new draft.
6. **Approve / Publish:** publishing needs zero clashes. It archives the previously published routine and notifies every student and teacher.
7. **Export:** download a PDF of the current view or of every section, teacher or room (one page each, A4 landscape).

### How the solver works (`backend/app/solver/class_routine/`)

The solver uses Google OR-Tools CP-SAT in two stages:

- **Stage 1, times:** each class meeting gets a day and start slot.
  - *Hard rules:* a teacher, a section and an offering each get at most one class per slot; a course meets at most once a day; teacher unavailability is respected; labs run in continuous slots; locked classes stay put.
  - *Room capacity:* in every slot, the classes needing at least *c* seats never outnumber the rooms with at least *c* seats. This is checked per room kind and per department's labs.
  - *Optimised:* fewer gaps in students' days, no more than 4 classes a day per section or teacher, teachers' preferred slots, fewer last-slot classes.
- **Stage 2, rooms:** each meeting gets a room. It prefers keeping a section in the same room and keeps exam halls free.
- **Why two stages:** the capacity counting in stage 1 guarantees stage 2 can always find rooms. Splitting time from room keeps the model about 10 times smaller than solving both together.
- **Validator:** `validator.py` checks any routine, including hand-edited ones, for room, teacher and section clashes, capacity, room type, breaks, off-days, unavailability and missing meetings.

### Teachers

- **Availability:** click cells to mark *Preferred* or *Unavailable*. If the published routine now clashes, a repaired draft is created automatically and the academic office is notified.
- **My routine:** click a class to **cancel** or **reschedule** one date. A reschedule only offers times when the teacher and the section are both free, together with free rooms that fit. Enrolled students are notified.
- **Change requests:** ask the academic office to move a weekly class; they approve or decline it with a note.
- **Exports:** PDF and **Add to calendar** (.ics). Cancelled dates and holidays are left out, and moved classes appear on their new date.

### Students

- **Class routine:** the week as a grid, or as a day-by-day list on phones, including retake classes. It shows today's classes and any cancellations or moves in the next 3 weeks.
- **Exports:** PDF and calendar (.ics) downloads.
- **Dashboard:** shows today's classes.

The bell in the top bar shows in-app notifications: routine published, class cancelled or moved, change request answered, and routine needs repair.

## Exam routine maker

### Admin: Scheduling → Exam routine

1. **Period & rules:** title, exam type (class test, mid-term, final), first and last day, departments, exam slots per day (default 10:00–12:00 and 14:00–16:00), weekly off-days, free days between a student's exams (0–3), exams per student per day (1–2), seat order (by student ID or shuffled), whether two courses may share a room, and whether lab courses are included. Holidays in the period are shown and skipped.
2. **Check:** while you edit, the panel shows how many exams, students and exam days there are, and the *student groups*: students who sit exactly the same exams. Retake students form their own groups (for example "CSE-52 + CSE-201"), which is how their extra exam is kept clear of their own batch's exams. A period that's too short is explained before you generate, for example "8 students (CSE-52 + CSE-201) sit 6 exams. With 1 free day between exam days the period only fits 4."
3. **Generate:** 1–3 alternatives, each with exam times, rooms, every student's seat and the invigilators. On the demo campus each takes about 3 seconds.
4. **Compare:** clashes, exam days, average free days between exams, core-course preparation, rooms used, seat fill and duties per teacher.
5. **Review & edit:** a calendar of the whole period, with off-days and holidays hatched. Drag an exam to another slot; slots that would give any student two exams at once, too many in a day or too small a gap turn red. Rooms, seats and duties are rebuilt after each move. **Repair** re-places only the exams in conflict (a hand-moved exam stays locked). The **Clash matrix** tab shows how many students every pair of exams shares.
6. **Approve / Publish:** publishing needs zero rule breaks. It issues an admit card to every student, notifies students and invigilators, and archives any earlier schedule of the same exam type.

### Admin: Scheduling → Seat plan & duty

- **Rooms & seats:** per exam slot, every room with its courses, fill and invigilators, and a seat map seen from the back of the room. PDF seat plans (one A4 page per room and slot, with a door list of ID ranges) for one slot or the whole exam.
- **Invigilators:** duties per teacher and the full roster. Pick another name to swap an invigilator; the app only offers teachers who are free in that slot and not on leave. Roster PDF.
- **Admit cards:** PDF per section or for everyone. Each card lists the student's exams with date, time, room and seat, and carries a QR code that opens a public check page (`/verify/<serial>`) showing whether the card is genuine and current.
- **Leave requests:** teachers ask for days they can't invigilate. Approving one hands that teacher's duties on that day to the least-loaded free colleague and notifies them.

### How the exam solver works (`backend/app/solver/exam_routine/`)

- **Stage 1, times (CP-SAT):** every course gets one exam slot. *Hard rules* per student group: no two exams at once, at most *n* exams a day, and at least *g* free calendar days between exam days (off-days count). Each slot fits in the exam seats. *Optimised:* core courses get one extra preparation day, fewer students sit exams with only the minimum gap, morning slots come before afternoon ones, and a slot doesn't need more invigilators than are free that day.
- **Stage 2, rooms (CP-SAT per slot):** each course is split across rooms by exam seats, using as few rooms and splits as possible, keeping a course in one building, and choosing the smallest room for a remainder. When two courses share a room each gets every other column. If a slot can't be seated, that combination is forbidden and stage 1 runs again.
- **Seats:** students are seated by ID (or shuffled, seeded). In a shared room, the papers alternate by column, so neighbours sit a different paper. A room at most half full is filled in a checkerboard pattern.
- **Stage 3, invigilators (CP-SAT):** each room needs one invigilator per 40 seated students. The most senior is the chief. Rules: one room at a time, at most 2 duties a day, never on an approved leave day. The load is balanced, and two duties on one day are avoided. Too few teachers is a warning, not a failure.

### Teachers: Schedule → Exam duty

Upcoming duties show the room, building, floor, role, courses, number of students and co-invigilators. Teachers can download a duty sheet PDF and ask for days off; a pending request can be withdrawn.

### Students: Schedule → Exams & seat

The next exam is shown with its room and seat, followed by every exam with the free days between them and a seat map of the room (their own seat highlighted; other students show only a course code). They can download their admit card. The dashboard shows the next exam too.

## Question bank & AI

AI features use the Claude API (model `CLAUDE_MODEL`, default `claude-opus-5-5`). Put your key in `.env` as `ANTHROPIC_API_KEY` and restart the backend. Without a key, everything except the AI buttons still works, and the pages say AI is off. Each user gets `AI_CALLS_PER_HOUR` AI calls an hour (default 30).

### Teachers

- **Question bank** (Questions → Question bank): browse and search past questions by course, exam, year, type, difficulty and topic. Search uses MariaDB FULLTEXT, with prefix matching, so "bank alg" finds "Banker's algorithm". Add a question by hand (MCQ options with the correct one marked, or a model answer), or **import a past paper**: paste its text or upload the PDF (up to 10 MB, scans included) and Claude splits it into separate questions for you to check. Exact duplicates are refused; near-duplicates are flagged with their similarity.
- **AI question generator**: pick a course, topic, type, difficulty, count, marks and language (English or Bangla). Claude writes questions in the style of the course's existing bank questions, which it is shown so it doesn't repeat them. Each draft is checked (an MCQ needs one correct answer among its options), can be edited, and is saved only if you tick it.
- New, imported and generated questions wait for the academic office's review before students or papers can use them.
- **Paper builder**: set sections (for example 5 MCQ × 1, 2 short × 4, 2 long × 10), the difficulty mix, the topics the paper must cover, and one set or Set A + Set B. A CP-SAT model picks approved questions so the sets share nothing, follow the difficulty mix and cover as many topics as possible. Questions used in the last 12 months can be skipped. Swap any question for a suggested alternative. Download the question paper and a separate answer key as PDFs.

### Admins: Content → Question review

Questions waiting for review, with duplicate warnings. Approve them, or send them back with a note, one at a time or in bulk. The teacher is notified either way.

### Students

- **Question bank**: search past questions, reveal answers, bookmark questions to revise.
- **Practice quiz**: MCQs from an enrolled course's bank, favouring questions you haven't got right yet and your weak topics. If the bank runs short, Claude writes the missing questions; they are marked "not yet reviewed" and go to the teachers' review queue. After submitting, Claude explains each wrong answer; without a key, the bank's stored solution is shown instead.
- **Weak topics**: accuracy per topic across all quizzes. A topic is weak at under 60% after at least 3 answers, with a one-click practice quiz on it.

### How the AI is used (`backend/app/ai/`)

- **Structured outputs:** every call returns a validated Pydantic object (structured outputs), so the code never parses free text.
- **Refusal fallback:** requests use server-side refusal fallback (`fallbacks: "default"`).
- **Prompt caching:** the system prompts are cached.
- **Effort per task:** medium for writing and extracting questions, low for quiz explanations.
- **Failures:** a refusal, a cut-off answer or an API outage becomes a clear message instead of an error page.
- **Prompts:** in `prompts.py`.

## Chatbot (Ask SIU Assistant)

Every panel has **Ask SIU Assistant**, which you can also open with the **Ask** button in the top bar. It replies in the language and script you write in: English, Bangla (বাংলা) or Banglish ("amar exam kobe?").

### What it answers from live data

Every answer uses the signed-in user's own data:

| Topic | Examples | Who |
|---|---|---|
| Classes on a day, this week, or the next class | "kalke amar class ache?", "আগামীকাল আমার কী ক্লাস?", "my next class" | Students and teachers. Admins name a course or teacher. |
| Exam dates, room and seat, admit card | "CSE-301 exam kobe?", "আমার পরীক্ষার সিট কোথায়?" | Students see their seat. Teachers see their courses' exams. Admins see any course. |
| Invigilation duties | "amar duty kobe?", "Rahim sir er duty" | Teachers. Admins name a teacher. |
| Free rooms now, at a time, or by slot | "ekhon kon room khali?", "room 401 free at 2pm?", "বৃহস্পতিবার কোন রুম খালি?" | Everyone |
| Who teaches a course, a teacher's contact | "Who teaches Database Systems?", "Farhana mam er email?" | Everyone |
| Notices | "latest notices" | Everyone |
| Weak topics | "my weak topics" | Students |
| Rules and procedures | "What is the attendance rule?", "exam miss korle ki korbo?" | Everyone, from the knowledge base |

**Follow-ups work.** After "classes on Monday", "and Tuesday?" continues the topic. After "CSE-303 exam kobe?", "seat?" means that exam's seat.

**Calendar details are handled.** Answers account for holidays, the weekly off day, cancelled and make-up classes, and rooms in use for exams.

### With and without an API key

- **Without a key** (or if Claude is unavailable), the reply is the data itself, worded in the user's language. The assistant looks up the data itself either way, so it always works.
- **With `ANTHROPIC_API_KEY` set**, Claude writes the reply from that data and streams it as it writes.

Each answer:

- says whether it came from AI or straight from the data ("AI" or "From data");
- links to the page that shows the same information;
- can be rated helpful or not.

Each user can send `CHAT_MESSAGES_PER_HOUR` messages an hour (default 60).

### Admins: Assistant → Knowledge base

- **Adding documents:** type or paste them, or upload a PDF, TXT or Markdown file. An uploaded file's text is extracted for you to check before saving. Scanned PDFs without a text layer are refused.
- **Writing tips:** short headings and one topic per paragraph work best. An FAQ question (a line ending in "?") is kept together with its answer.
- **Test a question:** shows what the assistant would find, and whether it matched by keywords, by meaning, or both.
- **Demo documents:** the seed adds six, marked "Demo: replace":
  - attendance;
  - exam rules;
  - grading;
  - registration and payments;
  - portal help;
  - a Bangla FAQ.

  They are sample policies, **not official SIU documents**. Replace them with the real ones before students use the assistant. They deliberately leave out fee amounts, so the assistant sends people to the accounts office instead of guessing.

### Admins: Assistant → Chat insights

- questions per day;
- topics, languages and roles;
- the share of questions answered from data or documents;
- ratings;
- the questions it couldn't answer. Add documents to cover those.

### How it works (`backend/app/ai/chatbot/`)

1. **Language** (`lang.py`): Bangla script, Latin text with Banglish words ("ki", "kobe", "ache"), or English.
2. **Intent and details** (`intents.py`, `lexicon.py`): a rule-based classifier with word lists in all three languages, so it needs no API key. It recognises:
   - days: "kalke", "বৃহস্পতিবার", "12 Nov";
   - times: "10:30", "বিকাল ৩টা", "3tay";
   - course codes, names and shorthand: "DBMS", "OS";
   - teacher names and aliases: "Rahim sir", "রহিম স্যার";
   - rooms.
3. **Live data** (`facts.py`): each topic has a lookup limited to what that user is allowed to see. Students never see other students' seats.
4. **Knowledge base** (`retrieval.py`):
   - **Two searches:** MySQL FULLTEXT keyword search plus ChromaDB vector search with the multilingual model `paraphrase-multilingual-MiniLM-L12-v2`, merged by reciprocal-rank fusion.
   - **Across languages:** a Bangla question finds an English rule by meaning. Banglish words are also translated into English search terms.
   - **The index** is a cache of the `kb_chunks` table under `backend/data/chroma`. It is built at startup and kept in sync on every edit, and is safe to delete.
   - **`RAG_VECTOR=false`** switches to keyword search only. With it on, the first start downloads the model (about 470 MB).
5. **Answer**: Claude receives the data, the document excerpts and the last few turns. It runs at low effort, streams its reply, and uses a cached system prompt and the refusal fallback. It is told to:
   - use only those for SIU facts;
   - cite documents as [1];
   - reply in the user's language.

   Without AI, the templates in `phrases.py` word the reply in all three languages.

## Attendance

### Teachers: Class → Attendance

- **Today's classes** come from the published routine, including make-up classes, with cancelled ones greyed out. Pick another day with the arrows, or add an extra class that isn't in the routine.
- **Checklist:** P / L / A for each student, a button to mark everyone not yet marked present, and "Save, rest absent". Each student's overall percentage in the course is shown, in red below the minimum. Marks can be corrected for 14 days.
- **QR check-in** (on the day of the class): a QR code and a six-digit code on the projector, with a full-screen view, a live count and the latest names.
  - Students scan it with their phone camera (it opens the portal and checks them in, after sign-in if needed) or type the code on their Attendance page.
  - The code changes every 20 seconds and is a keyed hash of a random token, so a photo forwarded to a friend stops working. The current and the previous code are accepted.
  - Only students enrolled in that course section can check in, once each, and each student has 10 tries a minute.
  - When the teacher closes the check-in, or its time runs out, everyone who didn't check in is marked absent. The checklist can still correct any mark.
- **Reports:** average and number of students below the minimum per section, a per-student table, the classes taken, and a CSV download (opens in Excel with Bangla names intact).

### Students: Campus → Attendance

Percentage per course (present and late count as attended), a bar with the minimum marked, recent classes, and **how many more classes you can miss** before the end of the semester, from the classes left in the routine. When a student drops below the minimum (the `attendance_threshold_percent` setting, 75%) after at least 3 marked classes, they get a notification once. The assistant answers "amar attendance koto?", "আমার উপস্থিতি কত?" and "my attendance in CSE-301" from the same data; "attendance er niyom ki?" still goes to the knowledge base.

## Study planner (Students: Study → Study planner)

A day-by-day plan from today to the last exam, rule-based so it works without an API key:

- exam dates from the published exam routine (with room and seat), or dates the student enters before it is out;
- about 4 hours of study per credit, plus 2 hours per weak topic from the student's quizzes;
- each day's hours go to the course with the most study still needed per day left before its exam;
- weak topics first (study, then a practice quiz), then the topics asked most often in the question bank;
- the day before an exam is revision for that course only (weak topics, a timed past paper, check the seat and admit card); on an exam day the rest of the time goes to the next exam;
- rest days stay free unless an exam is the next day.

Tasks can be ticked off. The plan warns when there is too little time for a course, and says so when the exam routine changes after the plan was made. Today's tasks are on the dashboard, and a reminder arrives at 7 am.

## Notices and course materials

- **Admins (Content → Notice board):** post to everyone, a department, a batch, a section or a course section. Publish now, schedule for later, or save a draft; pin to the top; hide after a date.
- **Teachers (Class → Notices & materials):** post to their own course sections, and share files (PDF, Office, images, code, ZIP; up to 20 MB) or links. Files are stored under `backend/data/uploads` with random names and served only to the teacher, the section's students and admins.
- **Students (Campus → Notices):** notices for them (pinned first, searchable) and materials by course.

Everyone in a notice's audience gets a notification when it goes live, once, including scheduled notices.

## Notifications and email

The bell in the top bar collects every notification:

- routines and exam routines published;
- classes cancelled or moved;
- invigilation duties;
- notices and new materials;
- low attendance;
- **exam tomorrow** (with room and seat; invigilators get theirs too);
- **today's study plan**.

**Email copies** are off by default. Set `EMAIL_BACKEND=smtp` and the `SMTP_*` settings to send them, or `EMAIL_BACKEND=console` to write them to `backend/data/outbox.log` for a demo. Each user can turn email off from the bell menu. Only important kinds are emailed, at most a minute after the notification, and never notifications more than a day old.

Reminders, scheduled notices, closing QR check-ins and emails run in a background loop inside the API once a minute (`BACKGROUND_JOBS=true`). Each reminder is recorded in `reminder_log`, so it is sent once even after a restart.

## Reports (Admins: Insights → Reports)

- **Attendance:** average and students below the minimum per course section.
- **Room use:** the share of weekly class slots each room is booked in the published routine.
- **Teacher workload:** weekly class slots against each teacher's maximum, invigilation duties, and attendance taken.

Each table downloads as CSV.

## Importing the schema without Python (phpMyAdmin)

[database/schema.sql](database/schema.sql) creates the `siu_assistant` database and all 51 tables in one file.

1. In phpMyAdmin, click **Import** with no database selected, choose `database/schema.sql`, and click **Go**.
2. The file also records the migration version, so `alembic upgrade head` afterwards has nothing left to do.
3. Demo data still comes from `python -m scripts.seed`.

If a migration changes, regenerate the file with `python -m scripts.export_schema`. A test fails if it's out of date.

## How sign-in works

- **Access token:** a short-lived JWT (30 minutes) the app keeps in memory and sends as `Authorization: Bearer`.
- **Refresh token:** kept in an **httpOnly cookie** that JavaScript can't read. It is limited to `/api/v1/auth` and can be used only once: each refresh replaces it with a new one. That's how a page reload keeps you signed in without storing tokens in localStorage.
- **Stolen-token protection:** if an already-used refresh token comes back more than 30 seconds later, the user is signed out on every device. The 30-second window allows two tabs refreshing at the same moment.
- **Rate limit:** sign-in allows 10 attempts per account per 5 minutes.
- **Role checks:** every role's API is checked on the server (`require_roles`). A wrong-role request gets `403`, and the frontend redirects to the user's own panel.

## Tests

```bash
cd backend
pytest
```

The tests run on SQLite, so they don't need MySQL running. They cover:

- **Schema:** all 51 tables are InnoDB with utf8mb4; constraint names fit MySQL's 64-character limit; the migration matches the models and upgrades and downgrades cleanly; `schema.sql` is current and MariaDB-safe.
- **Seed:** counts, demo logins, retake enrollments, Bangla text, a refusal to run twice, and the demo activity (routines published, attendance history with the demo student at 75% in CSE-305, weak topics, assistant conversations answered without Claude).
- **Auth:** login, wrong password, disabled account, rate limit, token rotation, reuse detection, logout, and each role's access to every panel API.
- **Class solver** (`test_class_solver.py`): hard constraints, labs in continuous slots and lab rooms, capacity, teacher unavailability, locked classes, preferences, distinct alternatives, prechecks for impossible input, and the validator catching hand-made mistakes.
- **Routine API** (`test_routines_api.py`): generate and compare; a drag that causes a clash blocks publishing, and repair fixes it while moving at most 4 classes; publish, archive and notifications; student and teacher routines with PDF and .ics; cancel and reschedule; availability changes triggering automatic repair; change requests; time-slot validation.
- **Exam solver** (`test_exam_solver.py`): student groups (retakes included), slots skipping off-days and holidays, clash/daily-limit/gap rules, core preparation days, prechecks for a short period or an oversized course, distinct alternatives, fixed exams, room splitting and sharing, alternating-column and checkerboard seating, invigilator rules (leave, one room at a time, one chief per room, balanced load), and the validator.
- **Exam API** (`test_exams_api.py`): setup and checks; config validation; two complete clash-free alternatives with every student seated once per exam; seat maps without double-booked seats; a drag into a clash blocks approval and repair keeps the locked exam; publish issues 320 admit cards and notifies; student exams, seat map privacy, admit card PDF and QR check; a retake student's 6 exams; admin PDFs; teacher duties and leave approval reassigning duties; manual duty swaps; publishing another schedule archives the first and invalidates its cards.
- **Question bank & AI** (`test_questions_api.py`): search, topic filters and facets; MCQ validation; duplicate refusal; teacher-to-admin review with notifications; department limits; bookmarks; AI off without a key; generating and extracting with a fake Claude client (including a broken draft that's flagged); the hourly AI limit; the paper builder's two disjoint sets, swap, PDFs, access rules and the "not enough questions" explanation; quizzes from the bank, with AI-added questions and AI explanations; weak topics.
- **Claude client** (`test_claude_client.py`): the real client against a mocked HTTP transport. It checks the exact request (model, JSON schema, effort, refusal fallback, cached system prompt), handles refusals, cut-off answers, a bad key and outages, and streams chat answers piece by piece.
- **Chatbot classifier** (`test_chat_intents.py`):
  - language detection;
  - the same questions in English, Bangla and Banglish reaching the same intent;
  - days, times, course codes, names and shorthand, teacher aliases and rooms;
  - follow-ups;
  - rule questions going to the knowledge base;
  - chunking;
  - the phrasebook (Banglish replies never contain Bangla script).
- **Chatbot API** (`test_chat_api.py`):
  - answers from a published routine and exam schedule for each role and language;
  - follow-ups;
  - knowledge-base answers, and "not found";
  - sessions, rename, delete and ratings;
  - privacy between users;
  - validation and the hourly limit;
  - a fake streaming Claude (grounded context, history, token logging);
  - falling back to the data when Claude fails or refuses;
  - knowledge-base admin, PDF and Markdown upload, and the search preview;
  - insights;
  - the stream surviving FastAPI closing the request's database session.
- **Chatbot lookups** (`test_chat_facts.py`): about 30 real questions from students, teachers and admins in all three languages, each answered from the published routine and exam data in the asker's script; course info, off days and holidays.
- **Vector search** (`test_chat_rag.py`): ChromaDB with a stand-in embedder.
  - Syncing adds, updates and removes chunks.
  - A Bangla question finds an English document that keyword search misses.
  - A broken model falls back to keyword search.
- **Attendance** (`test_attendance_api.py`):
  - a teacher's classes on a day from the routine;
  - checklist marks and corrections;
  - the 14-day edit window, future dates and other teachers' sections refused;
  - one low-attendance alert per drop;
  - QR check-in: typed and scanned codes, an old code refused, students of other sections refused, closing marks the rest absent, the background jobs close an expired check-in;
  - the check-in rate limit;
  - reports and CSV;
  - the student's view with "classes you can still miss";
  - admin reports;
  - the assistant's attendance answer in three languages.
- **Notices and materials** (`test_notices_api.py`):
  - audiences and who sees what;
  - teachers limited to their sections;
  - drafts, and scheduled notices announced exactly once;
  - edit rights;
  - material upload, download rights, file-type and link checks;
  - email preferences and the console email backend.
- **Study planner** (`test_planner.py`):
  - the plan builder: every day to the last exam, revision the day before, weak topics first, nearer exams get more time, rest days, warnings;
  - the API from the exam routine and from the student's own dates, ticking tasks, validation;
  - exam and plan reminders sent once.
- **Admin:** create, edit and delete with duplicate and still-in-use checks; lab and semester rules; default passwords; deactivation; section moves; teacher assignment and load; retake enrollment rules; CSV and Excel import (dry run, all-or-nothing, re-import updates); the audit trail, including that failed changes leave no entry; and that teachers and students get 403 on every admin endpoint.

Coverage: `pytest --cov=app` (about 90% of the backend).

Frontend type-check and build: `cd frontend && npm run build`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Can't connect to MySQL server on 'localhost'` | Start MySQL in the XAMPP Control Panel. |
| `Unknown database 'siu_assistant'` | Do setup step 2, or run `python -m scripts.create_db`. |
| `Access denied for user 'root'` | Your root account has a password. Add it to `DATABASE_URL` in `.env`. |
| Bangla shows as `????` in phpMyAdmin | The database was created with another collation. Drop it and recreate it with utf8mb4_unicode_ci. |
| Login page says "Can't reach the server" | The backend isn't running. Start uvicorn (setup step 6). |
| `Seed skipped: Database already has users` | The data is already there. Use `python -m scripts.seed --reset` to start over. |
| The assistant's badge says "Search warming up" for minutes | The first start downloads the embedding model (about 470 MB). Wait for it, or set `RAG_VECTOR=false` in `.env` to use keyword search only. |
| Emails don't arrive | Check `EMAIL_BACKEND=smtp` and the `SMTP_*` settings, and the API log for "Email delivery stopped". Try `EMAIL_BACKEND=console` first: emails then appear in `backend/data/outbox.log`. |
| A student's QR scan says the code has changed | The code changes every 20 seconds. Scan the screen again, or type the six-digit code. |
| No internet on the server | Set `RAG_VECTOR=false`. The assistant still answers about schedules, seats, duties and rooms, and finds rules by keyword. Only Claude-written answers need the internet. |

## Project layout

```
backend/
  app/api/        deps.py (auth + role guards), v1/ routers (auth, teacher, student, exams_personal + public admit check)
  app/api/v1/admin/  dashboard, academic CRUD (crud.py factory), users, offerings, imports, audit
  app/core/       config (.env), security (bcrypt + JWT), rate limiter
  app/models/     51 SQLAlchemy models
  app/services/   auth, users, enrollment, importer (CSV/Excel), audit, notices, routines, exams, exports, questions, papers, quiz, chat, knowledge, notify, ical
  app/solver/class_routine/  problem loader, CP-SAT model (2 stages), validator + metrics
  app/solver/exam_routine/   student groups, CP-SAT times / rooms / invigilators, seating, validator
  app/ai/         Claude client (structured outputs, streaming, fallback, rate limit) and prompts
  app/ai/chatbot/ language detection, intent classifier, live-data lookups, knowledge-base retrieval
                  (FULLTEXT + ChromaDB), answer wording, chat prompt
  app/pdf/        fpdf2 + HarfBuzz PDFs (routines, seat plans, rosters, admit cards with QR), Hind Siliguri fonts, SIU crest
  app/seed/       demo campus data, question bank, knowledge-base documents + seeder
  alembic/        migrations
  scripts/        create_db, seed, export_schema
  tests/
frontend/src/
  api/            axios client (token refresh), typed endpoints
  components/     layout (AppShell, Sidebar, Topbar), ui (table, form, modal, toasts), admin (CrudSection, ImportDialog), chat (Markdown)
  pages/          auth, admin, teacher, student, AssistantPage (all roles)
  routes/         router, role guards, navigation per role
  styles/         design tokens (light/dark)
database/         create_database.sql, schema.sql (phpMyAdmin import)
docs/             er-diagram.md
```

## Running it for real users

The steps above are for a local demo. Before students and teachers use it:

- **Secrets:** set `ENVIRONMENT=production` and a long random `JWT_SECRET`. The app refuses to start in production with the default secret. Give MySQL a password and use a dedicated user in `DATABASE_URL` instead of `root`.
- **Real data:** replace the demo knowledge-base documents with the official handbook and exam rules, and import real teachers, students and courses (Admin → Teachers & students / Departments & courses → Import).
- **Run it:**
  - build the frontend (`cd frontend && npm run build`) and serve `frontend/dist` from a web server (nginx, Apache from XAMPP, IIS), sending `/api` to uvicorn;
  - run one uvicorn process (`uvicorn app.main:app --host 127.0.0.1 --port 8000`), because rate limits and background jobs live in that process;
  - set `PUBLIC_APP_URL` and `CORS_ORIGINS` to the site's address, so QR codes on admit cards and attendance work from phones.
- **Email:** set `EMAIL_BACKEND=smtp` and the `SMTP_*` settings.
- **Backups:** the database (`mysqldump siu_assistant`) and `backend/data/uploads` (course materials). `backend/data/chroma` is a cache and rebuilds itself.

## Conventions

- **Timestamps:** `DATETIME` columns store UTC. Every MySQL connection runs `SET time_zone = '+00:00'`, so `CURRENT_TIMESTAMP` defaults are UTC too, even on a XAMPP server set to local time. The UI shows Asia/Dhaka time.
- **Day of week:** `0` = Monday … `4` = Friday … `6` = Sunday (Python `weekday()`).
- **Configurable rules:** off-days, the 75% attendance limit and the default exam slots are stored in the `system_settings` table, not in code.
- **Database compatibility:** the schema avoids MySQL 8-only features, so it runs on MariaDB 10.4+ (XAMPP) and on MySQL 5.7/8.
- **Secrets:** come only from `.env`, which git ignores. With `ENVIRONMENT=production`, the app refuses to start with a weak `JWT_SECRET`.
