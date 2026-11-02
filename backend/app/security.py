"""Session cookies and small request guards."""

from __future__ import annotations

import secrets
import time
from collections import defaultdict, deque

from fastapi import Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AppSession, utcnow

SESSION_COOKIE = "learnops_session"
LTI_COOKIE = "learnops_lti"
CSRF_HEADER = "x-csrf-token"


def new_token() -> str:
    return secrets.token_urlsafe(32)


def cookie_params() -> dict:
    settings = get_settings()
    return {
        "httponly": True,
        "secure": settings.cookie_secure,
        "samesite": settings.cookie_samesite,
        "path": "/",
    }


def current_session(request: Request, db: Session) -> AppSession | None:
    session_id = request.cookies.get(SESSION_COOKIE)
    if not session_id:
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            session_id = header[7:].strip()
    if not session_id:
        return None
    record = db.get(AppSession, session_id)
    if record is None:
        return None
    expires = record.expires_at
    now = utcnow()
    if expires.tzinfo is None:
        from datetime import timezone

        expires = expires.replace(tzinfo=timezone.utc)
    if expires < now:
        return None
    return record


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        bucket = self._hits[key]
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True


limiter = RateLimiter()


def require_csrf(request: Request, record: AppSession) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    if request.url.path.startswith("/lti/"):
        return
    supplied = request.headers.get(CSRF_HEADER, "")
    if not supplied or not secrets.compare_digest(supplied, record.csrf_token):
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail={"code": "csrf", "message": "The security token did not match."})


def audit(db: Session, actor: str | None, action: str, target: str = "", detail: dict | None = None) -> None:
    from app.models import AuditEvent

    db.add(AuditEvent(actor_user_id=actor, action=action, target=target, detail=detail or {}))
