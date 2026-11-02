"""Names and Role Provisioning Services client.

If the platform did not advertise a membership URL, callers receive an explicit
unavailable result. LearnOps does not fall back to an administrator web-service token.
"""

from __future__ import annotations

import httpx

from app.lti.protocol import server_url

NRPS_SCOPE = "https://purl.imsglobal.org/spec/lti-nrps/scope/contextmembership.readonly"


class NrpsUnavailable(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


def fetch_memberships(url: str, token: str, client: httpx.Client | None = None) -> dict:
    if not url:
        raise NrpsUnavailable("This course launch did not include a Names and Roles endpoint.")
    own = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        response = http.get(
            server_url(url),
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.ims.lti-nrps.v2.membershipcontainer+json",
            },
        )
    finally:
        if own:
            http.close()
    if response.status_code == 404:
        raise NrpsUnavailable("The platform does not expose a membership container for this context.")
    if response.status_code >= 400:
        raise NrpsUnavailable(f"The platform returned HTTP {response.status_code} for the roster request.")
    return response.json()
