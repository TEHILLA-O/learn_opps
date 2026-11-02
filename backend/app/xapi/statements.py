"""xAPI statement construction and structural checks.

Statements follow the xAPI statement shape used by IEEE 9274.1.1 (xAPI 2.0)
and the ADL verb vocabulary where an official identifier exists. This module
does not claim formal conformance certification.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

# Official ADL verb IRIs. "paused" has no ADL core identifier; the community IRI
# is used and documented in docs/XAPI_EVENT_MODEL.md. "started" maps to initialized.
VERBS: dict[str, dict[str, str]] = {
    "experienced": {
        "id": "http://adlnet.gov/expapi/verbs/experienced",
        "display": "experienced",
    },
    "started": {
        "id": "http://adlnet.gov/expapi/verbs/initialized",
        "display": "started",
    },
    "progressed": {
        "id": "http://adlnet.gov/expapi/verbs/progressed",
        "display": "progressed",
    },
    "completed": {
        "id": "http://adlnet.gov/expapi/verbs/completed",
        "display": "completed",
    },
    "attempted": {
        "id": "http://adlnet.gov/expapi/verbs/attempted",
        "display": "attempted",
    },
    "answered": {
        "id": "http://adlnet.gov/expapi/verbs/answered",
        "display": "answered",
    },
    "passed": {
        "id": "http://adlnet.gov/expapi/verbs/passed",
        "display": "passed",
    },
    "failed": {
        "id": "http://adlnet.gov/expapi/verbs/failed",
        "display": "failed",
    },
    "paused": {
        "id": "http://id.tincanapi.com/verb/paused",
        "display": "paused",
    },
    "resumed": {
        "id": "http://adlnet.gov/expapi/verbs/resumed",
        "display": "resumed",
    },
}

ACTIVITY_TYPES = {
    "lesson": "http://adlnet.gov/expapi/activities/lesson",
    "knowledge_check": "http://adlnet.gov/expapi/activities/cmi.interaction",
    "graded_assessment": "http://adlnet.gov/expapi/activities/assessment",
    "case_study": "http://adlnet.gov/expapi/activities/simulation",
    "reflection": "http://adlnet.gov/expapi/activities/question",
    "objective": "http://adlnet.gov/expapi/activities/objective",
    "course": "http://adlnet.gov/expapi/activities/course",
    "question": "http://adlnet.gov/expapi/activities/cmi.interaction",
}


def statement_id_for(event_key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"learnops:event:{event_key}"))


def build_statement(
    *,
    event_key: str,
    verb_key: str,
    actor_home_page: str,
    actor_name: str,
    activity_iri: str,
    activity_name: str,
    activity_type: str,
    timestamp: datetime | None = None,
    result: dict | None = None,
    course_iri: str | None = None,
    registration: str | None = None,
    platform_name: str = "LearnOps",
) -> dict:
    if verb_key not in VERBS:
        raise ValueError(f"Unknown verb key: {verb_key}")
    verb = VERBS[verb_key]
    when = timestamp or datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    statement: dict = {
        "id": statement_id_for(event_key),
        "actor": {
            "objectType": "Agent",
            "account": {"homePage": actor_home_page, "name": actor_name},
        },
        "verb": {"id": verb["id"], "display": {"en": verb["display"]}},
        "object": {
            "objectType": "Activity",
            "id": activity_iri,
            "definition": {
                "type": ACTIVITY_TYPES.get(activity_type, ACTIVITY_TYPES["lesson"]),
                "name": {"en": activity_name},
            },
        },
        "context": {"platform": platform_name},
        "timestamp": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
    }
    if result:
        statement["result"] = result
    if registration:
        statement["context"]["registration"] = registration
    if course_iri:
        statement["context"]["contextActivities"] = {
            "grouping": [{"objectType": "Activity", "id": course_iri}]
        }
    errors = validate_statement(statement)
    if errors:
        raise ValueError("; ".join(errors))
    return statement


def validate_statement(statement: dict) -> list[str]:
    errors: list[str] = []
    if not _uuid(statement.get("id")):
        errors.append("statement id must be a UUID")
    actor = statement.get("actor") or {}
    if actor.get("objectType") not in {None, "Agent"}:
        errors.append("actor objectType must be Agent")
    inverse = [key for key in ("mbox", "mbox_sha1sum", "openid", "account") if key in actor]
    if len(inverse) != 1:
        errors.append("actor must have exactly one inverse functional identifier")
    if "account" in actor:
        account = actor["account"]
        if not isinstance(account, dict) or not account.get("homePage") or not account.get("name"):
            errors.append("actor account requires homePage and name")
    verb = statement.get("verb") or {}
    if not str(verb.get("id", "")).startswith("http"):
        errors.append("verb id must be an IRI")
    obj = statement.get("object") or {}
    if obj.get("objectType") not in {None, "Activity"}:
        errors.append("object must be an Activity")
    if not str(obj.get("id", "")).startswith("http"):
        errors.append("activity id must be an IRI")
    if "timestamp" not in statement:
        errors.append("timestamp is required")
    result = statement.get("result")
    if result is not None:
        score = result.get("score")
        if score is not None:
            scaled = score.get("scaled")
            if scaled is not None and not (-1 <= float(scaled) <= 1):
                errors.append("scaled score must be between -1 and 1")
            raw = score.get("raw")
            minimum = score.get("min")
            maximum = score.get("max")
            if raw is not None and minimum is not None and maximum is not None:
                if not (float(minimum) <= float(raw) <= float(maximum)):
                    errors.append("raw score must sit within min and max")
    return errors


def _uuid(value: object) -> bool:
    try:
        uuid.UUID(str(value))
    except (TypeError, ValueError):
        return False
    return True


def score_result(raw: float, maximum: float, success: bool | None, completion: bool) -> dict:
    scaled = 0.0 if maximum == 0 else round(raw / maximum, 4)
    result: dict = {
        "score": {"raw": raw, "min": 0, "max": maximum, "scaled": scaled},
        "completion": completion,
    }
    if success is not None:
        result["success"] = success
    return result
