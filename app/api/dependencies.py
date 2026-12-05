"""FastAPI dependencies for authentication, authorization, rate limiting, and database access."""

import hashlib
import ipaddress
import math
import threading
import time
from typing import Dict, List, Optional, Set, Tuple
from fastapi import Depends, Header, HTTPException, Request, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.models.revoked_token import RevokedToken
from app.db.models.user import User
from app.db.session import get_db

# Security scheme for OpenAPI docs
security_bearer = HTTPBearer(auto_error=False)


class AuthenticatedPrincipal:
    """Represents an authenticated client or user identity."""

    def __init__(
        self,
        user_id: str,
        username: str,
        display_name: str,
        email: Optional[str] = None,
        role: str = "user",
        roles: Optional[List[str]] = None,
        authorized_scopes: Optional[Set[str]] = None,
    ):
        self.user_id = user_id
        self.username = username
        self.display_name = display_name
        self.email = email
        self.role = role
        self.roles = roles or ([role] if role else ["user"])
        if ("admin" in self.roles or self.role == "admin") and "user" not in self.roles:
            self.roles.append("user")
        self.authorized_scopes = authorized_scopes or {user_id}

    def has_role(self, role: str) -> bool:
        """Check if principal possesses specified role."""
        return role in self.roles or self.role == role

    def is_authorized_for_user(self, target_user_id: str) -> bool:
        """Verify whether this principal has explicit permission to access target_user_id."""
        if self.has_role("admin"):
            return True
        return target_user_id in self.authorized_scopes


class SimpleRateLimiter:
    """Thread-safe, per-process sliding window rate limiter for API endpoints.

    Single-process limitation: request timestamps live in local Python process memory.
    Multi-worker or multi-replica deployments must enforce shared distributed limits
    at an upstream reverse proxy or API gateway (or replace with a shared store).
    """

    def __init__(self, limit_per_minute: int = 60, window_seconds: float = 60.0):
        self.limit = limit_per_minute
        self._configured_limit = limit_per_minute
        self.window_seconds = window_seconds
        self.history: Dict[str, List[float]] = {}
        self._lock = threading.Lock()
        self._last_prune = time.time()

    def sync_limit(self, configured_limit: int) -> None:
        """Update limit when runtime configuration changes while keeping explicit overrides."""
        with self._lock:
            if configured_limit != self._configured_limit:
                self.limit = configured_limit
                self._configured_limit = configured_limit

    def _prune_stale_locked(self, cutoff: float, now: float) -> None:
        if now - self._last_prune < self.window_seconds and len(self.history) < 1000:
            return
        stale_keys = [
            key
            for key, timestamps in self.history.items()
            if not timestamps or timestamps[-1] <= cutoff
        ]
        for key in stale_keys:
            del self.history[key]
        self._last_prune = now

    def check(self, client_id: str) -> Tuple[bool, int]:
        """Check and record a request. Returns (allowed, retry_after_seconds)."""
        now = time.time()
        cutoff = now - self.window_seconds
        with self._lock:
            self._prune_stale_locked(cutoff, now)
            records = [ts for ts in self.history.get(client_id, []) if ts > cutoff]
            if len(records) >= self.limit:
                self.history[client_id] = records
                oldest = records[0] if records else now
                retry_after = max(1, int(math.ceil((oldest + self.window_seconds) - now)))
                return False, retry_after
            records.append(now)
            self.history[client_id] = records
            return True, 0

    def is_allowed(self, client_id: str) -> bool:
        """Boolean convenience wrapper for backwards compatibility."""
        allowed, _ = self.check(client_id)
        return allowed


_initial_settings = get_settings()
rate_limiter = SimpleRateLimiter(limit_per_minute=_initial_settings.api_rate_limit_per_minute)
login_rate_limiter = SimpleRateLimiter(limit_per_minute=_initial_settings.auth_login_rate_limit_per_minute)
register_rate_limiter = SimpleRateLimiter(limit_per_minute=_initial_settings.auth_register_rate_limit_per_minute)
password_change_rate_limiter = SimpleRateLimiter(
    limit_per_minute=_initial_settings.auth_password_change_rate_limit_per_minute
)
telemetry_ingest_rate_limiter = SimpleRateLimiter(
    limit_per_minute=_initial_settings.telemetry_ingest_rate_limit_per_minute
)


