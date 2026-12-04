from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import re
import secrets
import threading
import time

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.entities import SecurityEvent, User, UserRole, UserSession

SESSION_COOKIE_NAME = "pharma_ocr_session"
PBKDF2_ITERATIONS = 310_000


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    try:
        scheme, iter_s, salt_hex, digest_hex = encoded_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iters = int(iter_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def validate_password_strength(password: str) -> None:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"[0-9]", password):
        raise ValueError("Password must contain at least one letter and one digit.")


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class LoginRateLimiter:
    """Thread-safe sliding window limiter to mitigate brute-force login attempts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = defaultdict(list)

    def _prune(self, key: str, now: float, window: int) -> list[float]:
        cutoff = now - window
        kept = [ts for ts in self._failures.get(key, []) if ts >= cutoff]
        if kept:
            self._failures[key] = kept
        else:
            self._failures.pop(key, None)
        return kept

    def check_allowed(self, key: str) -> int | None:
        """Return None if allowed, else retry-after seconds."""
        now = time.monotonic()
        window = settings.login_rate_limit_window_seconds
        limit = settings.login_rate_limit_attempts
        with self._lock:
            kept = self._prune(key, now, window)
            if len(kept) >= limit:
                oldest = kept[0]
                return max(1, int(window - (now - oldest)))
        return None

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        window = settings.login_rate_limit_window_seconds
        with self._lock:
            kept = self._prune(key, now, window)
            kept.append(now)
            self._failures[key] = kept

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def reset_all(self) -> None:
        with self._lock:
            self._failures.clear()


login_rate_limiter = LoginRateLimiter()


def record_security_event(
    db: Session,
    event_type: str,
    *,
    username: str | None = None,
    role: str | None = None,
    client_ip: str | None = None,
    detail: str | None = None,
) -> None:
    db.add(
        SecurityEvent(
            event_type=event_type,
            username=username,
            role=role,
            client_ip=client_ip,
            detail=detail,
        )
    )


def needs_initial_setup(db: Session) -> bool:
    return (db.scalar(select(func.count(User.id))) or 0) == 0


def bootstrap_admin_account(
    db: Session,
    username: str,
    full_name: str,
    password: str,
    client_ip: str | None = None,
) -> User:
    if not needs_initial_setup(db):
        raise ValueError("Initial administrator setup has already been completed.")
    clean_user = username.strip()
    if len(clean_user) < 3:
        raise ValueError("Username must be at least 3 characters.")
    validate_password_strength(password)

    user = User(
        username=clean_user,
        full_name=full_name.strip() or clean_user,
        role=UserRole.ADMIN.value,
        password_hash=hash_password(password),
        is_active=True,
    )
    db.add(user)
    db.flush()
    record_security_event(
        db,
        "SETUP_ADMIN",
        username=user.username,
        role=user.role,
        client_ip=client_ip,
        detail="Initial administrator provisioned cleanly without default credentials.",
    )
    db.commit()
    db.refresh(user)
    return user


def bootstrap_from_env_if_configured(db: Session) -> None:
    """Optional non-hardcoded automated bootstrap when explicit env vars are passed on empty DB."""
    if not needs_initial_setup(db):
        return
    env_user = os.environ.get("PHARMA_OCR_BOOTSTRAP_ADMIN_USER", "").strip()
    env_pass = os.environ.get("PHARMA_OCR_BOOTSTRAP_ADMIN_PASSWORD", "")
    if env_user and env_pass:
        bootstrap_admin_account(
            db,
            username=env_user,
            full_name=os.environ.get("PHARMA_OCR_BOOTSTRAP_ADMIN_NAME", "System Administrator"),
            password=env_pass,
            client_ip="env-bootstrap",
        )


def create_user_account(
    db: Session,
    username: str,
    full_name: str,
    role: str,
    password: str,
    actor: User,
    client_ip: str | None = None,
) -> User:
    clean_user = username.strip()
    if len(clean_user) < 3:
        raise ValueError("Username must be at least 3 characters.")
    if role not in (UserRole.ADMIN.value, UserRole.OPERATOR.value, UserRole.AUDITOR.value):
        raise ValueError(f"Unsupported role: {role}")
    validate_password_strength(password)

    existing = db.scalar(select(User).where(func.lower(User.username) == clean_user.lower()))
    if existing is not None:
        raise ValueError(f"Username '{clean_user}' already exists.")

    user = User(
        username=clean_user,
        full_name=full_name.strip() or clean_user,
        role=role,
        password_hash=hash_password(password),
        is_active=True,
    )
    db.add(user)
    record_security_event(
        db,
        "CREATE_USER",
        username=actor.username,
        role=actor.role,
        client_ip=client_ip,
        detail=f"Created account '{clean_user}' with role {role}",
    )
    db.commit()
    db.refresh(user)
    return user


def create_session_for_user(db: Session, user: User, client_ip: str | None = None) -> tuple[str, UserSession]:
    raw_token = secrets.token_urlsafe(32)
    expires_at = _utcnow() + timedelta(minutes=settings.session_ttl_minutes)
    sess = UserSession(
        user_id=user.id,
        token_hash=_hash_token(raw_token),
        expires_at=expires_at,
        client_ip=client_ip,
    )
    user.last_login_at = _utcnow()
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return raw_token, sess


def authenticate_and_issue_session(
    db: Session,
    username: str,
    password: str,
    client_ip: str | None = None,
) -> tuple[User, str, UserSession]:
    clean_user = username.strip()
    rate_key = f"{client_ip or 'unknown'}:{clean_user.lower()}"
    retry_after = login_rate_limiter.check_allowed(rate_key)
    if retry_after is not None:
        record_security_event(
            db,
            "LOGIN_RATE_LIMITED",
            username=clean_user,
            client_ip=client_ip,
            detail=f"Too many failed login attempts; retry in {retry_after}s",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many login attempts. Please retry in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalar(select(User).where(func.lower(User.username) == clean_user.lower()))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        login_rate_limiter.record_failure(rate_key)
        record_security_event(
            db,
            "LOGIN_FAILED",
            username=clean_user,
            client_ip=client_ip,
            detail="Invalid credentials or inactive account.",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    login_rate_limiter.clear(rate_key)
    token, sess = create_session_for_user(db, user, client_ip=client_ip)
    record_security_event(
        db,
        "LOGIN_SUCCESS",
        username=user.username,
        role=user.role,
        client_ip=client_ip,
        detail=f"Session expires at {sess.expires_at.isoformat()}",
    )
    db.commit()
    return user, token, sess


def extract_token_from_request(request: Request) -> str | None:
    auth_hdr = request.headers.get("Authorization") or ""
    if auth_hdr.lower().startswith("bearer "):
        token = auth_hdr[7:].strip()
        if token:
            return token
    cookie_tok = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_tok:
        return cookie_tok.strip()
    return None


def revoke_session_token(db: Session, raw_token: str | None, client_ip: str | None = None) -> None:
    if not raw_token:
        return
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == _hash_token(raw_token)))
    if sess is not None and sess.revoked_at is None:
        sess.revoked_at = _utcnow()
        user = db.get(User, sess.user_id)
        record_security_event(
            db,
            "LOGOUT",
            username=user.username if user else None,
            role=user.role if user else None,
            client_ip=client_ip,
            detail="Session revoked cleanly.",
        )
        db.commit()


def resolve_user_from_token(db: Session, raw_token: str | None) -> User | None:
    if not raw_token:
        return None
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == _hash_token(raw_token)))
    if sess is None or sess.revoked_at is not None:
        return None
    exp = _ensure_utc(sess.expires_at)
    if exp is None or exp <= _utcnow():
        return None
    user = db.get(User, sess.user_id)
    if user is None or not user.is_active:
        return None
    return user


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = extract_token_from_request(request)
    user = resolve_user_from_token(db, token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required or session expired. Please sign in.",
        )
    return user


def require_roles(*allowed_roles: UserRole):
    allowed_values = {r.value for r in allowed_roles}

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role}' is not authorized for this action.",
            )
        return current_user

    return _dependency
