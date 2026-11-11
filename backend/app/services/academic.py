"""Small shared academic queries."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Semester


def current_semester(db: Session) -> Semester | None:
    return db.scalar(select(Semester).where(Semester.is_current.is_(True)).order_by(Semester.start_date.desc()))
