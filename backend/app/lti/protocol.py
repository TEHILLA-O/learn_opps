"""LTI 1.3 login initiation and launch validation.

Platform issuers are trusted only when they match a stored registration.
Signing is verified with PyJWT against the platform JWKS. Nonces cannot be reused.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
import jwt
from jwt import PyJWK
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import LtiLoginState, PlatformDeployment, PlatformRegistration, UsedNonce, utcnow

LTI_VERSION = "1.3.0"
ALLOWED_MESSAGE_TYPES = {"LtiResourceLinkRequest", "LtiDeepLinkingRequest"}
CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
DL_CLAIM = "https://purl.imsglobal.org/spec/lti-dl/claim/"
AGS_CLAIM = "https://purl.imsglobal.org/spec/lti-ags/claim/endpoint"
NRPS_CLAIM = "https://purl.imsglobal.org/spec/lti-nrps/claim/namesroleservice"


class LtiError(Exception):
    def __init__(self, category: str, message: str) -> None:
        self.category = category
        self.message = message
        super().__init__(message)


_jwks_fetcher = None


def set_jwks_fetcher(fetcher) -> None:
    """Test hook. Production uses HTTP retrieval of the registered JWKS URL."""
    global _jwks_fetcher
    _jwks_fetcher = fetcher


def server_url(url: str) -> str:
    """Rewrite a browser-facing Moodle URL for server-to-server calls inside Compose."""
    settings = get_settings()
    browser = settings.moodle_browser_base.rstrip("/")
    server = settings.moodle_server_base.rstrip("/")
    if browser and server and url.startswith(browser):
        return server + url[len(browser) :]
    return url


def fetch_jwks(url: str) -> dict:
    if _jwks_fetcher is not None:
        return _jwks_fetcher(url)
    response = httpx.get(server_url(url), timeout=10.0)
    response.raise_for_status()
    return response.json()


def trusted_platform(session: Session, issuer: str, client_id: str | None) -> PlatformRegistration:
    rows = session.scalars(
        select(PlatformRegistration).where(
            PlatformRegistration.issuer == issuer,
            PlatformRegistration.status == "active",
        )
    ).all()
    if not rows:
        raise LtiError("invalid_issuer", "The issuer is not a trusted platform.")
    if client_id:
        for row in rows:
            if row.client_id == client_id:
                return row
        raise LtiError("unknown_client", "The client id is not registered for this issuer.")
    if len(rows) == 1:
        return rows[0]
    raise LtiError("unknown_client", "A client id is required when the issuer has multiple tools.")


def _same_origin_target(target: str) -> bool:
    settings = get_settings()
    base = urlparse(settings.public_base_url)
    parsed = urlparse(target)
    return (parsed.scheme, parsed.netloc) == (base.scheme, base.netloc)


def begin_login(session: Session, params: dict[str, str]) -> tuple[str, str]:
    issuer = params.get("iss", "")
    client_id = params.get("client_id")
    login_hint = params.get("login_hint", "")
    target = params.get("target_link_uri", "")
    if not issuer or not login_hint or not target:
        raise LtiError("invalid_request", "Login initiation is missing iss, login_hint, or target_link_uri.")
    if not _same_origin_target(target):
        raise LtiError("invalid_target", "The target link is not part of this tool.")
    platform = trusted_platform(session, issuer, client_id)
    deployment_id = params.get("lti_deployment_id", "")
    if deployment_id:
        known = session.scalar(
            select(PlatformDeployment).where(
                PlatformDeployment.platform_id == platform.id,
                PlatformDeployment.deployment_id == deployment_id,
            )
        )
        if known is None:
            raise LtiError("unknown_deployment", "The deployment is not registered for this platform.")
    settings = get_settings()
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    cookie = secrets.token_urlsafe(32)
    record = LtiLoginState(
        state=state,
        nonce=nonce,
        issuer=issuer,
        client_id=platform.client_id,
        target_link_uri=target,
        deployment_id=deployment_id,
        cookie_token=cookie,
        expires_at=utcnow() + timedelta(seconds=settings.lti_state_ttl_seconds),
    )
    session.add(record)
    session.flush()
    query = {
        "response_type": "id_token",
        "response_mode": "form_post",
        "scope": "openid",
        "client_id": platform.client_id,
        "redirect_uri": f"{settings.public_base_url.rstrip('/')}/lti/launch",
        "login_hint": login_hint,
        "state": state,
        "nonce": nonce,
        "prompt": "none",
    }
    if params.get("lti_message_hint"):
        query["lti_message_hint"] = params["lti_message_hint"]
    location = platform.auth_login_url + ("&" if "?" in platform.auth_login_url else "?") + urlencode(query)
    return location, cookie


def _signing_key(platform: PlatformRegistration, token: str):
    header = jwt.get_unverified_header(token)
    if header.get("alg") != "RS256":
        raise LtiError("invalid_algorithm", "Only RS256 signatures are accepted.")
    document = fetch_jwks(platform.jwks_url)
    keys = document.get("keys", [])
    kid = header.get("kid")
    selected = None
    for key in keys:
        if kid is None or key.get("kid") == kid:
            selected = key
            if kid is not None:
                break
    if selected is None:
        raise LtiError("unknown_key", "The platform JWKS does not contain the token key.")
    return PyJWK.from_dict(selected).key


def validate_launch(
    session: Session,
    id_token: str,
    state: str,
    cookie_token: str | None,
) -> dict[str, Any]:
    settings = get_settings()
    if not cookie_token:
        raise LtiError(
            "missing_state_cookie",
            "The browser did not return the login state cookie. Open the tool in a top-level window and retry.",
        )
    record = session.scalar(select(LtiLoginState).where(LtiLoginState.state == state))
    if record is None or record.consumed_at is not None:
        raise LtiError("invalid_state", "The launch state is unknown or already used.")
    now = datetime.now(timezone.utc)
    expires = record.expires_at if record.expires_at.tzinfo else record.expires_at.replace(tzinfo=timezone.utc)
    if expires < now:
        raise LtiError("expired_state", "The login state has expired.")
    if not secrets.compare_digest(record.cookie_token, cookie_token):
        raise LtiError("state_mismatch", "The browser session does not match this login state.")

    try:
        unverified = jwt.decode(id_token, options={"verify_signature": False})
    except jwt.PyJWTError as exc:
        raise LtiError("invalid_token", "The launch token could not be read.") from exc

    issuer = unverified.get("iss", "")
    audience = unverified.get("aud")
    client_id = audience[0] if isinstance(audience, list) else audience
    platform = trusted_platform(session, issuer, client_id if isinstance(client_id, str) else None)
    if platform.issuer != record.issuer or platform.client_id != record.client_id:
        raise LtiError("issuer_mismatch", "The token issuer does not match the login initiation.")

    try:
        claims = jwt.decode(
            id_token,
            _signing_key(platform, id_token),
            algorithms=["RS256"],
            audience=platform.client_id,
            issuer=platform.issuer,
            leeway=settings.clock_skew_seconds,
            options={"require": ["exp", "iat", "sub", "nonce", "iss", "aud"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise LtiError("expired_launch", "The launch token has expired.") from exc
    except jwt.InvalidAudienceError as exc:
        raise LtiError("invalid_audience", "The launch token audience is not this tool.") from exc
    except jwt.InvalidIssuerError as exc:
        raise LtiError("invalid_issuer", "The launch token issuer is not trusted.") from exc
    except jwt.PyJWTError as exc:
        raise LtiError("invalid_signature", "The launch token signature is invalid.") from exc

    if isinstance(claims.get("aud"), list):
        azp = claims.get("azp")
        if azp != platform.client_id:
            raise LtiError("invalid_authorized_party", "The authorized party does not match the client id.")

    nonce = claims.get("nonce", "")
    if not secrets.compare_digest(nonce, record.nonce):
        raise LtiError("invalid_nonce", "The launch nonce does not match the login initiation.")
    if session.get(UsedNonce, nonce) is not None:
        raise LtiError("nonce_replay", "This launch nonce has already been used.")

    message_type = claims.get(CLAIM + "message_type")
    version = claims.get(CLAIM + "version")
    deployment_id = str(claims.get(CLAIM + "deployment_id", ""))
    if message_type not in ALLOWED_MESSAGE_TYPES:
        raise LtiError("wrong_message_type", "The LTI message type is not supported.")
    if version != LTI_VERSION:
        raise LtiError("wrong_version", "The LTI version must be 1.3.0.")
    deployment = session.scalar(
        select(PlatformDeployment).where(
            PlatformDeployment.platform_id == platform.id,
            PlatformDeployment.deployment_id == deployment_id,
        )
    )
    if deployment is None:
        raise LtiError("unknown_deployment", "The deployment id is not registered.")
    if record.deployment_id and record.deployment_id != deployment_id:
        raise LtiError("unknown_deployment", "The deployment id does not match login initiation.")

    target = claims.get(CLAIM + "target_link_uri", record.target_link_uri)
    if not _same_origin_target(str(target)):
        raise LtiError("invalid_target", "The target link is not part of this tool.")

    if message_type == "LtiResourceLinkRequest":
        link = claims.get(CLAIM + "resource_link") or {}
        if not link.get("id"):
            raise LtiError("missing_resource_link", "The resource link claim is missing an id.")
    if message_type == "LtiDeepLinkingRequest":
        settings_claim = claims.get(DL_CLAIM + "deep_linking_settings") or {}
        if not str(settings_claim.get("deep_link_return_url", "")).startswith("http"):
            raise LtiError("invalid_return_url", "Deep Linking did not include a return URL.")

    iat = datetime.fromtimestamp(claims["iat"], tz=timezone.utc)
    if iat - timedelta(seconds=settings.clock_skew_seconds) > now:
        raise LtiError("invalid_iat", "The launch token was issued in the future.")

    record.consumed_at = now
    session.add(UsedNonce(nonce=nonce, expires_at=now + timedelta(hours=24)))
    session.flush()
    return {
        "platform": platform,
        "deployment_id": deployment_id,
        "claims": claims,
        "message_type": message_type,
        "subject": claims["sub"],
        "target_link_uri": target,
    }
