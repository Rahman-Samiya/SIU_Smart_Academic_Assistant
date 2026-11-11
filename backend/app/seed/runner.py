"""Seed the database with a demo campus.

Usage (from /backend):  python -m scripts.seed [--reset]

Creates three demo logins (password from SEED_DEMO_PASSWORD, default Siu@12345):
  admin@siu.edu.bd   (admin)
  rahim@siu.edu.bd   (teacher, Abdur Rahim)
  student@siu.edu.bd (student, Nusrat Jahan, CSE-52 A)
Every other teacher is <prefix>@siu.edu.bd; every student is <student_no>@student.siu.edu.bd.
"""
import random
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.base import Base, utcnow
from app.models import (
    Batch, CalendarDayOff, Course, CourseOffering, Department, Enrollment, KnowledgeChunk, KnowledgeDoc, Notice,
    Question, QuestionTag, Role, Room,
    Section, Semester, StudentProfile, SystemSetting, Tag, TeacherAvailability, TeacherProfile, TimeSlot, User,
)
from app.models.enums import (
    AvailabilityStatus, CourseType, Difficulty, EnrollType, NoticeTarget, QuestionExamType, QuestionSource,
    QuestionType, ReviewStatus, RoleName, RoomType,
)
from app.seed import data, question_data
from app.services.questions import content_hash


class SeedError(RuntimeError):
    pass


@dataclass
class SeedSummary:
    counts: dict[str, int] = field(default_factory=dict)
    logins: list[tuple[str, str, str]] = field(default_factory=list)


def wipe(db: Session) -> None:
    """Delete all rows, children first (keeps the schema / Alembic version)."""
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())
    db.flush()


