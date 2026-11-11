"""In-app notifications. Email copies are sent later by the background jobs (services/email.py)."""
from collections.abc import Iterable

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.models import Enrollment, Notification, Role, User
from app.models.enums import RoleName


def notify(db: Session, user_ids: Iterable[int], kind: str, title: str, body: str | None = None,
           link: str | None = None) -> int:
    ids = sorted(set(user_ids))
    if ids:
        db.execute(insert(Notification), [
            {"user_id": uid, "kind": kind, "title": title[:200], "body": body, "link": link, "is_read": False}
            for uid in ids
        ])
    return len(ids)


def admin_ids(db: Session) -> list[int]:
    return list(db.scalars(select(User.id).join(Role).where(Role.name == RoleName.ADMIN.value,
                                                            User.is_active.is_(True))).all())


def role_ids(db: Session, role: RoleName) -> list[int]:
    return list(db.scalars(select(User.id).join(Role).where(Role.name == role.value, User.is_active.is_(True))).all())


def enrolled_student_ids(db: Session, offering_id: int) -> list[int]:
    return list(db.scalars(select(Enrollment.student_id).where(Enrollment.offering_id == offering_id)).all())
