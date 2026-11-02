"""Deep Linking 2.0 response builder.

The response is a signed JWT posted back to the platform return URL captured
during the validated Deep Linking request. Arbitrary redirects are not accepted.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import jwt

from app.lti.keys import KID, ensure_tool_keys
from app.lti.protocol import DL_CLAIM, LtiError
from app.models import ActivityDefinition, PlatformRegistration

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"


def _host(url: str) -> str:
    parsed = urlparse(url)
    return parsed.netloc


def build_deep_linking_response(
    platform: PlatformRegistration,
    deployment_id: str,
    return_url: str,
    data: str,
    activities: list[ActivityDefinition],
    public_base_url: str,
    versions: dict[str, dict],
) -> tuple[str, str]:
    platform_host = _host(platform.issuer)
    if _host(return_url) != platform_host:
        raise LtiError("invalid_return_url", "The Deep Linking return URL is not on the trusted platform.")
    items = []
    for activity in activities:
        content = versions.get(activity.id, {})
        maximum = float(content.get("score_maximum") or 0)
        item = {
            "type": "ltiResourceLink",
            "title": activity.title,
            "text": content.get("description", ""),
            "url": f"{public_base_url.rstrip('/')}/lti/launch",
            "custom": {"activity_id": activity.id},
        }
        if activity.gradable and maximum > 0:
            item["lineItem"] = {
                "scoreMaximum": maximum,
                "label": activity.title,
                "resourceId": activity.id,
                "tag": "learnops",
            }
        items.append(item)
    now = datetime.now(timezone.utc)
    payload = {
        "iss": platform.client_id,
        "aud": platform.issuer,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
        "nonce": jwt.utils.base64url_encode(now.isoformat().encode()).decode()
        if False
        else str(int(now.timestamp())),
        CLAIM + "message_type": "LtiDeepLinkingResponse",
        CLAIM + "version": "1.3.0",
        CLAIM + "deployment_id": deployment_id,
        DL_CLAIM + "content_items": items,
    }
    import secrets

    payload["nonce"] = secrets.token_urlsafe(16)
    if data:
        payload[DL_CLAIM + "data"] = data
    private, _public = ensure_tool_keys()
    token = jwt.encode(payload, private, algorithm="RS256", headers={"kid": KID})
    return return_url, token
