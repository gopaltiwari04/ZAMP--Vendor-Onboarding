from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.security import TokenValidationError, decode_auth_jwt
from app.database import SessionLocal
from app.models import User


ACCESS_COOKIE_NAME = "vg_access_token"
REFRESH_COOKIE_NAME = "vg_refresh_token"


def get_session_factory(request: Request):
    return getattr(request.app.state, "db_factory", SessionLocal)


def get_db_session(request: Request):
    factory = get_session_factory(request)
    db = factory()
    try:
        yield db
    finally:
        db.close()


def _extract_token(request: Request, allow_query_token: bool = False) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    cookie_tok = request.cookies.get(ACCESS_COOKIE_NAME)
    if cookie_tok:
        return cookie_tok.strip()
    if allow_query_token:
        q_tok = request.query_params.get("token")
        if q_tok:
            return q_tok.strip()
    return None


def get_current_user(
    request: Request,
    db: Session = Depends(get_db_session),
) -> User:
    token = _extract_token(request, allow_query_token=True)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    try:
        payload = decode_auth_jwt(token, expected_type="access")
    except TokenValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    user = db.get(User, payload.get("sub"))
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or no longer exists.",
        )
    return user


def require_ops_user(user: User = Depends(get_current_user)) -> User:
    if user.role not in {"ops_admin", "compliance_reviewer"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Internal compliance or ops role required.",
        )
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "ops_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role ('ops_admin') required.",
        )
    return user
