"""Durable xAPI delivery.

Statement identifiers are stable, so an LRS conflict on the same id is treated
as already stored and is not counted as a second learning event.
"""

from __future__ import annotations

import httpx

from app.config import get_settings


class LrsError(Exception):
    def __init__(self, category: str, message: str, status_code: int | None = None) -> None:
        self.category = category
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def deliver_statement(statement: dict, client: httpx.Client | None = None) -> tuple[bool, int | None, str]:
    settings = get_settings()
    url = settings.lrs_base_url.rstrip("/") + "/xapi/statements"
    own = client is None
    http = client or httpx.Client(timeout=15.0)
    try:
        response = http.post(
            url,
            params={"statementId": statement["id"]},
            json=statement,
            headers={
                "X-Experience-API-Version": settings.lrs_xapi_version,
                "Content-Type": "application/json",
            },
            auth=(settings.lrs_api_key, settings.lrs_api_secret),
        )
    except httpx.HTTPError as exc:
        if own:
            http.close()
        return False, None, f"lrs_unavailable: {exc.__class__.__name__}"
    finally:
        if own and "response" in locals():
            http.close()
    if response.status_code in {200, 204}:
        return True, response.status_code, ""
    # SQL LRS and other stores return 409 when the statement id already exists.
    if response.status_code == 409:
        return True, response.status_code, "already_stored"
    category = "invalid_statement" if response.status_code in {400, 401, 403} else "retryable"
    if response.status_code in {401, 403}:
        category = "authentication_failure"
    return False, response.status_code, f"{category}: {response.text[:300]}"


def probe_lrs(client: httpx.Client | None = None) -> dict:
    settings = get_settings()
    url = settings.lrs_base_url.rstrip("/") + "/xapi/statements"
    own = client is None
    http = client or httpx.Client(timeout=5.0)
    try:
        response = http.get(
            url,
            params={"limit": 1},
            headers={"X-Experience-API-Version": settings.lrs_xapi_version},
            auth=(settings.lrs_api_key, settings.lrs_api_secret),
        )
        reachable = response.status_code < 500
        return {
            "state": "working" if response.status_code in {200, 204} else "failed",
            "status_code": response.status_code,
            "reachable": reachable,
        }
    except httpx.HTTPError:
        return {"state": "unavailable", "status_code": None, "reachable": False}
    finally:
        if own:
            http.close()
