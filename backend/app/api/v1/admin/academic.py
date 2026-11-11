"""Departments, batches, sections, courses, rooms and semesters (admin CRUD)."""
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.v1.admin.crud import Resource, build_router, count_where
from app.models import (
    Batch, Course, CourseOffering, Department, ExamEntry, ExamRoom, ExamSchedule, InvigilatorDuty, Question, Room,
    Routine, RoutineEntry, Section, Semester, StudentProfile, TeacherProfile,
)
from app.models.enums import CourseType, RoomType
from app.schemas import admin as s
from app.services.errors import NotFound, ServiceError


def _count(db: Session, stmt) -> int:
    return db.scalar(stmt) or 0


def _need(db: Session, model, item_id: int | None, label: str) -> None:
    if item_id is not None and db.get(model, item_id) is None:
        raise NotFound(f"{label} not found.")


# --- Departments ----------------------------------------------------------------------

def dept_out(db: Session, d: Department) -> s.DepartmentOut:
    return s.DepartmentOut(
        id=d.id, code=d.code, name=d.name, name_bn=d.name_bn,
        batches=_count(db, select(func.count()).where(Batch.department_id == d.id)),
        courses=_count(db, select(func.count()).where(Course.department_id == d.id)),
        teachers=_count(db, select(func.count()).where(TeacherProfile.department_id == d.id)),
    )


departments = Resource(
    model=Department, path="departments", entity="department", label="Department",
    create=s.DepartmentIn, update=s.DepartmentPatch, out=s.DepartmentOut, serialize=dept_out,
    fields=["code", "name", "name_bn"], nullable={"name_bn"},
    unique=[(("code",), "A department with code {code} already exists.")],
    search=[Department.code, Department.name], order_by=[Department.code],
    in_use=[(count_where(Batch.department_id), "batches"), (count_where(Course.department_id), "courses"),
            (count_where(TeacherProfile.department_id), "teachers")],
)


# --- Batches & sections ---------------------------------------------------------------

def _section_students(db: Session, section_id: int) -> int:
    return _count(db, select(func.count()).where(StudentProfile.section_id == section_id))


def batch_out(db: Session, b: Batch) -> s.BatchOut:
    sections = [s.SectionBrief(id=x.id, name=x.name, students=_section_students(db, x.id)) for x in b.sections]
    return s.BatchOut(id=b.id, department_id=b.department_id, department_code=b.department.code, code=b.code,
                      intake_year=b.intake_year, sections=sections, students=sum(x.students for x in sections))


def batch_validate(db: Session, data: dict[str, Any], obj) -> None:
    _need(db, Department, data.get("department_id"), "Department")


def batch_after_save(db: Session, batch: Batch, extra: dict[str, Any], created: bool) -> None:
    if created:
        for name in dict.fromkeys(extra.get("sections") or []):  # de-duplicate, keep order
            db.add(Section(batch_id=batch.id, name=name))
        db.flush()


def batch_students(db: Session, b: Batch) -> int:
    return _count(db, select(func.count()).select_from(StudentProfile).join(Section)
                  .where(Section.batch_id == b.id))


def batch_offerings(db: Session, b: Batch) -> int:
    return _count(db, select(func.count()).select_from(CourseOffering).join(Section)
                  .where(Section.batch_id == b.id))


batches = Resource(
    model=Batch, path="batches", entity="batch", label="Batch",
    create=s.BatchIn, update=s.BatchPatch, out=s.BatchOut, serialize=batch_out,
    fields=["department_id", "code", "intake_year"], extra_fields={"sections"},
    unique=[(("code",), "A batch with code {code} already exists.")],
    search=[Batch.code], filters={"department_id": (Batch.department_id, int)},
    order_by=[Batch.code], validate=batch_validate, after_save=batch_after_save,
    in_use=[(batch_students, "students"), (batch_offerings, "course sections")],
)


def section_out(db: Session, x: Section) -> s.SectionOut:
    return s.SectionOut(id=x.id, batch_id=x.batch_id, batch_code=x.batch.code,
                        department_code=x.batch.department.code, name=x.name, label=x.label,
                        students=_section_students(db, x.id))


def section_validate(db: Session, data: dict[str, Any], obj) -> None:
    _need(db, Batch, data.get("batch_id"), "Batch")


sections = Resource(
    model=Section, path="sections", entity="section", label="Section",
    create=s.SectionIn, update=s.SectionPatch, out=s.SectionOut, serialize=section_out,
    fields=["batch_id", "name"],
    unique=[(("batch_id", "name"), "This batch already has a section {name}.")],
    filters={"batch_id": (Section.batch_id, int)}, order_by=[Section.batch_id, Section.name],
    validate=section_validate,
    in_use=[(count_where(StudentProfile.section_id), "students"),
            (count_where(CourseOffering.section_id), "course sections")],
)


# --- Courses --------------------------------------------------------------------------

