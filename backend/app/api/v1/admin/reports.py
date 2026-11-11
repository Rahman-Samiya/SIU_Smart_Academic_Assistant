"""Reports for the academic office: room use, teacher workload with exam duties, and attendance."""
from collections import Counter

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_admin
from app.db.session import get_db
from app.models import (
    AttendanceSession, CourseOffering, Department, Enrollment, ExamSchedule, ExamSlot, InvigilatorDuty, Room, Section,
    TeacherProfile, User,
)
from app.models.enums import CourseType, PlanStatus
from app.schemas.engagement import CourseAttendanceRow, ReportsOut, RoomUse, TeacherLoad
from app.services import attendance as att
from app.services import routines as rsvc
from app.services.academic import current_semester
from app.solver.class_routine import load_problem

router = APIRouter(tags=["admin: reports"])


@router.get("/reports", response_model=ReportsOut)
def reports(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    sem = current_semester(db)
    thr = att.threshold(db)
    if sem is None:
        return ReportsOut(semester=None, routine_name=None, exam_schedules=[], threshold=thr, rooms=[], teachers=[],
                          attendance=[], average_attendance=None, students_at_risk=0)

    # Rooms: share of the weekly class slots each room is booked in the published routine.
    routine = rsvc.published_routine(db, sem.id)
    rooms: list[RoomUse] = []
    if routine is not None:
        p = load_problem(db, sem.id)
        used = Counter()
        for e in routine.entries:
            used[e.room_id] += e.slot_span
        total = len(p.days) * len(p.slots)
        for r in db.scalars(select(Room).where(Room.is_active.is_(True))).all():
            rooms.append(RoomUse(room_id=r.id, code=r.code, building=r.building, room_type=r.room_type.value,
                                 capacity=r.capacity, used_slots=used[r.id], total_slots=total,
                                 percent=round(100 * used[r.id] / total, 1) if total else 0))
        rooms.sort(key=lambda r: (-r.percent, r.code))

    # Teachers: weekly load from their course sections, invigilation duties in published exam routines.
    offerings = db.scalars(select(CourseOffering).where(CourseOffering.semester_id == sem.id)
                           .options(joinedload(CourseOffering.course),
                                    joinedload(CourseOffering.section).joinedload(Section.batch),
                                    joinedload(CourseOffering.teacher).joinedload(TeacherProfile.user))).all()
    load, courses = Counter(), Counter()
    for o in offerings:
        if o.teacher_id:
            c = o.course
            load[o.teacher_id] += c.weekly_classes * (c.lab_slot_span if c.course_type == CourseType.LAB else 1)
            courses[o.teacher_id] += 1
    schedules = db.scalars(select(ExamSchedule).where(ExamSchedule.semester_id == sem.id,
                                                      ExamSchedule.status == PlanStatus.PUBLISHED)).all()
    duties = Counter(dict(db.execute(
        select(InvigilatorDuty.teacher_id, func.count()).join(ExamSlot, ExamSlot.id == InvigilatorDuty.exam_slot_id)
        .where(ExamSlot.schedule_id.in_([s.id for s in schedules])).group_by(InvigilatorDuty.teacher_id)).all()))
    taken = Counter(dict(db.execute(
        select(CourseOffering.teacher_id, func.count()).join(AttendanceSession,
                                                            AttendanceSession.offering_id == CourseOffering.id)
        .where(CourseOffering.semester_id == sem.id).group_by(CourseOffering.teacher_id)).all()))
    teachers = [TeacherLoad(teacher_id=tp.user_id, name=u.full_name, department=d.code, courses=courses[tp.user_id],
                            weekly_slots=load[tp.user_id], max_weekly_slots=tp.max_weekly_slots,
                            duties=duties[tp.user_id], attendance_sessions=taken[tp.user_id])
                for tp, u, d in db.execute(select(TeacherProfile, User, Department)
                                           .join(User, User.id == TeacherProfile.user_id)
                                           .join(Department, Department.id == TeacherProfile.department_id)
                                           .where(User.is_active.is_(True))).all()]
    teachers.sort(key=lambda t: (-t.weekly_slots, -t.duties, t.name))

    # Attendance by course section.
    t = att.tallies(db, [o.id for o in offerings])
    enrolled = dict(db.execute(select(Enrollment.offering_id, func.count())
                               .where(Enrollment.offering_id.in_([o.id for o in offerings]))
                               .group_by(Enrollment.offering_id)).all())
    rows = []
    attended = marked = 0
    risky: set[int] = set()
    for o in offerings:
        x = t.get(o.id, att.OfferingTally())
        attended += sum(s.attended for s in x.students.values())
        marked += sum(s.marked for s in x.students.values())
        risky |= {sid for sid, s in x.students.items()
                  if s.marked >= att.MIN_MARKED_FOR_ALERT and s.pct is not None and s.pct < thr}
        rows.append(CourseAttendanceRow(offering_id=o.id, course_code=o.course.code, section=o.section.label,
                                        teacher=o.teacher.user.full_name if o.teacher else None,
                                        students=enrolled.get(o.id, 0), sessions=x.sessions,
                                        average=att._average(x), at_risk=att.at_risk(x, thr)))
    rows.sort(key=lambda r: (r.average is None, r.average if r.average is not None else 0, r.course_code))
    return ReportsOut(semester=sem.name, routine_name=routine.name if routine else None,
                      exam_schedules=[s.title for s in schedules], threshold=thr, rooms=rooms, teachers=teachers,
                      attendance=rows, average_attendance=att.percent(attended, marked), students_at_risk=len(risky))
