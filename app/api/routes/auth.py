"""Authentication and account lifecycle endpoints."""

import math
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthenticatedPrincipal,
    check_login_rate_limit,
    check_password_change_rate_limit,
    check_register_rate_limit,
    extract_bearer_or_api_key,
    get_current_user,
    security_bearer,
)
from app.api.schemas.auth import AuthResponse, ChangePasswordRequest, LoginRequest, RegisterRequest
from app.api.schemas.users import UserProfile
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.db.models.revoked_token import RevokedToken
from app.db.models.user import User
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])

# Precomputed constant-time PBKDF2 dummy target for nonexistent/inactive accounts
_DUMMY_PASSWORD_HASH = hash_password("dummy-constant-time-calibration-secret-2026")


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize naive datetimes (e.g. from SQLite) to UTC-aware datetimes."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _revoke_token_if_jwt(db: Session, token: Optional[str], user_id: str) -> None:
    """Persist JWT ID (jti) in revoked_tokens table when a valid JWT is provided."""
    if not token or token.count(".") != 2:
        return
    claims = decode_access_token(token)
    if not claims:
        return
    jti = claims.get("jti")
    exp = claims.get("exp")
    if not jti or exp is None:
        return
    existing = db.get(RevokedToken, jti)
    if existing is None:
        db.add(
            RevokedToken(
                jti=jti,
                user_id=user_id,
                expires_at=datetime.fromtimestamp(float(exp), tz=timezone.utc),
            )
        )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(check_register_rate_limit)],
    summary="Register a new personal user account",
    description="Creates a new standard user account with secure password hashing. Always assigns standard 'user' role.",
)
def register(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
) -> AuthResponse:
    """Register a new user account with normalized identifiers and secure password hashing."""
    email_clean = payload.email.strip().lower()

    # 1. Case-insensitive duplicate email check (safe even with legacy case duplicates)
    existing_user = db.scalars(
        select(User).where(func.lower(User.email) == email_clean).limit(1)
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    # 2. Derive or validate unique normalized lowercase username
    if payload.username:
        clean_username = payload.username.strip().lower()
        existing_username = db.scalars(
            select(User).where(func.lower(User.username) == clean_username).limit(1)
        ).first()
        if existing_username:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username is already taken. Please choose another username.",
            )
        username = clean_username
    else:
        raw_local = re.sub(r"[^a-z0-9_.-]", "_", email_clean.split("@")[0]).strip("._-") or "user"
        base_username = raw_local[:32]
        unique_suffix = uuid.uuid4().hex[:6]
        username = f"{base_username}_{unique_suffix}"
    user_id = f"usr_{uuid.uuid4().hex[:12]}"

    # 3. Create user record
    new_user = User(
        id=user_id,
        username=username,
        email=email_clean,
        display_name=payload.name.strip(),
        hashed_password=hash_password(payload.password),
        role="user",
        is_active=True,
        token_version=1,
        failed_login_attempts=0,
    )

    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email or username already exists.",
        )

    # 4. Generate signed access token bound to user's token_version
    token = create_access_token({
        "sub": new_user.id,
        "username": new_user.username,
        "email": new_user.email,
        "role": new_user.role,
        "display_name": new_user.display_name,
        "tv": new_user.token_version,
    })

    user_profile = UserProfile(
        id=new_user.id,
        username=new_user.username,
        email=new_user.email,
        display_name=new_user.display_name,
        role=new_user.role,
        is_active=new_user.is_active,
        created_at=new_user.created_at,
        roles=[new_user.role],
        authorized_scopes=[new_user.id],
    )

    return AuthResponse(
        access_token=token,
        token=token,
        token_type="Bearer",
        expires_in_hours=settings.auth_token_expire_hours,
        user=user_profile,
    )


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(check_login_rate_limit)],
    summary="Authenticate with email and password",
    description="Validates credentials and returns a signed JWT access token for session authorization.",
)
def login(
    payload: LoginRequest,
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
) -> AuthResponse:
    """Authenticate user credentials with timing-consistent verification, atomic lockout, and rehash."""
    raw_identifier = (payload.raw_identifier or payload.email or "").strip()
    identifier = raw_identifier.lower()
    now = datetime.now(timezone.utc)

    # Case-insensitive lookup by email or username (safe if legacy duplicates exist)
    matches = list(
        db.scalars(
            select(User).where(
                or_(
                    func.lower(User.email) == identifier,
                    func.lower(User.username) == identifier,
                )
            )
        ).all()
    )

    if not matches:
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if len(matches) == 1:
        user = matches[0]
    else:
        # Legacy DB rows with case-variant duplicates: prefer exact-case match if unique,
        # otherwise fail safely with 409 instead of deleting/merging rows or crashing (500).
        exact_matches = [
            candidate
            for candidate in matches
            if candidate.email == raw_identifier or candidate.username == raw_identifier
        ]
        if len(exact_matches) == 1:
            user = exact_matches[0]
        else:
            verify_password(payload.password, _DUMMY_PASSWORD_HASH)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Multiple accounts match this identifier due to legacy case differences. "
                    "Please sign in using your exact email or contact support."
                ),
            )

    if not user.is_active or not user.hashed_password:
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Enforce active account lockout against brute-force attempts
    locked_until = _as_utc(user.locked_until)
    if locked_until and locked_until > now:
        retry_after = max(1, int(math.ceil((locked_until - now).total_seconds())))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Account temporarily locked. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    if not verify_password(payload.password, user.hashed_password):
        max_attempts = settings.auth_max_failed_login_attempts
        lock_expiry = now + timedelta(minutes=settings.auth_lockout_minutes)
        # Reset stale counter when an expired lockout window ended, and increment atomically
        next_attempts_expr = case(
            (
                and_(User.locked_until.is_not(None), User.locked_until <= now),
                1,
            ),
            else_=func.coalesce(User.failed_login_attempts, 0) + 1,
        )
        db.execute(
            update(User)
            .where(User.id == user.id)
            .values(
                failed_login_attempts=next_attempts_expr,
                locked_until=case(
                    (next_attempts_expr >= max_attempts, lock_expiry),
                    else_=None,
                ),
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Reset failed attempts on success and transparently upgrade legacy hashes
    dirty = False
    if user.failed_login_attempts or user.locked_until is not None:
        user.failed_login_attempts = 0
        user.locked_until = None
        dirty = True

    if needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(payload.password)
        user.updated_at = now
        dirty = True

    if dirty:
        db.commit()
        db.refresh(user)

    # Generate token bound to current token_version
    user_role = user.role or "user"
    is_admin = user_role == "admin"

    token = create_access_token({
        "sub": user.id,
        "username": user.username,
        "email": user.email,
        "role": user_role,
        "display_name": user.display_name,
        "tv": user.token_version,
    })

    roles_list = ["admin", "user"] if is_admin else [user_role]
    scopes_list = ["*"] if is_admin else [user.id]

    user_profile = UserProfile(
        id=user.id,
        username=user.username,
        email=user.email,
        display_name=user.display_name,
        role=user_role,
        is_active=user.is_active,
        created_at=user.created_at,
        roles=roles_list,
        authorized_scopes=scopes_list,
    )

    return AuthResponse(
        access_token=token,
        token=token,
        token_type="Bearer",
        expires_in_hours=settings.auth_token_expire_hours,
        user=user_profile,
    )


@router.get(
    "/me",
    response_model=UserProfile,
    summary="Get verified session profile",
    description="Returns profile information and verified role for the current authenticated principal.",
)
def get_current_session(
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
) -> UserProfile:
    """Retrieve verified profile of the authenticated session. Fails closed on DB errors."""
    now = datetime.now(timezone.utc)
    try:
        user_row = db.get(User, current_user.user_id)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable. Unable to load session profile.",
        )

    if user_row is not None:
        if not user_row.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Account is inactive or deactivated.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user_role = user_row.role or current_user.role
        return UserProfile(
            id=user_row.id,
            username=user_row.username,
            email=user_row.email or current_user.email,
            display_name=user_row.display_name or current_user.display_name,
            role=user_role,
            is_active=user_row.is_active,
            created_at=user_row.created_at,
            roles=current_user.roles,
            authorized_scopes=list(current_user.authorized_scopes),
        )

    if settings.dev_tokens_enabled:
        return UserProfile(
            id=current_user.user_id,
            username=current_user.username,
            email=current_user.email,
            display_name=current_user.display_name,
            role=current_user.role,
            is_active=True,
            created_at=now,
            roles=current_user.roles,
            authorized_scopes=list(current_user.authorized_scopes),
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="User account not found.",
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.post(
    "/logout",
    summary="Terminate session",
    description="Revokes the active JWT session token and confirms session termination.",
)
def logout(
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    auth_header: Optional[HTTPAuthorizationCredentials] = Security(security_bearer),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Revoke current JWT token so it can no longer be used."""
    token = extract_bearer_or_api_key(auth_header, x_api_key)
    _revoke_token_if_jwt(db, token, current_user.user_id)
    db.commit()
    return {"message": "Logged out successfully", "user_id": current_user.user_id}


@router.post(
    "/change-password",
    dependencies=[Depends(check_password_change_rate_limit)],
    summary="Change account password",
    description="Allows authenticated user to update their account password and invalidates existing sessions.",
)
def change_password(
    payload: ChangePasswordRequest,
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    auth_header: Optional[HTTPAuthorizationCredentials] = Security(security_bearer),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Secure password change invalidating all existing JWT sessions for the user."""
    user = db.get(User, current_user.user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found.",
        )

    if not user.hashed_password or not verify_password(payload.current_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from current password.",
        )

    now = datetime.now(timezone.utc)
    user.hashed_password = hash_password(payload.new_password)
    user.token_version = (user.token_version or 1) + 1
    user.failed_login_attempts = 0
    user.locked_until = None
    user.updated_at = now

    token = extract_bearer_or_api_key(auth_header, x_api_key)
    _revoke_token_if_jwt(db, token, user.id)
    db.commit()

    return {"message": "Password changed successfully. Existing sessions have been invalidated."}
