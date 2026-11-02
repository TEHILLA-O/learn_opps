"""LTI role mapping.

Roles come from the trusted platform's role claim. They are not taken from a
query parameter. The vocabulary covers LTI 1.3 LIS v2 context and institution roles.
"""

from __future__ import annotations

ROLE_MAP = {
    "http://purl.imsglobal.org/vocab/lis/v2/membership#Administrator": "administrator",
    "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Administrator": "administrator",
    "http://purl.imsglobal.org/vocab/lis/v2/system/person#Administrator": "administrator",
    "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor": "instructor",
    "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Instructor": "instructor",
    "http://purl.imsglobal.org/vocab/lis/v2/membership#ContentDeveloper": "instructor",
    "http://purl.imsglobal.org/vocab/lis/v2/membership#Mentor": "teachingassistant",
    "http://purl.imsglobal.org/vocab/lis/v2/membership#TeachingAssistant": "teachingassistant",
    "http://purl.imsglobal.org/vocab/lis/v2/membership#Learner": "learner",
    "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Learner": "learner",
    "http://purl.imsglobal.org/vocab/lis/v2/membership#Member": "learner",
}

RANK = {"administrator": 4, "instructor": 3, "teachingassistant": 2, "learner": 1}


def map_roles(role_claim: list[str] | str | None) -> str:
    if role_claim is None:
        return "learner"
    values = role_claim if isinstance(role_claim, list) else [role_claim]
    mapped = []
    for value in values:
        short = value.rsplit("#", 1)[-1].rsplit("/", 1)[-1]
        mapped.append(ROLE_MAP.get(value) or ROLE_MAP.get(short) or _fallback(short))
    if not mapped:
        return "learner"
    return max(mapped, key=lambda role: RANK.get(role, 0))


def _fallback(short: str) -> str:
    lowered = short.lower()
    if "admin" in lowered:
        return "administrator"
    if "instructor" in lowered or "teacher" in lowered or "faculty" in lowered:
        return "instructor"
    if "assistant" in lowered or "mentor" in lowered:
        return "teachingassistant"
    return "learner"


def can_teach(role: str) -> bool:
    return role in {"instructor", "teachingassistant", "administrator"}


def can_author(role: str) -> bool:
    return role in {"instructor", "administrator"}


def can_operate(role: str) -> bool:
    return role == "administrator"
