"""The demo seed must produce a campus both routine makers can work with."""
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.security import verify_password
from app.models import (
    Course, CourseOffering, Enrollment, Room, Section, StudentProfile, TeacherProfile, User,
)
from app.models.enums import CourseType, EnrollType
from app.seed.runner import SeedError, run


def count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


@pytest.fixture()
def seeded(db):
    run(db, password="Test@123")
    return db


def test_seed_counts(seeded):
    db = seeded
    assert count(db, TeacherProfile) == 12
    assert count(db, StudentProfile) == 320
    assert count(db, Section) == 8
    assert count(db, Course) == 28
    assert count(db, Room) == 14
    assert count(db, CourseOffering) == 56  # 28 courses x 2 sections
    assert db.scalar(select(func.count()).select_from(Course).where(Course.course_type == CourseType.LAB)) == 9


def test_demo_logins_work(seeded):
    for email in ("admin@siu.edu.bd", "rahim@siu.edu.bd", "student@siu.edu.bd"):
        user = seeded.scalar(select(User).where(User.email == email))
        assert user is not None, email
        assert verify_password("Test@123", user.password_hash)
    student = seeded.scalar(select(User).where(User.email == "student@siu.edu.bd"))
    assert student.role_name == "student"
    assert student.student_profile.section.label == "CSE-52 A"
    assert seeded.scalar(select(User).where(User.email == "rahim@siu.edu.bd")).teacher_profile.aliases[0] == "Rahim sir"


def test_retake_students_cross_batches(seeded):
    """Retakes are what make the exam clash matrix non-trivial."""
    retakes = seeded.scalars(select(Enrollment).where(Enrollment.enroll_type == EnrollType.RETAKE)).all()
    assert len(retakes) == 12
    for e in retakes:
        own_batch = e.student.section.batch_id
        assert e.offering.section.batch_id != own_batch


def test_labs_have_lab_rooms_and_continuous_span(seeded):
    labs = seeded.scalars(select(Course).where(Course.course_type == CourseType.LAB)).all()
    assert all(c.lab_slot_span in (2, 3) for c in labs)
    lab_rooms = seeded.scalars(select(Room).where(Room.room_type == "lab")).all()
    assert len(lab_rooms) == 4
    assert all(r.department_id is not None for r in lab_rooms)  # labs belong to a department


def test_room_capacity_fits_sections(seeded):
    """Every section (40) fits in the smallest classroom, so the class solver is feasible on capacity."""
    smallest = seeded.scalar(select(func.min(Room.capacity)).where(Room.room_type == "classroom"))
    assert smallest >= 40


def test_seed_refuses_to_run_twice(seeded):
    with pytest.raises(SeedError):
        run(seeded, password="x")


def test_reset_reseeds_cleanly(seeded):
    run(seeded, reset=True, password="Again@123")
    assert count(seeded, StudentProfile) == 320


def test_duplicate_enrollment_rejected_by_database(seeded):
    e = seeded.scalars(select(Enrollment)).first()
    seeded.add(Enrollment(student_id=e.student_id, offering_id=e.offering_id))
    with pytest.raises(IntegrityError):
        seeded.flush()
    seeded.rollback()


def test_bangla_text_round_trips(seeded):
    rahim = seeded.scalar(select(User).where(User.email == "rahim@siu.edu.bd"))
    assert rahim.full_name_bn == "আব্দুর রহিম"


def test_demo_activity(seeded):
    """`python -m scripts.seed` also publishes routines and adds a month of activity relative to today."""
    from datetime import date

    from app.models import (
        AttendanceSession, ChatLog, ExamSchedule, Material, Notification, QuizAttempt, Routine, Semester,
    )
    from app.models.enums import ChatSender, PlanStatus
    from app.seed.demo import add_demo_activity
    from app.services import attendance as att
    from app.services import chat
    from app.services.quiz import weak_topics

    db = seeded
    today = date.today()
    out = add_demo_activity(db, today=today, time_limit=6)
    sem = db.scalar(select(Semester).where(Semester.is_current.is_(True)))
    assert sem.start_date < today < sem.end_date
    assert db.scalar(select(func.count()).select_from(Routine).where(Routine.status == PlanStatus.PUBLISHED)) == 1
    assert db.scalar(select(func.count()).select_from(ExamSchedule).where(ExamSchedule.status == PlanStatus.PUBLISHED)) == 1
    sessions = db.scalars(select(AttendanceSession)).all()
    assert len(sessions) == out["attendance sessions"] > 100
    assert all(s.class_date < today for s in sessions)
    assert out["low-attendance alerts"] > 0

    student = db.scalar(select(User).where(User.email == "student@siu.edu.bd"))
    mine = {c.course_code: c for c in att.my_attendance(db, student).courses}
    assert mine["CSE-305"].percent == 75.0 and mine["CSE-305"].status == "warning"
    assert any(t.weak and t.topic == "Deadlock" for t in weak_topics(db, student).topics)
    assert count(db, QuizAttempt) == 4 and count(db, Material) >= 2

    answers = db.scalars(select(ChatLog).where(ChatLog.sender == ChatSender.ASSISTANT)).all()
    assert len(answers) == out["assistant questions"] >= 15
    assert {a.intent for a in answers} >= {"attendance", "exam_seat", "knowledge", "free_room", "invigilation"}
    assert not any((a.sources[-1] or {}).get("ai") for a in answers)  # never calls Claude
    ins = chat.insights(db)
    assert ins.questions >= 15 and ins.unanswered
    assert db.scalar(select(func.count()).select_from(Notification).where(Notification.is_read.is_(False))) > 0
