"""Login, refresh-token rotation and logout."""
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.security import TokenError, create_token, decode_token, verify_password
from app.db.base import utcnow
from app.models import Batch, RefreshToken, Section, StudentProfile, TeacherProfile, User
from app.schemas.auth import MeOut, StudentInfo, TeacherInfo, TokenResponse


REUSE_GRACE = timedelta(seconds=30)


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_user(db: Session, user_id: int) -> User | None:
    return db.scalar(
        select(User)
        .where(User.id == user_id)
        .options(
            joinedload(User.teacher_profile).joinedload(TeacherProfile.department),
            joinedload(User.student_profile)
            .joinedload(StudentProfile.section)
            .joinedload(Section.batch)
            .joinedload(Batch.department),
        )
    )


def to_me(user: User) -> MeOut:
    me = MeOut(id=user.id, email=user.email, full_name=user.full_name, full_name_bn=user.full_name_bn,
               role=user.role_name)
    if tp := user.teacher_profile:
        me.teacher = TeacherInfo(employee_code=tp.employee_code, designation=tp.designation,
                                 department_code=tp.department.code, department_name=tp.department.name)
    if sp := user.student_profile:
        batch = sp.section.batch
        me.student = StudentInfo(student_no=sp.student_no, roll_no=sp.roll_no, section=sp.section.name,
                                 batch=batch.code, department_code=batch.department.code,
                                 department_name=batch.department.name, is_irregular=sp.is_irregular)
    return me


def _issue(db: Session, user: User) -> tuple[TokenResponse, str]:
    """Create an access token + a stored refresh token. Returns (response body, refresh token)."""
    access, _, _ = create_token(user.id, "access", role=user.role_name)
    refresh, jti, expires = create_token(user.id, "refresh")
    db.add(RefreshToken(user_id=user.id, jti=jti, expires_at=expires))
    body = TokenResponse(access_token=access, expires_in=get_settings().access_token_minutes * 60, user=to_me(user))
    return body, refresh


def login(db: Session, email: str, password: str) -> tuple[TokenResponse, str]:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    # verify_password runs bcrypt even when the user is missing (same timing).
    if not verify_password(password, user.password_hash if user else None) or user is None:
        raise AuthError("Email or password is incorrect.")
    if not user.is_active:
        raise AuthError("This account is disabled. Contact the academic office.", status_code=403)
    user = load_user(db, user.id)
    user.last_login_at = utcnow()
    body, refresh = _issue(db, user)
    db.commit()
    return body, refresh


def rotate(db: Session, refresh_token: str | None) -> tuple[TokenResponse, str]:
    if not refresh_token:
        raise AuthError("Not signed in.")
    try:
        payload = decode_token(refresh_token, "refresh")
    except TokenError as exc:
        raise AuthError("Session expired. Please sign in again.") from exc

    row = db.scalar(select(RefreshToken).where(RefreshToken.jti == payload.get("jti")))
    if row is None:
        raise AuthError("Session expired. Please sign in again.")
    if row.revoked_at is not None:
        # Two tabs refreshing at the same moment both send the same cookie; the
        # loser lands here within seconds and simply retries with the new cookie.
        # A used token coming back later is likely stolen: sign out everywhere.
        if utcnow() - row.revoked_at > REUSE_GRACE:
            revoke_all(db, row.user_id)
            db.commit()
        raise AuthError("Session expired. Please sign in again.")
    if row.expires_at <= utcnow():
        raise AuthError("Session expired. Please sign in again.")

    user = load_user(db, row.user_id)
    if user is None or not user.is_active:
        raise AuthError("Session expired. Please sign in again.")
    row.revoked_at = utcnow()
    body, new_refresh = _issue(db, user)
    db.commit()
    return body, new_refresh


def logout(db: Session, refresh_token: str | None) -> None:
    if not refresh_token:
        return
    try:
        payload = decode_token(refresh_token, "refresh")
    except TokenError:
        return
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.jti == payload.get("jti"), RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    db.commit()


def revoke_all(db: Session, user_id: int) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
