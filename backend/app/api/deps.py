"""Shared API dependencies: DB session, current user, role guards."""
from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import TokenError, decode_token
from app.db.session import get_db
from app.models import User
from app.models.enums import RoleName
from app.services.auth_service import load_user

_bearer = HTTPBearer(auto_error=False)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise _unauthorized("Not signed in.")
    try:
        payload = decode_token(creds.credentials, "access")
        user_id = int(payload["sub"])
    except (TokenError, ValueError) as exc:
        raise _unauthorized("Session expired. Please sign in again.") from exc
    user = load_user(db, user_id)
    if user is None:
        raise _unauthorized("Session expired. Please sign in again.")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="This account is disabled.")
    return user


def require_roles(*roles: RoleName) -> Callable[..., User]:
    """Dependency factory: `user = Depends(require_roles(RoleName.ADMIN))`."""
    allowed = {r.value for r in roles}

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role_name not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="You do not have access to this page.")
        return user

    return checker


require_admin = require_roles(RoleName.ADMIN)
require_teacher = require_roles(RoleName.TEACHER)
require_student = require_roles(RoleName.STUDENT)
