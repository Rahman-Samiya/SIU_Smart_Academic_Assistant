"""Admin: class routine setup, generation, comparison, editing, repair, publishing, exports
and teachers' change requests."""
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.api.v1.admin.common import commit
from app.db.session import get_db
from app.models import (
    CourseOffering, Routine, RoutineChangeRequest, RoutineEntry, Semester, SystemSetting, TimeSlot, User,
)
from app.models.enums import ReviewStatus
from app.schemas.routine import (
    ChangeRequestOut, ChangeRequestReview, EntryPatch, GenerateIn, IssueOut, RenameIn, RepairIn, RoutineDetail,
    RoutineSetup, RoutineSummary, SlotsIn, WorkingDaysIn,
)
from app.services import routines as svc
from app.services.academic import current_semester
from app.services.audit import record
from app.services.errors import Conflict, NotFound
from app.services.notify import notify
from app.services.routine_exports import pages_for, pdf_response, safe_filename
from app.solver.class_routine import load_problem, precheck
from app.solver.class_routine.problem import DAY_NAMES, WEEK_ORDER

router = APIRouter(tags=["admin: class routine"])


def _semester(db: Session, semester_id: int | None) -> Semester:
    sem = db.get(Semester, semester_id) if semester_id else current_semester(db)
    if sem is None:
        raise NotFound("No semester selected, and no semester is marked as current.")
    return sem


# --- Setup: days, slots, readiness -------------------------------------------------------------------

