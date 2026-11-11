"""Admin: exam routine setup, checks, generation, comparison, editing, rooms, seat plans,
invigilator duties, publishing, documents and teachers' unavailable dates."""
from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.api.v1.admin.common import commit
from app.db.session import get_db
from app.models import ExamSchedule, Section, Semester, StudentProfile, TeacherUnavailableDate, User
from app.models.enums import ReviewStatus
from app.schemas.exam import (
    DutyPatch, ExamCheckOut, ExamConfigIn, ExamDetail, ExamEntryPatch, ExamGenerateIn, ExamRenameIn, ExamSetupOut,
    ExamSummary, RepairExamIn, SeatMapOut, UnavailableOut, UnavailableReview, UnavailableReviewed,
)
from app.services import exam_exports as docs
from app.services import exams as svc
from app.services.academic import current_semester
from app.services.audit import record
from app.services.errors import Conflict, NotFound
from app.services.notify import notify

router = APIRouter(tags=["admin: exam routine"])


def _semester(db: Session, semester_id: int | None) -> Semester:
    sem = db.get(Semester, semester_id) if semester_id else current_semester(db)
    if sem is None:
        raise NotFound("No semester selected, and no semester is marked as current.")
    return sem


@router.get("/exam-setup", response_model=ExamSetupOut)
def exam_setup(semester_id: int | None = None, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return svc.setup(db, _semester(db, semester_id))


@router.post("/exam-routines/check", response_model=ExamCheckOut)
def check(body: ExamConfigIn, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Dry run: what would be scheduled, and anything that makes a schedule impossible."""
    return svc.check(db, _semester(db, body.semester_id), body)


@router.post("/exam-routines/generate", response_model=list[ExamSummary])
def generate(body: ExamGenerateIn, request: Request, admin: User = Depends(require_admin),
             db: Session = Depends(get_db)):
    sem = _semester(db, body.semester_id)
    cfg = ExamConfigIn(**body.model_dump(exclude={"alternatives", "time_limit"}))
    made = svc.generate(db, sem, admin, cfg, alternatives=body.alternatives, time_limit=body.time_limit,
                        request=request)
    commit(db)
    return [svc.summary(db, svc.get_schedule(db, s.id)) for s in made]


@router.get("/exam-routines", response_model=list[ExamSummary])
def list_schedules(semester_id: int | None = None, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    sem = _semester(db, semester_id)
    rows = db.scalars(select(ExamSchedule).where(ExamSchedule.semester_id == sem.id)
                      .order_by(ExamSchedule.id.desc())).all()
    return [svc.summary(db, svc.get_schedule(db, r.id)) for r in rows]


@router.get("/exam-routines/{schedule_id}", response_model=ExamDetail)
def get_schedule(schedule_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return svc.detail(db, svc.get_schedule(db, schedule_id))


@router.patch("/exam-routines/{schedule_id}", response_model=ExamSummary)
def rename(schedule_id: int, body: ExamRenameIn, request: Request, admin: User = Depends(require_admin),
           db: Session = Depends(get_db)):
    s = svc.get_schedule(db, schedule_id)
    record(db, admin, "update", "exam_schedule", s.id, before={"label": s.title}, after={"label": body.title},
           request=request)
    s.title = body.title
    commit(db)
    return svc.summary(db, s)


@router.patch("/exam-routines/{schedule_id}/entries/{entry_id}", response_model=ExamDetail)
def move_entry(schedule_id: int, entry_id: int, body: ExamEntryPatch, request: Request,
               admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = svc.get_schedule(db, schedule_id)
    svc.move_entry(db, s, entry_id, slot_id=body.slot_id, is_locked=body.is_locked, actor=admin, request=request)
    commit(db)
    return svc.detail(db, svc.get_schedule(db, schedule_id))


@router.post("/exam-routines/{schedule_id}/repair", response_model=ExamDetail)
def repair(schedule_id: int, body: RepairExamIn, request: Request, admin: User = Depends(require_admin),
           db: Session = Depends(get_db)):
    svc.repair(db, svc.get_schedule(db, schedule_id), admin, time_limit=body.time_limit, request=request)
    commit(db)
    return svc.detail(db, svc.get_schedule(db, schedule_id))


@router.post("/exam-routines/{schedule_id}/reallocate", response_model=ExamDetail)
def reallocate(schedule_id: int, request: Request, admin: User = Depends(require_admin),
               db: Session = Depends(get_db)):
    svc.reallocate(db, svc.get_schedule(db, schedule_id), admin, request=request)
    commit(db)
    return svc.detail(db, svc.get_schedule(db, schedule_id))


@router.patch("/exam-routines/{schedule_id}/duties/{duty_id}", response_model=ExamDetail)
def set_duty(schedule_id: int, duty_id: int, body: DutyPatch, request: Request,
             admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    svc.set_duty(db, svc.get_schedule(db, schedule_id), duty_id, body.teacher_id, admin, request=request)
    commit(db)
    return svc.detail(db, svc.get_schedule(db, schedule_id))


@router.post("/exam-routines/{schedule_id}/approve", response_model=ExamSummary)
def approve(schedule_id: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = svc.get_schedule(db, schedule_id)
    svc.approve(db, s, admin, request=request)
    commit(db)
    return svc.summary(db, s)


@router.post("/exam-routines/{schedule_id}/publish", response_model=ExamSummary)
def publish(schedule_id: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = svc.get_schedule(db, schedule_id)
    svc.publish(db, s, admin, request=request)
    commit(db)
    return svc.summary(db, s)


@router.delete("/exam-routines/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_schedule(schedule_id: int, request: Request, admin: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
    svc.delete_schedule(db, svc.get_schedule(db, schedule_id), admin, request=request)
    commit(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/exam-routines/{schedule_id}/seats", response_model=SeatMapOut)
def seats(schedule_id: int, slot_id: int, room_id: int, _: User = Depends(require_admin),
          db: Session = Depends(get_db)):
    return svc.seat_map(db, svc.get_schedule(db, schedule_id), slot_id, room_id)


# --- Documents -----------------------------------------------------------------------------------------

@router.get("/exam-routines/{schedule_id}/routine.pdf", response_class=Response)
def routine_pdf(schedule_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return docs.routine_pdf(db, svc.get_schedule(db, schedule_id))


@router.get("/exam-routines/{schedule_id}/seat-plan.pdf", response_class=Response)
def seat_plan_pdf(schedule_id: int, slot_id: int | None = None, _: User = Depends(require_admin),
                  db: Session = Depends(get_db)):
    return docs.seat_plan_pdf(db, svc.get_schedule(db, schedule_id), slot_id)


@router.get("/exam-routines/{schedule_id}/duties.pdf", response_class=Response)
def duties_pdf(schedule_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return docs.roster_pdf(db, svc.get_schedule(db, schedule_id))


@router.get("/exam-routines/{schedule_id}/admit-cards.pdf", response_class=Response)
def admit_cards_pdf(schedule_id: int, section_id: int | None = Query(None), _: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
    s = svc.get_schedule(db, schedule_id)
    if not s.published_at:
        raise Conflict("Admit cards are issued when the schedule is published.")
    ids = None
    name = "all"
    if section_id:
        section = db.get(Section, section_id)
        if section is None:
            raise NotFound("Section not found.")
        ids = list(db.scalars(select(StudentProfile.user_id).where(StudentProfile.section_id == section_id)).all())
        # Retake students sitting this section's courses come with their own section.
        name = section.label
    return docs.admit_cards_pdf(db, s, ids, f"{s.title}-{name}")


# --- Unavailable dates ---------------------------------------------------------------------------------

@router.get("/unavailable-dates", response_model=list[UnavailableOut])
def list_unavailable(status_filter: ReviewStatus | None = Query(None, alias="status"),
                     _: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = select(TeacherUnavailableDate).order_by(TeacherUnavailableDate.day.desc())
    if status_filter:
        stmt = stmt.where(TeacherUnavailableDate.status == status_filter)
    return [svc.unavailable_out(db, r) for r in db.scalars(stmt.limit(200)).all()]


@router.patch("/unavailable-dates/{request_id}", response_model=UnavailableReviewed)
def review_unavailable(request_id: int, body: UnavailableReview, request: Request,
                       admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(TeacherUnavailableDate, request_id)
    if row is None:
        raise NotFound("Request not found.")
    if row.status != ReviewStatus.PENDING:
        raise Conflict("This request was already reviewed.")
    row.status = ReviewStatus(body.status)
    row.reviewed_by = admin.id
    db.flush()
    moved = unfilled = 0
    if row.status == ReviewStatus.APPROVED:
        moved, unfilled = svc.release_duties(db, row.teacher_id, row.day, admin)
    verdict = "approved" if row.status == ReviewStatus.APPROVED else "declined"
    extra = f" {moved} duty(ies) were handed to colleagues." if moved else ""
    notify(db, [row.teacher_id], "unavailable_date", f"Your leave request for {row.day:%d %b} was {verdict}",
           (row.reason or "") + extra, "/teacher/exam-duty")
    teacher = db.get(User, row.teacher_id)
    record(db, admin, body.status, "unavailable_date", row.id, request=request,
           after={"label": f"{teacher.full_name if teacher else row.teacher_id} {row.day}", "reassigned": moved,
                  "unfilled": unfilled})
    commit(db)
    if row.status == ReviewStatus.APPROVED:
        msg = (f"Approved. {moved} duty(ies) reassigned" + (f", {unfilled} left without an invigilator" if unfilled else "")
               + ".") if moved or unfilled else "Approved. No duties were affected."
    else:
        msg = "Declined."
    return UnavailableReviewed(request=svc.unavailable_out(db, row), reassigned=moved, unfilled=unfilled, message=msg)
