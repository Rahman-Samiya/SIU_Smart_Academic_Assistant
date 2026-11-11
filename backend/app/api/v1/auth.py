"""Auth endpoints: login, refresh (rotating cookie), logout, current user."""
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.rate_limit import login_by_account, login_by_ip
from app.db.session import get_db
from app.models import User
from app.schemas.auth import LoginRequest, MeOut, TokenResponse
from app.services import auth_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "siu_refresh"
COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        REFRESH_COOKIE, token,
        max_age=s.refresh_token_days * 86400,
        httponly=True,  # not readable from JavaScript
        secure=s.is_production,  # local http://localhost needs secure=False
        samesite="strict",
        path=COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    for limiter, key in ((login_by_ip, ip), (login_by_account, f"{ip}|{body.email.strip().lower()}")):
        allowed, retry_after = limiter.hit(key)
        if not allowed:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many sign-in attempts. Try again in {retry_after // 60 + 1} minutes.",
                headers={"Retry-After": str(retry_after)},
            )
    try:
        result, refresh = auth_service.login(db, body.email, body.password)
    except AuthError as exc:
        raise HTTPException(exc.status_code, detail=exc.message) from exc
    _set_refresh_cookie(response, refresh)
    return result


@router.post("/refresh", response_model=TokenResponse, responses={401: {"description": "No valid session"}})
def refresh(response: Response, db: Session = Depends(get_db),
            siu_refresh: str | None = Cookie(default=None)):
    """Swap the refresh cookie for a new access token (and a new refresh cookie)."""
    try:
        result, new_refresh = auth_service.rotate(db, siu_refresh)
    except AuthError as exc:
        # Return (not raise) so the cookie deletion is kept on the error response.
        error = JSONResponse({"detail": exc.message}, status_code=exc.status_code)
        _clear_refresh_cookie(error)
        return error
    _set_refresh_cookie(response, new_refresh)
    return result


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def logout(db: Session = Depends(get_db), siu_refresh: str | None = Cookie(default=None)):
    auth_service.logout(db, siu_refresh)
    result = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(result)
    return result


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user)):
    return auth_service.to_me(user)