def _parse_trusted_proxy_networks(
    entries: List[str],
) -> List[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    networks: List[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for raw in entries:
        candidate = (raw or "").strip()
        if not candidate:
            continue
        try:
            networks.append(ipaddress.ip_network(candidate, strict=False))
        except ValueError:
            continue
    return networks


def _is_trusted_proxy(
    ip_str: str,
    trusted_networks: List[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> bool:
    if not ip_str or not trusted_networks:
        return False
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(addr in network for network in trusted_networks)


def get_rate_limit_client_id(request: Request) -> str:
    """Resolve client IP for rate limiting without trusting spoofed X-Forwarded-For headers."""
    settings = get_settings()
    direct_ip = request.client.host if request.client and request.client.host else "unknown_client"

    if not settings.trust_proxy_headers:
        return direct_ip

    trusted_networks = _parse_trusted_proxy_networks(settings.trusted_proxy_ips)
    if not trusted_networks or not _is_trusted_proxy(direct_ip, trusted_networks):
        return direct_ip

    forwarded_for = request.headers.get("X-Forwarded-For")
    if not forwarded_for:
        return direct_ip

    # Walk X-Forwarded-For right-to-left past trusted proxies so spoofed leftmost hops are ignored
    hops = [hop.strip() for hop in forwarded_for.split(",") if hop.strip()]
    for hop in reversed(hops):
        try:
            ipaddress.ip_address(hop)
        except ValueError:
            return direct_ip
        if not _is_trusted_proxy(hop, trusted_networks):
            return hop

    return direct_ip


def _enforce_rate_limit(
    limiter: SimpleRateLimiter,
    configured_limit: int,
    client_id: str,
    detail: str,
) -> None:
    limiter.sync_limit(configured_limit)
    allowed, retry_after = limiter.check(client_id)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers={"Retry-After": str(retry_after)},
        )


def check_rate_limit(request: Request) -> None:
    """Rate limit check dependency for agent execution endpoints."""
    settings = get_settings()
    _enforce_rate_limit(
        rate_limiter,
        settings.api_rate_limit_per_minute,
        get_rate_limit_client_id(request),
        "Rate limit exceeded. Too many requests. Please try again shortly.",
    )


def check_login_rate_limit(request: Request) -> None:
    """Rate limit check dependency for authentication login attempts."""
    settings = get_settings()
    _enforce_rate_limit(
        login_rate_limiter,
        settings.auth_login_rate_limit_per_minute,
        get_rate_limit_client_id(request),
        "Too many login attempts from this address. Please try again shortly.",
    )


def check_register_rate_limit(request: Request) -> None:
    """Rate limit check dependency for account registration."""
    settings = get_settings()
    _enforce_rate_limit(
        register_rate_limiter,
        settings.auth_register_rate_limit_per_minute,
        get_rate_limit_client_id(request),
        "Too many registration attempts. Please try again shortly.",
    )


def check_password_change_rate_limit(request: Request) -> None:
    """Rate limit check dependency for password changes."""
    settings = get_settings()
    _enforce_rate_limit(
        password_change_rate_limiter,
        settings.auth_password_change_rate_limit_per_minute,
        get_rate_limit_client_id(request),
        "Too many password change attempts. Please try again shortly.",
    )


def check_telemetry_ingest_rate_limit(request: Request) -> None:
    """Rate limit check dependency for authenticated telemetry ingestion."""
    settings = get_settings()
    _enforce_rate_limit(
        telemetry_ingest_rate_limiter,
        settings.telemetry_ingest_rate_limit_per_minute,
        get_rate_limit_client_id(request),
        "Too many telemetry ingestion requests. Please slow down and try again shortly.",
    )


def hash_api_key(key: str) -> str:
    """Deterministic hash for storing and comparing API keys."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def extract_bearer_or_api_key(
    auth_header: Optional[HTTPAuthorizationCredentials],
    x_api_key: Optional[str],
) -> Optional[str]:
    """Extract raw credential token from Bearer header or X-API-Key header."""
    if auth_header and auth_header.credentials:
        return auth_header.credentials.strip()
    if x_api_key:
        return x_api_key.strip()
    return None


def _principal_from_db_user(db_user: User) -> AuthenticatedPrincipal:
    user_role = db_user.role or "user"
    is_admin = user_role == "admin"
    return AuthenticatedPrincipal(
        user_id=db_user.id,
        username=db_user.username,
        display_name=db_user.display_name or db_user.username,
        email=db_user.email,
        role=user_role,
        roles=["admin", "user"] if is_admin else [user_role],
        authorized_scopes={"*"} if is_admin else {db_user.id},
    )


def _resolve_dev_token(token: str) -> Optional[AuthenticatedPrincipal]:
    """Resolve synthetic/dev tokens exclusively when dev_tokens_enabled is True."""
    if token in ("admin-secret-dev", "dev-admin-token"):
        return AuthenticatedPrincipal(
            user_id="admin_system",
            username="admin",
            display_name="System Administrator",
            email="admin@cognitivetwin.ai",
            role="admin",
            roles=["admin", "user"],
            authorized_scopes={"*"},
        )
    if token.startswith("user:"):
        uid = token.split("user:", 1)[1]
        if uid:
            return AuthenticatedPrincipal(
                user_id=uid,
                username=uid,
                display_name=f"Synthetic User ({uid})",
                role="user",
                roles=["user"],
                authorized_scopes={uid},
            )
    if token.startswith("dev-token-"):
        uid = token.split("dev-token-", 1)[1]
        if uid:
            return AuthenticatedPrincipal(
                user_id=uid,
                username=uid,
                display_name=f"Synthetic User ({uid})",
                role="user",
                roles=["user"],
                authorized_scopes={uid},
            )
    if token.startswith("dev-synthetic-"):
        suffix = token.split("dev-synthetic-", 1)[1]
        if suffix:
            uid = f"synthetic_user_{suffix}"
            return AuthenticatedPrincipal(
                user_id=uid,
                username=uid,
                display_name=f"Synthetic User {suffix}",
                role="user",
                roles=["user"],
                authorized_scopes={uid},
            )
    if token == "test_token_user_0":
        return AuthenticatedPrincipal(
            user_id="synthetic_user_00",
            username="synthetic_user_00",
            display_name="Synthetic User 00",
            role="user",
            roles=["user"],
            authorized_scopes={"synthetic_user_00"},
        )
    return None


def get_current_user(
    auth_header: Optional[HTTPAuthorizationCredentials] = Security(security_bearer),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
) -> AuthenticatedPrincipal:
    """Authenticates the principal via signed JWT Bearer token or database API key.

    Fails closed on revoked/expired JWTs, deleted/inactive accounts, and database errors.
    Development shortcuts are disabled unless APP_ENV is development/test AND ALLOW_DEV_TOKENS=true.
    """
    token = extract_bearer_or_api_key(auth_header, x_api_key)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided. Include 'Authorization: Bearer <token>' or 'X-API-Key'.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 1. Signed JWT token verification (must resolve to an existing, active DB account)
    if token.count(".") == 2:
        claims = decode_access_token(token)
        if not claims:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication token.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        user_id = claims.get("sub")
        jti = claims.get("jti")
        token_version = claims.get("tv")

        try:
            revoked = db.get(RevokedToken, jti)
            db_user = db.get(User, user_id)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service temporarily unavailable. Unable to verify account status.",
            )

        if revoked is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been revoked. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if db_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication credentials are no longer valid.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not db_user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Account is inactive or deactivated.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if (
            token_version is None
            or isinstance(token_version, bool)
            or not isinstance(token_version, int)
            or token_version != db_user.token_version
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been invalidated. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return _principal_from_db_user(db_user)

    # 2. Explicit development/test tokens ONLY when enabled in local development/test
    if settings.dev_tokens_enabled:
        dev_principal = _resolve_dev_token(token)
        if dev_principal is not None:
            return dev_principal

    # 3. Database-backed API key authentication (must belong to an active user)
    try:
        key_hash = hash_api_key(token)
        db_user = db.execute(
            select(User).where(User.api_key_hash == key_hash)
        ).scalar_one_or_none()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable. Unable to verify API key.",
        )

    if db_user is not None:
        if not db_user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Account is inactive or deactivated.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return _principal_from_db_user(db_user)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or unrecognized authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_admin(
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
) -> AuthenticatedPrincipal:
    """Dependency enforcing administrator-only access."""
    if not current_user.has_role("admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: Administrative privileges required to access this resource.",
        )
    return current_user
