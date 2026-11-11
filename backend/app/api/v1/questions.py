"""Question bank (all roles), AI generator and extraction (teachers/admins), review (admins),
paper builder (teachers) and practice quizzes / weak topics (students)."""
from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.ai.client import ai_enabled, get_ai, model_name
from app.api.deps import get_current_user, require_admin, require_roles, require_student, require_teacher
from app.api.v1.admin.common import commit
from app.db.session import get_db
from app.models import User
from app.models.enums import RoleName
from app.pdf.paper_pdf import PaperDoc, PaperQuestion, render_paper
from app.schemas.admin import Page
from app.schemas.questions import (
    AIStatus, BulkReviewIn, BulkReviewOut, CourseChoice, DraftsOut, Facets, GenerateIn, PaperBuildIn, PaperOut,
    PaperSummary, QuestionIn, QuestionOut, QuestionPatch, QuizAttemptOut, QuizStartIn, QuizSubmitIn, QuizSummary,
    ReviewIn, SaveDraftsIn, SavedOut, SwapIn, WeakTopicsOut,
)
from app.services import papers as psvc
from app.services import questions as svc
from app.services import quiz as qsvc
from app.services.errors import ServiceError
from app.services.routine_exports import safe_filename

router = APIRouter(tags=["question bank"])
require_staff = require_roles(RoleName.ADMIN, RoleName.TEACHER)


# --- Bank: browse and search (every role, filtered by what they may see) --------------------------

@router.get("/ai/status", response_model=AIStatus)
def ai_status(_: User = Depends(get_current_user)):
    return AIStatus(enabled=ai_enabled(), model=model_name())