def course_out(db: Session, c: Course) -> s.CourseOut:
    return s.CourseOut(
        id=c.id, department_id=c.department_id, department_code=c.department.code, code=c.code, title=c.title,
        credit=float(c.credit), course_type=c.course_type, weekly_classes=c.weekly_classes,
        lab_slot_span=c.lab_slot_span, is_core=c.is_core,
        offerings=_count(db, select(func.count()).where(CourseOffering.course_id == c.id)),
    )


def course_validate(db: Session, data: dict[str, Any], obj) -> None:
    _need(db, Department, data.get("department_id"), "Department")
    ctype = CourseType(data.get("course_type") or CourseType.THEORY)
    if ctype == CourseType.THEORY:
        data["lab_slot_span"] = 1  # theory classes are always one slot
    elif not 2 <= int(data.get("lab_slot_span") or 0) <= 3:
        raise ServiceError("A lab must run for 2 or 3 continuous slots.", status_code=422)


courses = Resource(
    model=Course, path="courses", entity="course", label="Course",
    create=s.CourseIn, update=s.CoursePatch, out=s.CourseOut, serialize=course_out,
    fields=["department_id", "code", "title", "credit", "course_type", "weekly_classes", "lab_slot_span", "is_core"],
    unique=[(("code",), "A course with code {code} already exists.")],
    search=[Course.code, Course.title],
    filters={"department_id": (Course.department_id, int), "course_type": (Course.course_type, str)},
    order_by=[Course.code], validate=course_validate,
    in_use=[(count_where(CourseOffering.course_id), "course sections"),
            (count_where(Question.course_id), "questions"), (count_where(ExamEntry.course_id), "exam entries")],
)


# --- Rooms ----------------------------------------------------------------------------

def room_out(db: Session, r: Room) -> s.RoomOut:
    dept = db.get(Department, r.department_id) if r.department_id else None
    return s.RoomOut(id=r.id, code=r.code, building=r.building, floor=r.floor, capacity=r.capacity,
                     exam_capacity=r.exam_capacity, room_type=r.room_type, department_id=r.department_id,
                     department_code=dept.code if dept else None, is_active=r.is_active)


def room_validate(db: Session, data: dict[str, Any], obj) -> None:
    _need(db, Department, data.get("department_id"), "Department")
    if (data.get("exam_capacity") or 0) > (data.get("capacity") or 0):
        raise ServiceError("Exam seats can't be more than the room capacity.", status_code=422)
    if RoomType(data.get("room_type") or RoomType.CLASSROOM) == RoomType.LAB and data.get("exam_capacity"):
        raise ServiceError("Labs aren't used for exams; set exam seats to 0.", status_code=422)


rooms = Resource(
    model=Room, path="rooms", entity="room", label="Room",
    create=s.RoomIn, update=s.RoomPatch, out=s.RoomOut, serialize=room_out,
    fields=["code", "building", "floor", "capacity", "exam_capacity", "room_type", "department_id", "is_active"],
    nullable={"department_id"},
    unique=[(("code",), "A room with code {code} already exists.")],
    search=[Room.code, Room.building],
    filters={"room_type": (Room.room_type, str), "department_id": (Room.department_id, int),
             "is_active": (Room.is_active, bool)},
    order_by=[Room.code], validate=room_validate,
    in_use=[(count_where(RoutineEntry.room_id), "class routine entries"),
            (count_where(ExamRoom.room_id), "exam room allocations"),
            (count_where(InvigilatorDuty.room_id), "invigilation duties")],
)


# --- Semesters ------------------------------------------------------------------------

def semester_out(db: Session, x: Semester) -> s.SemesterOut:
    return s.SemesterOut(id=x.id, name=x.name, start_date=x.start_date, end_date=x.end_date,
                         is_current=x.is_current,
                         offerings=_count(db, select(func.count()).where(CourseOffering.semester_id == x.id)))


def semester_validate(db: Session, data: dict[str, Any], obj) -> None:
    if data["end_date"] < data["start_date"]:
        raise ServiceError("The end date must be on or after the start date.", status_code=422)


def semester_after_save(db: Session, sem: Semester, extra: dict[str, Any], created: bool) -> None:
    if sem.is_current:  # only one current semester
        db.execute(update(Semester).where(Semester.id != sem.id).values(is_current=False))
        db.flush()


semesters = Resource(
    model=Semester, path="semesters", entity="semester", label="Semester",
    create=s.SemesterIn, update=s.SemesterPatch, out=s.SemesterOut, serialize=semester_out,
    fields=["name", "start_date", "end_date", "is_current"],
    unique=[(("name",), "A semester named {name} already exists.")],
    search=[Semester.name], order_by=[Semester.start_date.desc()],
    validate=semester_validate, after_save=semester_after_save,
    in_use=[(count_where(CourseOffering.semester_id), "course sections"),
            (count_where(Routine.semester_id), "class routines"),
            (count_where(ExamSchedule.semester_id), "exam schedules")],
)


router = APIRouter()
for resource in (departments, batches, sections, courses, rooms, semesters):
    router.include_router(build_router(resource))
