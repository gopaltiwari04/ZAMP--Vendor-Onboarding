from datetime import UTC, datetime, timedelta
import hashlib
import uuid
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
import jwt
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.config import settings
from app.models import OnboardingCase, ResubmissionToken, User, utcnow


_ph = PasswordHasher()
JWT_ALG = "HS256"


class TokenValidationError(ValueError):
    """Raised when a JWT or magic resubmission token is invalid, expired, or revoked."""


def hash_password(plain: str) -> str:
    return _ph.hash(plain)


def verify_password(plain: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, plain)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def _sha256_str(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def create_access_token(user: User) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_access_ttl_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=JWT_ALG)


def create_refresh_token(user: User) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user.id,
        "type": "refresh",
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=settings.jwt_refresh_ttl_days)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=JWT_ALG)


def decode_auth_jwt(token: str, expected_type: str = "access") -> dict:
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[JWT_ALG])
    except InvalidTokenError as exc:
        raise TokenValidationError(f"Invalid or expired token: {exc}") from exc
    if payload.get("type") != expected_type:
        raise TokenValidationError("Token type mismatch.")
    return payload


def create_portal_stream_token(case_id: str, run_id: str) -> str:
    now = datetime.now(UTC)
    payload = {
        "case_id": case_id,
        "run_id": run_id,
        "type": "portal_stream",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=30)).timestamp()),
    }
    return jwt.encode(payload, settings.resubmit_token_secret, algorithm=JWT_ALG)


def verify_portal_stream_token(token: str, expected_run_id: str) -> dict:
    try:
        payload = jwt.decode(token, settings.resubmit_token_secret, algorithms=[JWT_ALG])
    except InvalidTokenError as exc:
        raise TokenValidationError(f"Invalid or expired portal stream token: {exc}") from exc
    if payload.get("type") != "portal_stream" or payload.get("run_id") != expected_run_id:
        raise TokenValidationError("Portal stream token does not match requested run.")
    return payload


def mint_resubmission_token(
    db: Session,
    case_id: str,
    ttl_days: int | None = None,
) -> str:
    """Revoke prior unused tokens for `case_id` and mint a signed expiring magic resubmission token."""
    db.query(ResubmissionToken).filter(
        ResubmissionToken.case_id == case_id,
        ResubmissionToken.revoked.is_(False),
        ResubmissionToken.used_at.is_(None),
    ).update({"revoked": True})

    now = datetime.now(UTC)
    days = ttl_days if ttl_days is not None else settings.resubmit_token_ttl_days
    expires_at = now + timedelta(days=days)
    token_id = f"TOK-{uuid.uuid4().hex[:12].upper()}"

    raw_token = jwt.encode(
        {
            "jti": token_id,
            "case_id": case_id,
            "type": "resubmit_magic",
            "iat": int(now.timestamp()),
            "exp": int(expires_at.timestamp()),
        },
        settings.resubmit_token_secret,
        algorithm=JWT_ALG,
    )

    row = ResubmissionToken(
        token_id=token_id,
        case_id=case_id,
        token_hash=_sha256_str(raw_token),
        expires_at=expires_at,
        revoked=False,
    )
    db.add(row)
    db.commit()
    return raw_token


def get_or_mint_active_resubmission_token(db: Session, case_id: str) -> str:
    """Mint a fresh magic resubmission token for a Pending case (used during Stage 6 / reminders)."""
    return mint_resubmission_token(db, case_id)


def verify_resubmission_token(
    db: Session,
    raw_token: str,
) -> tuple[ResubmissionToken, OnboardingCase]:
    try:
        payload = jwt.decode(raw_token, settings.resubmit_token_secret, algorithms=[JWT_ALG])
    except InvalidTokenError as exc:
        raise TokenValidationError("Resubmission link is invalid or has expired.") from exc

    if payload.get("type") != "resubmit_magic":
        raise TokenValidationError("Invalid resubmission token type.")

    token_hash = _sha256_str(raw_token)
    row = (
        db.query(ResubmissionToken)
        .filter(ResubmissionToken.token_hash == token_hash)
        .first()
    )
    if not row:
        raise TokenValidationError("Resubmission link is not recognized.")
    if row.revoked:
        raise TokenValidationError("This resubmission link has been superseded or revoked.")
    if row.used_at is not None:
        raise TokenValidationError("This resubmission link has already been used.")

    exp = row.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=UTC)
    if exp <= utcnow():
        raise TokenValidationError("This resubmission link has expired.")

    case = db.get(OnboardingCase, row.case_id)
    if not case:
        raise TokenValidationError("Associated onboarding case no longer exists.")
    if case.status != "Pending":
        raise TokenValidationError(
            f"Case '{case.case_id}' is currently '{case.status}' and is no longer accepting resubmissions."
        )
    return row, case
