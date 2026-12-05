"""Idempotent local development/demo administrator provisioning script.

Creates or updates ONLY the dedicated local demo admin account
(``admin.demo@cognitivetwin.local``) and stores the generated strong random
credential in Git-ignored ``.env.demo.local`` with restricted permissions.

Safety guarantees:
- Refuses to execute in production environments.
- Never modifies or resets ``admin.presenter@cognitivetwin.local`` or any user accounts.
- Never prints credentials to stdout, stderr, or logs.
"""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import string
import subprocess
import sys
import uuid

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from dotenv import dotenv_values
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.db.models.user import User
from app.db.session import get_engine

DEMO_ADMIN_EMAIL = "admin.demo@cognitivetwin.local"
DEMO_ADMIN_USERNAME = "admin_demo"
DEMO_ADMIN_DISPLAY_NAME = "Demo Administrator"
ENV_DEMO_FILE = REPO_ROOT / ".env.demo.local"


def _generate_strong_password(length: int = 24) -> str:
    upper = string.ascii_uppercase
    lower = string.ascii_lowercase
    digits = string.digits
    symbols = "!@#$%^&*-_+="
    pool = upper + lower + digits + symbols
    chars = [
        secrets.choice(upper),
        secrets.choice(upper),
        secrets.choice(lower),
        secrets.choice(lower),
        secrets.choice(digits),
        secrets.choice(digits),
        secrets.choice(symbols),
        secrets.choice(symbols),
    ] + [secrets.choice(pool) for _ in range(max(8, length - 8))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _restrict_file_permissions(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    if os.name == "nt":
        username = os.environ.get("USERNAME") or os.getlogin()
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{username}:(R,W)"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def _write_demo_env(email: str, password: str) -> None:
    content = (
        "# Local development/demo administrator credentials (Git-ignored)\n"
        f"DEMO_ADMIN_EMAIL={email}\n"
        f"DEMO_ADMIN_PASSWORD={password}\n"
    )
    ENV_DEMO_FILE.write_text(content, encoding="utf-8")
    _restrict_file_permissions(ENV_DEMO_FILE)


def provision_demo_admin() -> str:
    settings = get_settings()
    env_name = str(
        getattr(settings, "app_env", None)
        or getattr(settings, "environment", None)
        or "development"
    ).strip().lower()
    if env_name in {"prod", "production"}:
        raise RuntimeError("Refusing to provision local demo admin in production environment.")

    existing_env = dotenv_values(ENV_DEMO_FILE) if ENV_DEMO_FILE.exists() else {}
    configured_pw = str(existing_env.get("DEMO_ADMIN_PASSWORD") or "").strip()

    with Session(get_engine()) as db:
        admin_user = db.scalar(select(User).where(User.email == DEMO_ADMIN_EMAIL))
        if admin_user and configured_pw and admin_user.hashed_password and verify_password(configured_pw, admin_user.hashed_password):
            admin_user.role = "admin"
            admin_user.is_active = True
            admin_user.failed_login_attempts = 0
            admin_user.locked_until = None
            db.commit()
            _restrict_file_permissions(ENV_DEMO_FILE)
            return "verified_existing"

        password = configured_pw if len(configured_pw) >= 16 else _generate_strong_password()
        pw_hash = hash_password(password)

        if admin_user is None:
            admin_user = User(
                id=f"usr_admin_demo_{uuid.uuid4().hex[:10]}",
                username=DEMO_ADMIN_USERNAME,
                email=DEMO_ADMIN_EMAIL,
                display_name=DEMO_ADMIN_DISPLAY_NAME,
                hashed_password=pw_hash,
                role="admin",
                is_active=True,
                token_version=1,
                failed_login_attempts=0,
            )
            db.add(admin_user)
            action = "created"
        else:
            admin_user.role = "admin"
            admin_user.is_active = True
            admin_user.hashed_password = pw_hash
            admin_user.failed_login_attempts = 0
            admin_user.locked_until = None
            action = "updated"

        db.commit()

    _write_demo_env(DEMO_ADMIN_EMAIL, password)
    return action


if __name__ == "__main__":
    result = provision_demo_admin()
    print(f"DEMO_ADMIN_STATUS: {result} ({DEMO_ADMIN_EMAIL}) -> credentials stored in .env.demo.local")
