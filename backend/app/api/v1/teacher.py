"""Teacher panel: dashboard, availability, routine (+PDF/iCal), class cancel/reschedule,
routine change requests."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_teacher
from app.api.v1.admin.common import commit
from app.db.session import get_db
from app.models import (
    CourseOffering, Enrollment, Routine, RoutineChangeRequest, RoutineEntry, Section, TeacherAvailability, TimeSlot,
    User,
)
from app.models.enums import AvailabilityStatus, CourseType, PlanStatus
from app.schemas.dashboard import TeacherCourse, TeacherDashboard
from app.schemas.routine import (
    AvailabilityCell, AvailabilityIn, AvailabilityOut, AvailabilitySaved, ChangeRequestIn, ChangeRequestOut,
    ExceptionIn, ExceptionOut, IssueOut, MyRoutine, RescheduleOption,
)
from app.services import routines as rsvc
from app.services.academic import current_semester
from app.services.audit import record
from app.services.errors import Conflict, NotFound, ServiceError
from app.services.notices import visible_notices
from app.services.notify import admin_ids, notify
from app.services.routine_exports import ics_response, pages_for, pdf_response, safe_filename
from app.solver.class_routine import load_problem

router = APIRouter(prefix="/teacher", tags=["teacher"])


def _sem(db: Session):
    sem = current_semester(db)
    if sem is None:
        raise NotFound("No semester is marked as current.")
    return sem


@router.get("/dashboard", response_model=TeacherDashboard)
def dashboard(user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    sem = current_semester(db)
    courses: list[TeacherCourse] = []
    if sem:
        enrolled = (
            select(Enrollment.offering_id, func.count().label("n")).group_by(Enrollment.offering_id).subquery()
        )
        rows = db.execute(
            select(CourseOffering, func.coalesce(enrolled.c.n, 0))
            .outerjoin(enrolled, enrolled.c.offering_id == CourseOffering.id)
            .where(CourseOffering.teacher_id == user.id, CourseOffering.semester_id == sem.id)
            .options(joinedload(CourseOffering.course),
                     joinedload(CourseOffering.section).joinedload(Section.batch))
        ).all()
        for o, n in rows:
            c = o.course
            slots = c.weekly_classes * (c.lab_slot_span if c.course_type == CourseType.LAB else 1)
            courses.append(TeacherCourse(
                offering_id=o.id, course_code=c.code, course_title=c.title, course_type=c.course_type.value,
                credit=float(c.credit), section=o.section.label, students=n, weekly_slots=slots,
            ))
        courses.sort(key=lambda x: (x.course_code, x.section))
    return TeacherDashboard(
        semester=sem.name if sem else None,
        courses=courses,
        total_weekly_slots=sum(c.weekly_slots for c in courses),
        max_weekly_slots=user.teacher_profile.max_weekly_slots,
        notices=visible_notices(db, user),
    )


# --- Availability ------------------------------------------------------------------------------------

@router.get("/availability", response_model=AvailabilityOut)
def get_availability(user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    sem = _sem(db)
    p = load_problem(db, sem.id)
    rows = db.scalars(select(TeacherAvailability).where(TeacherAvailability.teacher_id == user.id,
                                                        TeacherAvailability.semester_id == sem.id)).all()
    return AvailabilityOut(semester=sem.name, days=rsvc.days_out(db), slots=rsvc.slots_out(p),
                           cells=[AvailabilityCell(day=a.day_of_week, slot_id=a.time_slot_id, status=a.status)
                                  for a in rows])


@router.put("/availability", response_model=AvailabilitySaved)
def save_availability(body: AvailabilityIn, request: Request, user: User = Depends(require_teacher),
                      db: Session = Depends(get_db)):
    """Replace this semester's preferred/unavailable cells. If the published routine now
    clashes with them, a repaired draft is created automatically for the academic office."""
    sem = _sem(db)
    slot_ids = set(db.scalars(select(TimeSlot.id)).all())
    cells = {(c.day, c.slot_id): c.status for c in body.cells if c.status != AvailabilityStatus.AVAILABLE}
    if any(sid not in slot_ids for _, sid in cells):
        raise NotFound("Unknown time slot.")
    db.execute(delete(TeacherAvailability).where(TeacherAvailability.teacher_id == user.id,
                                                 TeacherAvailability.semester_id == sem.id))
    for (day, sid), st in cells.items():
        db.add(TeacherAvailability(teacher_id=user.id, semester_id=sem.id, day_of_week=day, time_slot_id=sid,
                                   status=st))
    db.flush()
    record(db, user, "update", "availability", user.id, request=request,
           after={"label": user.full_name,
                  "unavailable": sum(s == AvailabilityStatus.UNAVAILABLE for s in cells.values()),
                  "preferred": sum(s == AvailabilityStatus.PREFERRED for s in cells.values())})
    commit(db)

    clashes: list[IssueOut] = []
    repaired_id = None
    message = "Availability saved."
    published = rsvc.published_routine(db, sem.id)
    if published is not None:
        _, issues = rsvc.check(db, published)
        mine = rsvc.teacher_offering_ids(db, user.id, sem.id)
        clashes = [IssueOut(**i.as_dict()) for i in issues
                   if i.kind == "teacher_unavailable" and set(i.offering_ids) & mine]
        if clashes:
            try:
                new, moved = rsvc.repair(db, published, None, time_limit=8,
                                         reason=f"{user.full_name} changed availability")
                repaired_id = new.id
                notify(db, admin_ids(db), "routine_repair",
                       f"{user.full_name}'s new availability clashes with {len(clashes)} class(es)",
                       f"A repaired draft “{new.name}” moves {moved} class(es). Review and publish it.",
                       f"/admin/class-routine/{new.id}")
                message = (f"Saved. {len(clashes)} of your published classes clash with it; the academic office "
                           f"has a repaired routine to review.")
            except ServiceError as exc:
                notify(db, admin_ids(db), "routine_repair",
                       f"{user.full_name}'s new availability clashes with {len(clashes)} class(es)",
                       f"Automatic repair failed: {exc.message}", f"/admin/class-routine/{published.id}")
                message = (f"Saved. {len(clashes)} of your published classes clash with it; the academic office "
                           f"has been told.")
            commit(db)
    return AvailabilitySaved(saved=len(cells), clashes=clashes, repaired_routine_id=repaired_id, message=message)


# --- My routine --------------------------------------------------------------------------------------

def _my_routine(db: Session, user: User) -> tuple:
    sem = _sem(db)
    p = load_problem(db, sem.id)
    routine = rsvc.published_routine(db, sem.id)
    entries = rsvc.personal_entries(db, routine, p, rsvc.teacher_offering_ids(db, user.id, sem.id))
    return sem, p, routine, entries


@router.get("/routine", response_model=MyRoutine)
def my_routine(user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    sem, p, routine, entries = _my_routine(db, user)
    today = date.today()
    excs = rsvc.exceptions_for(db, {e.id for e in entries}, today - timedelta(days=1), today + timedelta(days=21),
                               p, routine) if routine else []
    return MyRoutine(semester=sem.name, routine_id=routine.id if routine else None,
                     routine_name=routine.name if routine else None,
                     published_at=routine.published_at if routine else None, days=rsvc.days_out(db),
                     slots=rsvc.slots_out(p), entries=entries, exceptions=excs, today=today)


@router.get("/routine.pdf", response_class=Response)
def my_routine_pdf(user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    sem, p, routine, entries = _my_routine(db, user)
    if routine is None:
        raise NotFound("The class routine isn't published yet.")
    pages = pages_for(entries, "teacher", key=user.id, semester=sem.name)
    pages[0].title = user.full_name
    return pdf_response(pages, rsvc.days_out(db), rsvc.slots_out(p), sem.name,
                        safe_filename("routine", sem.name, user.full_name) + ".pdf")


@router.get("/routine.ics", response_class=Response)
def my_routine_ics(user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    sem, p, routine, entries = _my_routine(db, user)
    if routine is None:
        raise NotFound("The class routine isn't published yet.")
    return ics_response(db, routine, entries, rsvc.slots_out(p), p, calendar_name=f"SIU classes · {sem.name}",
                        filename=safe_filename("siu-classes", sem.name) + ".ics")


def _own_entry(db: Session, user: User, entry_id: int) -> tuple[Routine, RoutineEntry]:
    entry = db.get(RoutineEntry, entry_id)
    if entry is None:
        raise NotFound("Class not found.")
    routine = db.get(Routine, entry.routine_id)
    offering = db.get(CourseOffering, entry.offering_id)
    if offering.teacher_id != user.id or routine.status != PlanStatus.PUBLISHED:
        raise NotFound("Class not found in your published routine.")
    return routine, entry


@router.get("/classes/{entry_id}/reschedule-options", response_model=list[RescheduleOption])
def reschedule_options(entry_id: int, on: date = Query(..., alias="date"), user: User = Depends(require_teacher),
                       db: Session = Depends(get_db)):
    routine, entry = _own_entry(db, user, entry_id)
    return rsvc.reschedule_options(db, routine, entry, on)


@router.post("/classes/{entry_id}/exceptions", response_model=ExceptionOut, status_code=status.HTTP_201_CREATED)
def cancel_or_move(entry_id: int, body: ExceptionIn, request: Request, user: User = Depends(require_teacher),
                   db: Session = Depends(get_db)):
    routine, entry = _own_entry(db, user, entry_id)
    x = rsvc.create_exception(db, routine, entry, body, user, request=request)
    commit(db)
    p = load_problem(db, routine.semester_id)
    return rsvc.exceptions_for(db, {entry.id}, x.class_date, x.class_date, p, rsvc.get_routine(db, routine.id))[0]


# --- Change requests ------------------------------------------------------------------------------------

@router.get("/change-requests", response_model=list[ChangeRequestOut])
def my_change_requests(user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    from app.api.v1.admin.routines import change_request_out
    rows = db.scalars(select(RoutineChangeRequest).where(RoutineChangeRequest.teacher_id == user.id)
                      .order_by(RoutineChangeRequest.created_at.desc())).all()
    return [change_request_out(db, cr) for cr in rows]


@router.post("/change-requests", response_model=ChangeRequestOut, status_code=status.HTTP_201_CREATED)
def request_change(body: ChangeRequestIn, request: Request, user: User = Depends(require_teacher),
                   db: Session = Depends(get_db)):
    from app.api.v1.admin.routines import change_request_out
    _own_entry(db, user, body.routine_entry_id)
    if body.requested_slot_id and db.get(TimeSlot, body.requested_slot_id) is None:
        raise NotFound("Time slot not found.")
    if db.scalar(select(RoutineChangeRequest.id).where(
            RoutineChangeRequest.teacher_id == user.id, RoutineChangeRequest.routine_entry_id == body.routine_entry_id,
            RoutineChangeRequest.status == "pending")):
        raise Conflict("You already have a pending request for this class.")
    cr = RoutineChangeRequest(teacher_id=user.id, routine_entry_id=body.routine_entry_id,
                              requested_day=body.requested_day, requested_slot_id=body.requested_slot_id,
                              reason=body.reason)
    db.add(cr)
    db.flush()
    out = change_request_out(db, cr)
    notify(db, admin_ids(db), "change_request", f"{user.full_name} asked to move a class", out.class_text,
           "/admin/change-requests")
    record(db, user, "create", "change_request", cr.id, after={"label": out.class_text, "reason": body.reason},
           request=request)
    commit(db)
    return out
