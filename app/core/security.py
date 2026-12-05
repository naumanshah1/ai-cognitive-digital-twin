"""Security primitives for password hashing, verification, and signed token handling."""

import base64
import hashlib
import hmac
import json
import math
import secrets
import time
import uuid
from typing import Any, Dict, Optional

from app.core.config import get_settings


def _b64encode(data: bytes) -> str:
    """URL-safe base64 encoding without trailing padding."""
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _b64decode(data: str) -> bytes:
    """URL-safe base64 decoding with restored padding."""
    rem = len(data) % 4
    if rem > 0:
        data += "=" * (4 - rem)
    return base64.urlsafe_b64decode(data.encode("utf-8"))


# --- Password Hashing (OWASP PBKDF2-HMAC-SHA256) ---

DEFAULT_PBKDF2_ITERATIONS = 600_000
MIN_ACCEPTED_PBKDF2_ITERATIONS = 100_000
ITERATIONS = DEFAULT_PBKDF2_ITERATIONS


def hash_password(password: str, iterations: int = DEFAULT_PBKDF2_ITERATIONS) -> str:
    """Hashes a plaintext password using PBKDF2-HMAC-SHA256 with a unique random salt."""
    if not password:
        raise ValueError("Password cannot be empty")
    if iterations < MIN_ACCEPTED_PBKDF2_ITERATIONS:
        raise ValueError(f"PBKDF2 iterations must be at least {MIN_ACCEPTED_PBKDF2_ITERATIONS}")
    salt = secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return f"pbkdf2_sha256${iterations}${salt.hex()}${key.hex()}"


# Convenient alias
get_password_hash = hash_password


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plaintext password against a stored PBKDF2-HMAC-SHA256 hash in constant time."""
    if not plain_password or not hashed_password:
        return False
    try:
        parts = hashed_password.split("$")
        if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
            return False
        iterations = int(parts[1])
        if iterations < MIN_ACCEPTED_PBKDF2_ITERATIONS:
            return False
        salt = bytes.fromhex(parts[2])
        if len(salt) < 16:
            return False
        expected_key = bytes.fromhex(parts[3])

        candidate_key = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            salt,
            iterations,
        )
        return hmac.compare_digest(candidate_key, expected_key)
    except Exception:
        return False


def needs_rehash(hashed_password: Optional[str]) -> bool:
    """Return True if stored password hash uses weaker parameters than current policy."""
    if not hashed_password:
        return True
    try:
        parts = hashed_password.split("$")
        if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
            return True
        iterations = int(parts[1])
        return iterations < DEFAULT_PBKDF2_ITERATIONS
    except Exception:
        return True


# --- Signed JWT Token Handling (HS256) ---

DEFAULT_EXPIRATION_SECONDS = 86400  # 24 hours (aligned with Settings.auth_token_expire_hours)


def create_access_token(
    payload: Dict[str, Any],
    expires_delta: Optional[float] = None,
) -> str:
    """Generates a standard HS256-signed JWT token with iss/aud, unique jti, and configured expiry."""
    settings = get_settings()
    now = time.time()
    ttl_seconds = (
        expires_delta
        if expires_delta is not None
        else float(settings.auth_token_expire_hours * 3600)
    )
    if isinstance(ttl_seconds, bool) or not math.isfinite(float(ttl_seconds)):
        raise ValueError("Token expiration delta must be a finite numeric value")
    exp = now + float(ttl_seconds)

    header = {"alg": "HS256", "typ": "JWT"}
    token_claims = {
        **payload,
        "iss": payload.get("iss") or settings.jwt_issuer,
        "aud": payload.get("aud") or settings.jwt_audience,
        "jti": payload.get("jti") or uuid.uuid4().hex,
        "iat": int(now),
        "exp": int(exp),
    }

    header_b64 = _b64encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64encode(json.dumps(token_claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")

    secret = settings.api_auth_secret.encode("utf-8")
    sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
    sig_b64 = _b64encode(sig)

    return f"{header_b64}.{payload_b64}.{sig_b64}"


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Validates JWT header, HMAC-SHA256 signature, issuer/audience, claims, and finite expiration."""
    if not token or not isinstance(token, str):
        return None
    parts = token.strip().split(".")
    if len(parts) != 3:
        return None

    header_b64, payload_b64, sig_b64 = parts
    settings = get_settings()
    secret = settings.api_auth_secret.encode("utf-8")
    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    expected_sig = hmac.new(secret, signing_input, hashlib.sha256).digest()

    try:
        header = json.loads(_b64decode(header_b64).decode("utf-8"))
        if not isinstance(header, dict) or header.get("alg") != "HS256" or header.get("typ") != "JWT":
            return None

        actual_sig = _b64decode(sig_b64)
        if not hmac.compare_digest(actual_sig, expected_sig):
            return None

        claims = json.loads(_b64decode(payload_b64).decode("utf-8"))
        if not isinstance(claims, dict):
            return None

        if claims.get("iss") != settings.jwt_issuer:
            return None

        aud = claims.get("aud")
        aud_valid = (
            aud == settings.jwt_audience
            if isinstance(aud, str)
            else isinstance(aud, list) and settings.jwt_audience in aud
        )
        if not aud_valid:
            return None

        now = time.time()
        exp = claims.get("exp")
        if (
            exp is None
            or isinstance(exp, bool)
            or not isinstance(exp, (int, float))
            or not math.isfinite(float(exp))
            or now >= float(exp)
        ):
            return None

        nbf = claims.get("nbf")
        if nbf is not None:
            if (
                isinstance(nbf, bool)
                or not isinstance(nbf, (int, float))
                or not math.isfinite(float(nbf))
                or now < float(nbf)
            ):
                return None

        iat = claims.get("iat")
        if iat is not None:
            if (
                isinstance(iat, bool)
                or not isinstance(iat, (int, float))
                or not math.isfinite(float(iat))
            ):
                return None

        sub = claims.get("sub")
        jti = claims.get("jti")
        if not sub or not isinstance(sub, str) or not jti or not isinstance(jti, str):
            return None

        if "tv" in claims:
            tv = claims["tv"]
            if isinstance(tv, bool) or not isinstance(tv, int) or tv < 1:
                return None

        return claims
    except Exception:
        return None
