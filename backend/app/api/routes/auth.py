import hmac
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import (
    client_ip,
    create_access_token,
    generate_refresh_token,
    global_login_limiter,
    hash_password,
    hash_refresh_token,
    login_rate_limiter,
    per_email_login_limiter,
    verify_password,
)
from app.db.session import get_db
from app.models.business import Business
from app.models.membership import Membership
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    MembershipSummary,
    MeResponse,
    PreferencesUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    RegistrationInfoResponse,
    TokenResponse,
    UserResponse,
)

router = APIRouter(tags=["auth"])

_GENERIC_LOGIN_ERROR = "Invalid email or password"


def _issue_token_pair(db: Session, user_id: uuid.UUID) -> tuple[str, str, RefreshToken]:
    settings = get_settings()
    access_token = create_access_token(user_id)
    raw_refresh = generate_refresh_token()
    refresh_row = RefreshToken(
        user_id=user_id,
        token_hash=hash_refresh_token(raw_refresh),
        expires_at=datetime.now(timezone.utc)
        + timedelta(days=settings.REFRESH_TOKEN_DAYS),
    )
    db.add(refresh_row)
    db.flush()
    return access_token, raw_refresh, refresh_row


@router.get("/auth/registration-info", response_model=RegistrationInfoResponse)
def registration_info() -> RegistrationInfoResponse:
    """Public, DB-free registration policy check."""
    return RegistrationInfoResponse(
        invite_required=get_settings().effective_registration_mode == "invite"
    )


@router.post(
    "/auth/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> User:
    settings = get_settings()
    if settings.effective_registration_mode == "invite":
        if global_login_limiter.is_blocked():
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed attempts. Please try again later.",
                headers={"Retry-After": str(global_login_limiter.retry_after_seconds())},
            )
        expected_code = settings.REGISTRATION_INVITE_CODE.strip()
        provided_code = (payload.invite_code or "").strip()
        if not expected_code or not provided_code or not hmac.compare_digest(
            provided_code.encode("utf-8"), expected_code.encode("utf-8")
        ):
            global_login_limiter.record_failure()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Registration is by invitation only",
            )

    existing = db.execute(
        select(User).where(func.lower(User.email) == payload.email)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        ) from exc
    db.refresh(user)
    return user


@router.post("/auth/login", response_model=TokenResponse)
def login(
    payload: LoginRequest, request: Request, db: Session = Depends(get_db)
) -> TokenResponse:
    ip = client_ip(request)
    if global_login_limiter.is_blocked():
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
            headers={"Retry-After": str(global_login_limiter.retry_after_seconds())},
        )
    if per_email_login_limiter.is_blocked(payload.email):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
            headers={
                "Retry-After": str(
                    per_email_login_limiter.retry_after_seconds(payload.email)
                )
            },
        )
    if login_rate_limiter.is_blocked(payload.email, ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
            headers={
                "Retry-After": str(
                    login_rate_limiter.retry_after_seconds(payload.email, ip)
                )
            },
        )

    user = db.execute(
        select(User).where(func.lower(User.email) == payload.email)
    ).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        login_rate_limiter.record_failure(payload.email, ip)
        per_email_login_limiter.record_failure(payload.email)
        global_login_limiter.record_failure()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_GENERIC_LOGIN_ERROR,
        )

    login_rate_limiter.reset(payload.email, ip)
    per_email_login_limiter.reset(payload.email)
    access_token, raw_refresh, _ = _issue_token_pair(db, user.id)
    db.commit()
    return TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        token_type="bearer",
    )


@router.post("/auth/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    settings = get_settings()
    token_hash = hash_refresh_token(payload.refresh_token)
    existing = db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    ).scalar_one_or_none()

    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    now = datetime.now(timezone.utc)
    if existing.revoked_at is not None:
        if (
            existing.replaced_by is not None
            and (now - existing.revoked_at).total_seconds()
            < settings.REFRESH_REUSE_GRACE_SECONDS
        ):
            access_token, new_raw_refresh, _ = _issue_token_pair(db, existing.user_id)
            db.commit()
            return TokenResponse(
                access_token=access_token,
                refresh_token=new_raw_refresh,
                token_type="bearer",
            )
        # Reuse detection: revoke all active refresh tokens for this user
        db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == existing.user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked",
        )

    if existing.expires_at <= now:
        existing.revoked_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired",
        )

    access_token, new_raw_refresh, new_row = _issue_token_pair(db, existing.user_id)
    existing.revoked_at = now
    existing.replaced_by = new_row.id
    db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=new_raw_refresh,
        token_type="bearer",
    )


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: RefreshRequest, db: Session = Depends(get_db)) -> Response:
    token_hash = hash_refresh_token(payload.refresh_token)
    existing = db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    ).scalar_one_or_none()
    if existing is not None and existing.revoked_at is None:
        existing.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/change-password", response_model=TokenResponse)
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TokenResponse:
    if global_login_limiter.is_blocked():
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Please try again later.",
            headers={"Retry-After": str(global_login_limiter.retry_after_seconds())},
        )
    if per_email_login_limiter.is_blocked(current_user.email):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Please try again later.",
            headers={
                "Retry-After": str(
                    per_email_login_limiter.retry_after_seconds(current_user.email)
                )
            },
        )

    if not verify_password(payload.current_password, current_user.password_hash):
        per_email_login_limiter.record_failure(current_user.email)
        global_login_limiter.record_failure()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid current password",
        )

    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="New password must be different from current password",
        )

    local_part = current_user.email.split("@")[0].lower()
    if len(local_part) >= 2 and local_part in payload.new_password.lower():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="New password must not contain your email",
        )

    per_email_login_limiter.reset(current_user.email)
    now = datetime.now(timezone.utc)
    current_user.password_hash = hash_password(payload.new_password)
    db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == current_user.id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    access_token, raw_refresh, _ = _issue_token_pair(db, current_user.id)
    db.commit()
    return TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        token_type="bearer",
    )


@router.get("/me", response_model=MeResponse)
def me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MeResponse:
    rows = db.execute(
        select(Business.id, Business.name, Membership.role)
        .join(Membership, Membership.business_id == Business.id)
        .where(Membership.user_id == current_user.id)
        .order_by(Business.created_at.asc())
    ).all()
    memberships = [
        MembershipSummary(
            business_id=row.id,
            business_name=row.name,
            role=row.role,
        )
        for row in rows
    ]
    return MeResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        digest_enabled=current_user.digest_enabled,
        created_at=current_user.created_at,
        memberships=memberships,
    )


@router.patch("/me/preferences", response_model=MeResponse)
def update_my_preferences(
    payload: PreferencesUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MeResponse:
    # Note: audit_log requires business_id (NOT NULL), so user-level preference updates skip audit_log.
    current_user.digest_enabled = payload.digest_enabled
    db.commit()
    db.refresh(current_user)
    return me(current_user=current_user, db=db)