@router.get("/routine-setup", response_model=RoutineSetup)
def routine_setup(semester_id: int | None = None, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    sem = _semester(db, semester_id)
    p = load_problem(db, sem.id)
    rooms: dict[str, int] = {}
    for r in p.rooms:
        rooms[r.room_type] = rooms.get(r.room_type, 0) + 1
    return RoutineSetup(
        semester_id=sem.id, semester=sem.name, days=svc.days_out(db), slots=svc.slots_out(p),
        offerings=len(p.offerings), unassigned=sum(o.teacher_id is None for o in p.offerings),
        meetings=sum(o.sessions for o in p.offerings), rooms=rooms,
        issues=[IssueOut(**i.as_dict()) for i in precheck(p)],
    )


@router.put("/routine-setup/days", response_model=RoutineSetup)
def set_working_days(body: WorkingDaysIn, request: Request, admin: User = Depends(require_admin),
                     db: Session = Depends(get_db)):
    off = [d for d in WEEK_ORDER if d not in set(body.working_days)]
    row = db.get(SystemSetting, "weekly_off_days")
    before = list(row.setting_value) if row and row.setting_value else []
    if row is None:
        db.add(SystemSetting(setting_key="weekly_off_days", setting_value=off))
    else:
        row.setting_value = off
    record(db, admin, "update", "settings", None, request=request,
           before={"label": "weekly off-days", "off_days": [DAY_NAMES[d] for d in before]},
           after={"label": "weekly off-days", "off_days": [DAY_NAMES[d] for d in off]})
    commit(db)
    return routine_setup(None, admin, db)


@router.put("/time-slots", response_model=RoutineSetup)
def set_time_slots(body: SlotsIn, request: Request, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    """Replace the class time slots (kept in time order). Slots used by a routine can be
    re-timed but not removed."""
    existing = db.scalars(select(TimeSlot).order_by(TimeSlot.sort_order)).all()
    before = [f"{s.start_time:%H:%M}-{s.end_time:%H:%M}" for s in existing]
    for extra in existing[len(body.slots):]:
        if db.scalar(select(func.count()).where(RoutineEntry.start_slot_id == extra.id)):
            raise Conflict(f"{extra.label} is used by a routine. Delete those routines first, or keep the slot.")
    # Move sort orders out of the way first (unique constraint), then rewrite in order.
    for i, s in enumerate(existing):
        s.sort_order = 200 + i
    db.flush()
    for i, new in enumerate(body.slots):
        if i < len(existing):
            s = existing[i]
            s.label, s.start_time, s.end_time, s.sort_order = new.label, new.start, new.end, i + 1
        else:
            db.add(TimeSlot(label=new.label, start_time=new.start, end_time=new.end, sort_order=i + 1))
    for extra in existing[len(body.slots):]:
        db.delete(extra)
    record(db, admin, "update", "time_slots", None, request=request, before={"label": "class slots", "slots": before},
           after={"label": "class slots", "slots": [f"{s.start:%H:%M}-{s.end:%H:%M}" for s in body.slots]})
    commit(db)
    return routine_setup(None, admin, db)


# --- Routines ----------------------------------------------------------------------------------------

@router.get("/routines", response_model=list[RoutineSummary])
def list_routines(semester_id: int | None = None, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    sem = _semester(db, semester_id)
    rows = db.scalars(select(Routine).where(Routine.semester_id == sem.id).order_by(Routine.id.desc())).all()
    p = load_problem(db, sem.id)
    return [svc.summary(db, r, svc.check(db, r, p)[1]) for r in rows]


@router.post("/routines/generate", response_model=list[RoutineSummary])
def generate(body: GenerateIn, request: Request, admin: User = Depends(require_admin),
             db: Session = Depends(get_db)):
    sem = _semester(db, body.semester_id)
    created = svc.generate(db, sem, admin, alternatives=body.alternatives, time_limit=body.time_limit,
                           request=request)
    commit(db)
    p = load_problem(db, sem.id)
    return [svc.summary(db, svc.get_routine(db, r.id), svc.check(db, svc.get_routine(db, r.id), p)[1]) for r in created]


@router.get("/routines/{routine_id}", response_model=RoutineDetail)
def get_routine(routine_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return svc.detail(db, svc.get_routine(db, routine_id))


@router.patch("/routines/{routine_id}", response_model=RoutineSummary)
def rename(routine_id: int, body: RenameIn, request: Request, admin: User = Depends(require_admin),
           db: Session = Depends(get_db)):
    r = svc.get_routine(db, routine_id)
    record(db, admin, "update", "routine", r.id, before={"label": r.name}, after={"label": body.name}, request=request)
    r.name = body.name
    commit(db)
    return svc.summary(db, r)


@router.patch("/routines/{routine_id}/entries/{entry_id}", response_model=RoutineDetail)
def move_entry(routine_id: int, entry_id: int, body: EntryPatch, request: Request,
               admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    r = svc.get_routine(db, routine_id)
    svc.edit_entry(db, r, entry_id, day=body.day, start_slot_id=body.start_slot_id, room_id=body.room_id,
                   is_locked=body.is_locked, actor=admin, request=request)
    commit(db)
    return svc.detail(db, svc.get_routine(db, routine_id))


@router.post("/routines/{routine_id}/repair", response_model=RoutineSummary)
def repair(routine_id: int, body: RepairIn, request: Request, admin: User = Depends(require_admin),
           db: Session = Depends(get_db)):
    new, _moved = svc.repair(db, svc.get_routine(db, routine_id), admin, time_limit=body.time_limit,
                             reason="Repaired by the academic office", request=request)
    commit(db)
    return svc.summary(db, svc.get_routine(db, new.id))


@router.post("/routines/{routine_id}/duplicate", response_model=RoutineSummary)
def duplicate(routine_id: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    copy = svc.duplicate(db, svc.get_routine(db, routine_id), admin, request=request)
    commit(db)
    return svc.summary(db, svc.get_routine(db, copy.id))


@router.post("/routines/{routine_id}/approve", response_model=RoutineSummary)
def approve(routine_id: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    r = svc.get_routine(db, routine_id)
    svc.approve(db, r, admin, request=request)
    commit(db)
    return svc.summary(db, r)


@router.post("/routines/{routine_id}/publish", response_model=RoutineSummary)
def publish(routine_id: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    r = svc.get_routine(db, routine_id)
    svc.publish(db, r, admin, request=request)
    commit(db)
    return svc.summary(db, r)


@router.delete("/routines/{routine_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_routine(routine_id: int, request: Request, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    svc.delete(db, svc.get_routine(db, routine_id), admin, request=request)
    commit(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/routines/{routine_id}/pdf", response_class=Response)
def routine_pdf(routine_id: int, view: Literal["section", "teacher", "room"] = "section",
                key: int | None = Query(None, description="One section/teacher/room id; all when empty"),
                _: User = Depends(require_admin), db: Session = Depends(get_db)):
    r = svc.get_routine(db, routine_id)
    d = svc.detail(db, r)
    sem = db.get(Semester, r.semester_id)
    conflict_ids = {eid for i in d.issues if i.severity == "error" for eid in i.entry_ids}
    pages = pages_for(d.entries, view, key=key, semester=sem.name, conflict_ids=conflict_ids)
    name = safe_filename("routine", sem.name, r.variant, view, pages[0].title if key else "all") + ".pdf"
    return pdf_response(pages, d.days, d.slots, sem.name, name)


# --- Change requests ------------------------------------------------------------------------------------

def change_request_out(db: Session, cr: RoutineChangeRequest) -> ChangeRequestOut:
    teacher = db.get(User, cr.teacher_id)
    class_text = requested = None
    entry = db.get(RoutineEntry, cr.routine_entry_id) if cr.routine_entry_id else None
    if entry is not None:
        o = db.get(CourseOffering, entry.offering_id)
        slot = db.get(TimeSlot, entry.start_slot_id)
        class_text = f"{o.course.code} · {o.section.label} · {DAY_NAMES[entry.day_of_week]} {slot.start_time:%H:%M}"
    if cr.requested_day is not None or cr.requested_slot_id:
        slot = db.get(TimeSlot, cr.requested_slot_id) if cr.requested_slot_id else None
        requested = " ".join(x for x in [DAY_NAMES.get(cr.requested_day) if cr.requested_day is not None else None,
                                         f"{slot.start_time:%H:%M}" if slot else None] if x)
    return ChangeRequestOut(id=cr.id, teacher_id=cr.teacher_id, teacher_name=teacher.full_name if teacher else "?",
                            routine_entry_id=cr.routine_entry_id, class_text=class_text, requested_text=requested,
                            reason=cr.reason, status=cr.status, review_note=cr.review_note, created_at=cr.created_at)


@router.get("/change-requests", response_model=list[ChangeRequestOut])
def list_change_requests(status_filter: ReviewStatus | None = Query(None, alias="status"),
                         _: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = select(RoutineChangeRequest).order_by(RoutineChangeRequest.created_at.desc())
    if status_filter:
        stmt = stmt.where(RoutineChangeRequest.status == status_filter)
    return [change_request_out(db, cr) for cr in db.scalars(stmt.limit(200)).all()]


@router.patch("/change-requests/{request_id}", response_model=ChangeRequestOut)
def review_change_request(request_id: int, body: ChangeRequestReview, request: Request,
                          admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    cr = db.get(RoutineChangeRequest, request_id)
    if cr is None:
        raise NotFound("Change request not found.")
    if cr.status != ReviewStatus.PENDING:
        raise Conflict("This request was already reviewed.")
    cr.status = ReviewStatus(body.status)
    cr.review_note = body.review_note
    cr.reviewed_by = admin.id
    out = change_request_out(db, cr)
    verdict = "approved" if body.status == "approved" else "declined"
    notify(db, [cr.teacher_id], "change_request", f"Your routine change request was {verdict}",
           body.review_note or out.class_text, "/teacher/change-requests")
    record(db, admin, body.status, "change_request", cr.id, request=request,
           after={"label": out.class_text, "note": body.review_note})
    commit(db)
    return change_request_out(db, cr)

