import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    ACCESS_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    get_current_user,
    get_db_session,
)
from app.auth.security import (
    TokenValidationError,
    create_access_token,
    create_refresh_token,
    decode_auth_jwt,
    hash_password,
    verify_password,
)
from app.config import settings
from app.models import User, utcnow
from app.rate_limit import limiter
from app.schemas import AuthResponse, LoginRequest, SignupRequest, UserOut


router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    samesite = "none" if settings.is_production else "lax"
    secure = settings.is_production
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        samesite=samesite,
        secure=secure,
        max_age=settings.jwt_access_ttl_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        samesite=samesite,
        secure=secure,
        max_age=settings.jwt_refresh_ttl_days * 86400,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    samesite = "none" if settings.is_production else "lax"
    secure = settings.is_production
    response.delete_cookie(ACCESS_COOKIE_NAME, path="/", samesite=samesite, secure=secure)
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/", samesite=samesite, secure=secure)


def _user_out(u: User) -> UserOut:
    return UserOut(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        organization_name=u.organization_name,
        role=u.role,
        is_active=u.is_active,
        created_at=u.created_at,
        last_login_at=u.last_login_at,
    )


@router.post("/signup", response_model=AuthResponse, status_code=201)
@limiter.limit("10/minute")
def signup(
    request: Request,
    payload: SignupRequest,
    response: Response,
    db: Session = Depends(get_db_session),
):
    email_norm = payload.email.strip().lower()
    if db.query(User).filter(User.email == email_norm).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        id=f"USR-{uuid.uuid4().hex[:10].upper()}",
        email=email_norm,
        full_name=payload.full_name.strip(),
        organization_name=payload.organization_name.strip() or "Procurement Operations",
        password_hash=hash_password(payload.password),
        role="compliance_reviewer",
        is_active=True,
        last_login_at=utcnow(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    access = create_access_token(user)
    refresh = create_refresh_token(user)
    _set_auth_cookies(response, access, refresh)
    return AuthResponse(user=_user_out(user), access_token=access)


@router.post("/login", response_model=AuthResponse)
@limiter.limit("15/minute")
def login(
    request: Request,
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db_session),
):
    email_norm = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email_norm).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled.",
        )

    user.last_login_at = utcnow()
    db.commit()
    db.refresh(user)

    access = create_access_token(user)
    refresh = create_refresh_token(user)
    _set_auth_cookies(response, access, refresh)
    return AuthResponse(user=_user_out(user), access_token=access)


@router.post("/refresh", response_model=AuthResponse)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
):
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(status_code=401, detail="Refresh cookie missing.")
    try:
        payload = decode_auth_jwt(raw_refresh, expected_type="refresh")
    except TokenValidationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    user = db.get(User, payload.get("sub"))
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User unavailable.")

    access = create_access_token(user)
    new_refresh = create_refresh_token(user)
    _set_auth_cookies(response, access, new_refresh)
    return AuthResponse(user=_user_out(user), access_token=access)


@router.post("/logout")
def logout(response: Response):
    _clear_auth_cookies(response)
    return {"status": "logged_out"}


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
    return _user_out(user)


@router.post("/demo-login", response_model=AuthResponse)
@limiter.limit("20/minute")
def demo_login(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
):
    if not settings.enable_demo_login:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo reviewer login is disabled in this environment.",
        )
    admin = (
        db.query(User)
        .filter(User.role == "ops_admin", User.is_active.is_(True))
        .order_by(User.created_at.asc())
        .first()
    )
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No seeded ops_admin account available.",
        )

    admin.last_login_at = utcnow()
    db.commit()
    db.refresh(admin)

    access = create_access_token(admin)
    refresh = create_refresh_token(admin)
    _set_auth_cookies(response, access, refresh)
    return AuthResponse(user=_user_out(admin), access_token=access)