def run(db: Session, *, reset: bool = False, password: str = "Siu@12345") -> SeedSummary:
    if db.scalar(select(func.count()).select_from(User)):
        if not reset:
            raise SeedError("Database already has users. Re-run with --reset to wipe and reseed.")
        wipe(db)

    rng = random.Random(2026)  # deterministic demo data
    pw_hash = hash_password(password)  # hash once; bcrypt is deliberately slow
    summary = SeedSummary()

    # --- Roles & admin -------------------------------------------------------
    roles = {name: Role(name=name.value) for name in RoleName}
    db.add_all(roles.values())
    db.flush()

    admin = User(role_id=roles[RoleName.ADMIN].id, email="admin@siu.edu.bd", password_hash=pw_hash,
                 full_name="SIU Academic Office", full_name_bn="এসআইইউ একাডেমিক অফিস")
    db.add(admin)
    summary.logins.append(("admin", admin.email, password))

    # --- Academic structure --------------------------------------------------
    semester = Semester(**data.SEMESTER, is_current=True)
    db.add(semester)

    depts = {d["code"]: Department(**d) for d in data.DEPARTMENTS}
    db.add_all(depts.values())
    db.flush()

    batches: dict[str, Batch] = {}
    sections: dict[tuple[str, str], Section] = {}
    for code, (dept, year) in data.BATCHES.items():
        b = Batch(department_id=depts[dept].id, code=code, intake_year=year)
        db.add(b)
        db.flush()
        batches[code] = b
        for name in data.SECTIONS:
            s = Section(batch_id=b.id, name=name, student_count=data.STUDENTS_PER_SECTION)
            db.add(s)
            sections[(code, name)] = s
    db.flush()

    # --- Time slots, rooms, calendar, settings -------------------------------
    slots = []
    for i, (label, start, end) in enumerate(data.TIME_SLOTS, start=1):
        slots.append(TimeSlot(label=label, start_time=start, end_time=end, sort_order=i))
    db.add_all(slots)

    for code, building, floor, cap, exam_cap, rtype, dept in data.ROOMS:
        db.add(Room(code=code, building=building, floor=floor, capacity=cap, exam_capacity=exam_cap,
                    room_type=RoomType(rtype), department_id=depts[dept].id if dept else None))

    for day, title in data.HOLIDAYS:
        db.add(CalendarDayOff(semester_id=semester.id, day=day, title=title))

    for key, value in data.SYSTEM_SETTINGS.items():
        db.add(SystemSetting(setting_key=key, setting_value=value))
    db.flush()
    slot_by_order = {s.sort_order: s for s in slots}

    # --- Teachers ------------------------------------------------------------
    teachers: dict[str, TeacherProfile] = {}
    for n, (prefix, name, name_bn, dept, designation, aliases) in enumerate(data.TEACHERS, start=1):
        u = User(role_id=roles[RoleName.TEACHER].id, email=f"{prefix}@siu.edu.bd", password_hash=pw_hash,
                 full_name=name, full_name_bn=name_bn)
        db.add(u)
        db.flush()
        tp = TeacherProfile(user_id=u.id, department_id=depts[dept].id, employee_code=f"SIU-T-{100 + n}",
                            designation=designation, aliases=aliases)
        db.add(tp)
        teachers[prefix] = tp
    summary.logins.append(("teacher", "rahim@siu.edu.bd", password))
    db.flush()

    for prefix, days, orders, status in data.AVAILABILITY:
        for d in days:
            for o in orders:
                db.add(TeacherAvailability(teacher_id=teachers[prefix].user_id, semester_id=semester.id,
                                           day_of_week=d, time_slot_id=slot_by_order[o].id,
                                           status=AvailabilityStatus(status)))

    # --- Courses & offerings -------------------------------------------------
    courses: dict[str, Course] = {}
    offerings: dict[tuple[str, str], CourseOffering] = {}  # (course code, "BATCH SECTION")
    for batch_code, rows in data.CURRICULUM.items():
        dept_id = batches[batch_code].department_id
        for code, title, credit, ctype, weekly, span, core, teacher in rows:
            c = Course(department_id=dept_id, code=code, title=title, credit=credit,
                       course_type=CourseType(ctype), weekly_classes=weekly, lab_slot_span=span, is_core=core)
            db.add(c)
            db.flush()
            courses[code] = c
            for sec in data.SECTIONS:
                o = CourseOffering(semester_id=semester.id, course_id=c.id,
                                   section_id=sections[(batch_code, sec)].id,
                                   teacher_id=teachers[teacher].user_id,
                                   expected_students=data.STUDENTS_PER_SECTION)
                db.add(o)
                offerings[(code, f"{batch_code} {sec}")] = o
    db.flush()

    # --- Students & regular enrollments --------------------------------------
    used_names: set[str] = set()
    students_by_roll: dict[tuple[str, int], StudentProfile] = {}
    for batch_code in data.BATCHES:
        for s_idx, sec in enumerate(data.SECTIONS):
            section = sections[(batch_code, sec)]
            for i in range(1, data.STUDENTS_PER_SECTION + 1):
                roll = s_idx * data.STUDENTS_PER_SECTION + i
                student_no = f"{batch_code.replace('-', '')}{roll:03d}"
                if batch_code == "CSE-52" and roll == 1:
                    name, name_bn, email = "Nusrat Jahan", "নুসরাত জাহান", "student@siu.edu.bd"
                else:
                    name = _unique_name(rng, used_names)
                    name_bn, email = None, f"{student_no.lower()}@student.siu.edu.bd"
                used_names.add(name)
                u = User(role_id=roles[RoleName.STUDENT].id, email=email, password_hash=pw_hash,
                         full_name=name, full_name_bn=name_bn)
                db.add(u)
                db.flush()
                sp = StudentProfile(user_id=u.id, student_no=student_no, section_id=section.id, roll_no=roll)
                db.add(sp)
                students_by_roll[(batch_code, roll)] = sp
                for code, *_ in data.CURRICULUM[batch_code]:
                    db.add(Enrollment(student_id=u.id, offering_id=offerings[(code, f"{batch_code} {sec}")].id))
    summary.logins.append(("student", "student@siu.edu.bd", password))
    db.flush()

    # --- Retake students (cross-batch enrollments) ---------------------------
    for batch_code, rolls, course_code, target_batch, target_sec in data.RETAKES:
        offering = offerings[(course_code, f"{target_batch} {target_sec}")]
        for roll in rolls:
            sp = students_by_roll[(batch_code, roll)]
            sp.is_irregular = True
            db.add(Enrollment(student_id=sp.user_id, offering_id=offering.id, enroll_type=EnrollType.RETAKE))
        offering.expected_students += len(rolls)
    db.flush()

    # --- Question bank samples -----------------------------------------------
    tags: dict[str, Tag] = {}
    author = {"CSE-301": "rahim", "CSE-303": "farhana", "CSE-305": "mahmud", "CSE-201": "rahim"}
    rows = [(*row, data.MCQ_OPTIONS.get(row[7])) for row in data.QUESTIONS] + list(question_data.BANK)
    for course, etype, year, qtype, chapter, diff, marks, body, answer, topics, options in rows:
        q = Question(course_id=courses[course].id, semester_id=None, exam_type=QuestionExamType(etype),
                     exam_year=year, q_type=QuestionType(qtype), body=body, answer=answer,
                     options=options, marks=marks, difficulty=Difficulty(diff),
                     chapter=chapter, source=QuestionSource.MANUAL, status=ReviewStatus.APPROVED,
                     uploaded_by=teachers[author.get(course, "rahim")].user_id, reviewed_by=admin.id,
                     content_hash=content_hash(body))
        db.add(q)
        db.flush()
        for t in topics:
            if t not in tags:
                tags[t] = Tag(name=t)
                db.add(tags[t])
                db.flush()
            db.add(QuestionTag(question_id=q.id, tag_id=tags[t].id))

    # --- Notices -------------------------------------------------------------
    now = utcnow()
    for title, body, target, target_code, pinned in data.NOTICES:
        target_id = batches[target_code].id if target == "batch" else None
        db.add(Notice(author_id=admin.id, title=title, body=body, target_type=NoticeTarget(target),
                      target_id=target_id, is_pinned=pinned, published_at=now, notified_at=now))

    # --- Chatbot knowledge base (demo documents) ------------------------------
    from app.ai.chatbot.retrieval import rechunk
    from app.seed.knowledge_data import DEMO_SOURCE, DOCUMENTS
    for title, category, body in DOCUMENTS:
        doc = KnowledgeDoc(title=title, category=category, body=body, source_name=DEMO_SOURCE, is_published=True,
                           created_by=admin.id)
        db.add(doc)
        db.flush()
        rechunk(db, doc)

    db.commit()

    for model in (User, TeacherProfile, StudentProfile, Department, Batch, Section, Course, CourseOffering,
                  Enrollment, Room, TimeSlot, Question, KnowledgeDoc, KnowledgeChunk):
        summary.counts[model.__tablename__] = db.scalar(select(func.count()).select_from(model))
    return summary


def _unique_name(rng: random.Random, used: set[str]) -> str:
    while True:
        name = f"{rng.choice(data.FIRST_NAMES)} {rng.choice(data.LAST_NAMES)}"
        if name not in used and name != "Nusrat Jahan":
            return name