@router.get("/questions", response_model=Page[QuestionOut])
def search(course_id: int | None = None, exam_type: str | None = None, year: int | None = None,
           q_type: str | None = None, difficulty: str | None = None, topic: str | None = None,
           q: str | None = Query(None, max_length=200), status_filter: str | None = Query(None, alias="status"),
           mine: bool = False, bookmarked: bool = False, source: str | None = None,
           page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
           user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = svc.search_stmt(db, user, course_id=course_id, exam_type=exam_type, year=year, q_type=q_type,
                           difficulty=difficulty, topic=topic, query=q, status=status_filter, mine=mine,
                           bookmarked=bookmarked, source=source)
    return svc.page(db, stmt, user, page, page_size)


@router.get("/questions/facets", response_model=Facets)
def facets(course_id: int | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.facets(db, user, course_id)


@router.get("/questions/courses", response_model=list[CourseChoice])
def courses(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.course_choices(db, user)


@router.get("/questions/{question_id}", response_model=QuestionOut)
def get_one(question_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = svc.get_question(db, question_id, user)
    return svc.to_out(db, [q], user, with_similar=user.role_name != RoleName.STUDENT.value)[0]


@router.post("/questions/{question_id}/bookmark")
def bookmark(question_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    on = svc.toggle_bookmark(db, user, svc.get_question(db, question_id, user))
    commit(db)
    return {"bookmarked": on}


# --- Bank: write (teachers and admins) -----------------------------------------------------------

@router.post("/questions", response_model=QuestionOut, status_code=status.HTTP_201_CREATED)
def create(body: QuestionIn, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    q = svc.create(db, body, user, request=request)
    commit(db)
    return svc.to_out(db, [svc.get_question(db, q.id, user)], user)[0]


@router.patch("/questions/{question_id}", response_model=QuestionOut)
def update(question_id: int, body: QuestionPatch, request: Request, user: User = Depends(require_staff),
           db: Session = Depends(get_db)):
    q = svc.get_question(db, question_id, user)
    svc.update(db, q, body, user, request=request)
    commit(db)
    return svc.to_out(db, [svc.get_question(db, question_id, user)], user, with_similar=True)[0]


@router.delete("/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete(question_id: int, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    svc.delete(db, svc.get_question(db, question_id, user), user, request=request)
    commit(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/questions/ai/generate", response_model=DraftsOut)
def generate(body: GenerateIn, request: Request, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    out = svc.generate_drafts(db, body, user, get_ai(user.id), request=request)
    commit(db)  # audit entry
    return out


@router.post("/questions/ai/extract", response_model=DraftsOut)
async def extract(request: Request, course_id: int = Form(...), text: str | None = Form(None),
                  file: UploadFile | None = File(None), user: User = Depends(require_staff),
                  db: Session = Depends(get_db)):
    pdf = None
    if file is not None and file.filename:
        pdf = await file.read(svc.MAX_PDF_BYTES + 1)
    out = svc.extract_drafts(db, course_id, user, get_ai(user.id), text_in=(text or "").strip() or None, pdf=pdf,
                             request=request)
    commit(db)
    return out


@router.post("/questions/drafts", response_model=SavedOut, status_code=status.HTTP_201_CREATED)
def save_drafts(body: SaveDraftsIn, request: Request, user: User = Depends(require_staff),
                db: Session = Depends(get_db)):
    out = svc.save_drafts(db, body, user, request=request)
    commit(db)
    return out


# --- Review (admins) ---------------------------------------------------------------------------------

@router.post("/questions/review", response_model=BulkReviewOut)
def review_many(body: BulkReviewIn, request: Request, admin: User = Depends(require_admin),
                db: Session = Depends(get_db)):
    n = svc.review(db, body.ids, body.status, body.note, admin, request=request)
    commit(db)
    return BulkReviewOut(updated=n)


@router.post("/questions/{question_id}/review", response_model=QuestionOut)
def review_one(question_id: int, body: ReviewIn, request: Request, admin: User = Depends(require_admin),
               db: Session = Depends(get_db)):
    svc.review(db, [question_id], body.status, body.note, admin, request=request)
    commit(db)
    return svc.to_out(db, [svc.get_question(db, question_id, admin)], admin)[0]


# --- Paper builder (teachers) ---------------------------------------------------------------------------

@router.get("/teacher/papers", response_model=list[PaperSummary])
def list_papers(teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return psvc.list_papers(db, teacher)


@router.post("/teacher/papers", response_model=list[PaperOut], status_code=status.HTTP_201_CREATED)
def build_papers(body: PaperBuildIn, request: Request, teacher: User = Depends(require_teacher),
                 db: Session = Depends(get_db)):
    made = psvc.build(db, body, teacher, request=request)
    commit(db)
    return [psvc.paper_out(db, p, teacher) for p in made]


@router.get("/teacher/papers/{paper_id}", response_model=PaperOut)
def get_paper(paper_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return psvc.paper_out(db, psvc.get_paper(db, paper_id, teacher), teacher)


@router.delete("/teacher/papers/{paper_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_paper(paper_id: int, request: Request, teacher: User = Depends(require_teacher),
                 db: Session = Depends(get_db)):
    psvc.delete_paper(db, psvc.get_paper(db, paper_id, teacher), teacher, request=request)
    commit(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/teacher/papers/{paper_id}/candidates", response_model=list[QuestionOut])
def swap_candidates(paper_id: int, question_id: int, teacher: User = Depends(require_teacher),
                    db: Session = Depends(get_db)):
    paper = psvc.get_paper(db, paper_id, teacher)
    return svc.to_out(db, psvc.candidates(db, paper, question_id), teacher)


@router.post("/teacher/papers/{paper_id}/swap", response_model=PaperOut)
def swap(paper_id: int, body: SwapIn, request: Request, teacher: User = Depends(require_teacher),
         db: Session = Depends(get_db)):
    paper = psvc.get_paper(db, paper_id, teacher)
    psvc.swap(db, paper, body.question_id, body.with_question_id, teacher, request=request)
    commit(db)
    return psvc.paper_out(db, paper, teacher)


def _paper_pdf(db: Session, paper_id: int, teacher: User, key: bool) -> Response:
    paper = psvc.get_paper(db, paper_id, teacher)
    rows = psvc.items(db, paper)
    if not rows:
        raise ServiceError("This paper has no questions.", status_code=422)
    course = psvc.paper_course(db, rows)
    doc = PaperDoc(
        university="Sylhet International University", department=f"Department of {psvc.department_name(db, course)}",
        exam_title=paper.title, course=f"{course.code}: {course.title}" if course else "", set_label=paper.set_label,
        duration_min=paper.duration_min, total_marks=float(paper.total_marks or 0),
        questions=[PaperQuestion(number=it.position, q_type=q.q_type.value, body=q.body, options=q.options,
                                 marks=float(it.marks or 0), answer=q.answer, solution=q.solution) for it, q in rows])
    name = safe_filename(paper.title, f"set-{paper.set_label}", "answer-key" if key else "") + ".pdf"
    return Response(content=render_paper(doc, key=key), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/teacher/papers/{paper_id}/paper.pdf", response_class=Response)
def paper_pdf(paper_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return _paper_pdf(db, paper_id, teacher, key=False)


@router.get("/teacher/papers/{paper_id}/answer-key.pdf", response_class=Response)
def answer_key_pdf(paper_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return _paper_pdf(db, paper_id, teacher, key=True)


# --- Practice quizzes and weak topics (students) --------------------------------------------------------

@router.post("/student/quiz", response_model=QuizAttemptOut, status_code=status.HTTP_201_CREATED)
def start_quiz(body: QuizStartIn, student: User = Depends(require_student), db: Session = Depends(get_db)):
    attempt = qsvc.start(db, student, body)
    commit(db)
    return qsvc.attempt_out(db, attempt)


@router.get("/student/quiz", response_model=list[QuizSummary])
def quiz_history(student: User = Depends(require_student), db: Session = Depends(get_db)):
    return qsvc.history(db, student)


@router.get("/student/quiz/{attempt_id}", response_model=QuizAttemptOut)
def get_quiz(attempt_id: int, student: User = Depends(require_student), db: Session = Depends(get_db)):
    return qsvc.attempt_out(db, qsvc.get_attempt(db, student, attempt_id))


@router.post("/student/quiz/{attempt_id}/submit", response_model=QuizAttemptOut)
def submit_quiz(attempt_id: int, body: QuizSubmitIn, student: User = Depends(require_student),
                db: Session = Depends(get_db)):
    attempt = qsvc.get_attempt(db, student, attempt_id)
    qsvc.submit(db, student, attempt, body)
    commit(db)
    return qsvc.attempt_out(db, attempt)


@router.get("/student/weak-topics", response_model=WeakTopicsOut)
def weak_topics(student: User = Depends(require_student), db: Session = Depends(get_db)):
    return qsvc.weak_topics(db, student)
