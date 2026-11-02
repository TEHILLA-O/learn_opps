"""LTI Advantage Assignment and Grade Services client.

A service access token is obtained with a signed client assertion. A learner's
launch token is never reused as a service credential.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.lti.keys import KID, ensure_tool_keys
from app.lti.protocol import server_url
from app.models import PlatformRegistration, ServiceTokenCache, utcnow

SCORE_SCOPE = "https://purl.imsglobal.org/spec/lti-ags/scope/score"
LINEITEM_SCOPE = "https://purl.imsglobal.org/spec/lti-ags/scope/lineitem"
RESULT_SCOPE = "https://purl.imsglobal.org/spec/lti-ags/scope/result.readonly"
ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"


class AgsError(Exception):
    def __init__(self, category: str, message: str, status_code: int | None = None) -> None:
        self.category = category
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def client_assertion(platform: PlatformRegistration) -> str:
    private, _public = ensure_tool_keys()
    now = datetime.now(timezone.utc)
    payload = {
        "iss": platform.client_id,
        "sub": platform.client_id,
        "aud": platform.token_url,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
        "jti": jwt.utils.base64url_encode(
            f"{platform.client_id}:{now.timestamp()}".encode()
        ).decode()
        if False
        else str(int(now.timestamp() * 1000)),
    }
    # jti must be unique. Use a random value via jwt's standard encoding.
    import secrets

    payload["jti"] = secrets.token_urlsafe(16)
    return jwt.encode(payload, private, algorithm="RS256", headers={"kid": KID, "typ": "JWT"})


def fetch_service_token(session: Session, platform: PlatformRegistration, scopes: list[str], client: httpx.Client | None = None) -> str:
    scope = " ".join(scopes)
    cached = session.scalar(
        select(ServiceTokenCache).where(
            ServiceTokenCache.platform_id == platform.id,
            ServiceTokenCache.scope == scope,
        )
    )
    now = utcnow()
    if cached and cached.expires_at.replace(tzinfo=timezone.utc) > now + timedelta(seconds=30):
        return cached.access_token
    own_client = client is None
    http = client or httpx.Client(timeout=15.0)
    try:
        response = http.post(
            server_url(platform.token_url),
            data={
                "grant_type": "client_credentials",
                "client_assertion_type": ASSERTION_TYPE,
                "client_assertion": client_assertion(platform),
                "scope": scope,
            },
            headers={"Accept": "application/json"},
        )
    finally:
        if own_client:
            http.close()
    if response.status_code >= 400:
        raise AgsError("token_rejected", "The platform rejected the service token request.", response.status_code)
    body = response.json()
    token = body.get("access_token")
    if not token:
        raise AgsError("token_rejected", "The platform response did not include an access token.")
    granted = set((body.get("scope") or scope).split())
    missing = [item for item in scopes if item not in granted]
    if missing:
        raise AgsError("missing_scope", "The platform did not grant a required grade service scope.")
    expires_in = int(body.get("expires_in") or 300)
    if cached is None:
        cached = ServiceTokenCache(platform_id=platform.id, scope=scope, access_token=token, expires_at=now)
        session.add(cached)
    cached.access_token = token
    cached.expires_at = now + timedelta(seconds=expires_in)
    session.flush()
    return token


def score_payload(user_sub: str, raw: float, maximum: float, comment: str = "") -> dict:
    if maximum <= 0:
        raise AgsError("invalid_score", "scoreMaximum must be greater than zero.")
    if raw < 0 or raw > maximum:
        raise AgsError("invalid_score", "scoreGiven must sit between zero and scoreMaximum.")
    return {
        "userId": user_sub,
        "scoreGiven": raw,
        "scoreMaximum": maximum,
        "comment": comment,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        "activityProgress": "Completed",
        "gradingProgress": "FullyGraded",
    }


def submit_score(
    lineitem_url: str,
    token: str,
    payload: dict,
    client: httpx.Client | None = None,
) -> httpx.Response:
    url = lineitem_url.rstrip("/") + "/scores"
    own = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        return http.post(
            server_url(url),
            json=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/vnd.ims.lis.v1.score+json",
                "Accept": "application/json",
            },
        )
    finally:
        if own:
            http.close()


def read_results(lineitem_url: str, token: str, user_sub: str, client: httpx.Client | None = None) -> httpx.Response:
    url = lineitem_url.rstrip("/") + "/results"
    own = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        return http.get(
            server_url(url),
            params={"user_id": user_sub},
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.ims.lis.v2.resultcontainer+json",
            },
        )
    finally:
        if own:
            http.close()


def create_lineitem(lineitems_url: str, token: str, label: str, score_maximum: float, resource_id: str, client: httpx.Client | None = None) -> httpx.Response:
    own = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        return http.post(
            server_url(lineitems_url),
            json={
                "scoreMaximum": score_maximum,
                "label": label,
                "resourceId": resource_id,
                "tag": "learnops",
            },
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/vnd.ims.lis.v2.lineitem+json",
            },
        )
    finally:
        if own:
            http.close()
