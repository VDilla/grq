"""Authentication, Argon2id password hashing, optional password login, session management, and P2 TOTP."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from briefly_backend.db import transaction
from briefly_backend.errors import BackendError, PasswordRequired, SessionExpired

_IDLE_TIMEOUT = timedelta(minutes=10)
_ABSOLUTE_TIMEOUT = timedelta(days=7)
_MAX_FAILED = 5
_LOCKOUT_DURATION = timedelta(minutes=15)

DEFAULT_SETTINGS = {
    "two_step": False,
    "require_password": False,
    "lock": True,
    "remind": True,
    "plan": True,
    "ann": True,
    "review": True,
    "dark": False,
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    try:
        from argon2 import PasswordHasher

        return PasswordHasher().hash(password)
    except ImportError:
        salt = os.urandom(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
        return f"pbkdf2_sha256${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    if not stored_hash:
        return False
    if stored_hash.startswith("pbkdf2_sha256$"):
        _, salt_hex, dk_hex = stored_hash.split("$", 2)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 200_000)
        return hmac.compare_digest(dk.hex(), dk_hex)
    try:
        from argon2 import PasswordHasher

        return PasswordHasher().verify(stored_hash, password)
    except Exception:
        return False


class AuthService:
    def __init__(self, pool: Any, default_quota_mb: float = 50.0):
        self.pool = pool
        self.default_quota_mb = default_quota_mb

    def sign_up(self, email: str, password: str = "", name: str = "", course: str = "") -> tuple[str, str]:
        em = normalize_email(email)
        if not em or "@" not in em or "." not in em.split("@")[-1]:
            raise BackendError("Please enter a valid email address.")
        pw = password or ""
        req_pw = bool(pw)
        if req_pw and len(pw) < 8:
            raise BackendError("Use at least 8 characters for your password.")

        clean_name = (name or "").strip() or "Student"
        clean_course = (course or "").strip()
        uid = str(uuid.uuid4())
        pw_hash = hash_password(pw) if req_pw else None
        settings = {**DEFAULT_SETTINGS, "require_password": req_pw}
        token = secrets.token_urlsafe(32)
        t_hash = hash_token(token)
        now = _now()

        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM users WHERE email = %s", (em,))
                if cur.fetchone():
                    raise BackendError("An account with this email already exists.")
                cur.execute(
                    """
                    INSERT INTO users (id, email, password_hash, require_password, name, course, settings, quota_mb)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                    """,
                    (uid, em, pw_hash, req_pw, clean_name, clean_course, json.dumps(settings), self.default_quota_mb),
                )
                cur.execute(
                    """
                    INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (t_hash, uid, now, now, now + _ABSOLUTE_TIMEOUT),
                )
        return uid, token

    def sign_in(self, email: str, password: str = "", totp_code: Optional[str] = None) -> tuple[str, str]:
        em = normalize_email(email)
        if not em:
            raise BackendError("Please enter your email address.")
        now = _now()

        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, password_hash, require_password, failed_attempts, locked_until, totp_enabled, totp_secret
                    FROM users WHERE email = %s
                    """,
                    (em,),
                )
                row = cur.fetchone()
                if not row:
                    raise BackendError("No account found for that email. Use Create account to sign up.")

                uid, pw_hash, req_pw, failed, locked_until, totp_enabled, totp_secret = row
                if locked_until and locked_until > now:
                    raise BackendError("Too many failed attempts. Please wait 15 minutes and try again.")

                if req_pw:
                    if not password:
                        raise PasswordRequired("Enter your password to sign in.")
                    if not verify_password(password, pw_hash):
                        new_failed = (failed or 0) + 1
                        new_lock = (now + _LOCKOUT_DURATION) if new_failed >= _MAX_FAILED else None
                        cur.execute(
                            "UPDATE users SET failed_attempts = %s, locked_until = %s WHERE id = %s",
                            (new_failed, new_lock, uid),
                        )
                        raise BackendError("Incorrect email or password.")

                if totp_enabled and totp_secret:
                    import pyotp

                    if not totp_code or not pyotp.TOTP(totp_secret).verify(totp_code.strip(), valid_window=1):
                        raise BackendError("Please enter a valid two-step verification code.")

                token = secrets.token_urlsafe(32)
                t_hash = hash_token(token)
                cur.execute(
                    "UPDATE users SET failed_attempts = 0, locked_until = NULL WHERE id = %s",
                    (uid,),
                )
                cur.execute(
                    """
                    INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (t_hash, str(uid), now, now, now + _ABSOLUTE_TIMEOUT),
                )
        return str(uid), token

    def validate_session(self, token: Optional[str]) -> str:
        if not token:
            raise SessionExpired("Please sign in to continue.")
        t_hash = hash_token(token)
        now = _now()

        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT s.user_id, s.last_seen_at, s.expires_at, u.settings
                    FROM sessions s
                    JOIN users u ON u.id = s.user_id
                    WHERE s.token_hash = %s
                    """,
                    (t_hash,),
                )
                row = cur.fetchone()
                if not row:
                    raise SessionExpired("Your session has ended. Please sign in again.")

                uid, last_seen, expires_at, settings = row
                if expires_at <= now:
                    cur.execute("DELETE FROM sessions WHERE token_hash = %s", (t_hash,))
                    raise SessionExpired("Your session has expired. Please sign in again.")

                lock_enabled = bool((settings or {}).get("lock", True))
                if lock_enabled and (now - last_seen) > _IDLE_TIMEOUT:
                    cur.execute("DELETE FROM sessions WHERE token_hash = %s", (t_hash,))
                    raise SessionExpired("Locked after 10 minutes of inactivity. Please sign in again.")

                cur.execute("UPDATE sessions SET last_seen_at = %s WHERE token_hash = %s", (now, t_hash))
                return str(uid)

    def sign_out(self, token: Optional[str]) -> None:
        if not token:
            return
        t_hash = hash_token(token)
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM sessions WHERE token_hash = %s", (t_hash,))

    def get_profile(self, user_id: str) -> dict:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT name, course, settings, require_password FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                if not row:
                    raise SessionExpired("Account not found.")
                merged_settings = {**DEFAULT_SETTINGS, **(row[2] or {}), "require_password": bool(row[3])}
                return {"name": row[0], "course": row[1], "settings": merged_settings}

    def save_profile(self, user_id: str, name: str, course: str) -> dict:
        clean_name = (name or "").strip() or "Student"
        clean_course = (course or "").strip()
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET name = %s, course = %s, updated_at = now() WHERE id = %s",
                    (clean_name, clean_course, user_id),
                )
        return self.get_profile(user_id)

    def save_settings(self, user_id: str, updates: dict) -> dict:
        allowed = set(DEFAULT_SETTINGS.keys()) - {"require_password"}
        clean = {k: bool(v) for k, v in (updates or {}).items() if k in allowed}
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT settings FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                if not row:
                    raise SessionExpired("Account not found.")
                merged = {**DEFAULT_SETTINGS, **(row[0] or {}), **clean}
                cur.execute(
                    "UPDATE users SET settings = %s::jsonb, updated_at = now() WHERE id = %s",
                    (json.dumps(merged), user_id),
                )
        return self.get_profile(user_id)

    def set_password_enabled(self, user_id: str, enabled: bool, new_password: str = "") -> dict:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT settings FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                if not row:
                    raise SessionExpired("Account not found.")
                merged = {**DEFAULT_SETTINGS, **(row[0] or {}), "require_password": bool(enabled)}
                if enabled:
                    if len(new_password or "") < 8:
                        raise BackendError("Use at least 8 characters to turn on password sign-in.")
                    cur.execute(
                        """
                        UPDATE users
                        SET password_hash = %s, require_password = TRUE, settings = %s::jsonb, updated_at = now()
                        WHERE id = %s
                        """,
                        (hash_password(new_password), json.dumps(merged), user_id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE users
                        SET require_password = FALSE, settings = %s::jsonb, updated_at = now()
                        WHERE id = %s
                        """,
                        (json.dumps(merged), user_id),
                    )
        return self.get_profile(user_id)

    def change_password(self, user_id: str, old: str, new: str) -> None:
        if len(new or "") < 8:
            raise BackendError("Use at least 8 characters for the new password.")
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT password_hash, require_password FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                if not row:
                    raise SessionExpired("Account not found.")
                pw_hash, req_pw = row
                if req_pw and pw_hash:
                    if not old or not verify_password(old, pw_hash):
                        raise BackendError("Your current password is incorrect.")
                cur.execute(
                    "UPDATE users SET password_hash = %s, require_password = TRUE, updated_at = now() WHERE id = %s",
                    (hash_password(new), user_id),
                )

    def delete_account(self, user_id: str) -> None:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE id = %s", (user_id,))

    def setup_totp(self, user_id: str) -> dict:
        import pyotp

        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT email FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                if not row:
                    raise SessionExpired("Account not found.")
                secret = pyotp.random_base32()
                uri = pyotp.TOTP(secret).provisioning_uri(name=row[0], issuer_name="Briefly")
                cur.execute("UPDATE users SET totp_secret = %s WHERE id = %s", (secret, user_id))
        return {"secret": secret, "otpauth_uri": uri}

    def verify_totp(self, user_id: str, code: str) -> bool:
        import pyotp

        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT totp_secret FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                if not row or not row[0]:
                    raise BackendError("Two-step setup has not been started.")
                ok = pyotp.TOTP(row[0]).verify((code or "").strip(), valid_window=1)
                if not ok:
                    raise BackendError("Invalid verification code.")
                cur.execute("UPDATE users SET totp_enabled = TRUE WHERE id = %s", (user_id,))
        return True

    def disable_totp(self, user_id: str, password: str) -> None:
        with transaction(self.pool) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT password_hash, require_password FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                if not row:
                    raise SessionExpired("Account not found.")
                if row[1] and not verify_password(password, row[0]):
                    raise BackendError("Incorrect password.")
                cur.execute(
                    "UPDATE users SET totp_enabled = FALSE, totp_secret = NULL WHERE id = %s",
                    (user_id,),
                )
