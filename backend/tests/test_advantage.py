"""Grade payload rules and Deep Linking response checks."""

import jwt
import pytest

from app.config import get_settings
from app.db import reset_caches
from app.lti.ags import AgsError, score_payload
from app.lti.deeplink import build_deep_linking_response
from app.lti.keys import ensure_tool_keys
from app.lti.protocol import LtiError
from app.models import ActivityDefinition, PlatformRegistration


def test_zero_is_a_real_score_and_raw_cannot_exceed_the_maximum():
    payload = score_payload("subject-1", 0, 10)
    assert payload["scoreGiven"] == 0
    assert payload["scoreMaximum"] == 10
    assert payload["activityProgress"] == "Completed"
    with pytest.raises(AgsError):
        score_payload("subject-1", 80, 10)


def test_deep_linking_response_is_signed_and_rejects_a_foreign_return(tmp_path, monkeypatch):
    monkeypatch.setenv("LEARNOPS_KEY_DIR", str(tmp_path))
    monkeypatch.setenv("LEARNOPS_PUBLIC_BASE_URL", "http://localhost:5173")
    get_settings.cache_clear()
    reset_caches()
    _private, public = ensure_tool_keys()
    platform = PlatformRegistration(
        name="Moodle",
        issuer="https://moodle.test",
        client_id="client-1",
        auth_login_url="https://moodle.test/mod/lti/auth.php",
        token_url="https://moodle.test/mod/lti/token.php",
        jwks_url="https://moodle.test/mod/lti/certs.php",
    )
    activity = ActivityDefinition(
        id="activity-1",
        course_id="course-1",
        activity_type="graded_assessment",
        title="Checkpoint",
        slug="checkpoint",
        status="published",
        gradable=True,
        required=True,
        module_title="Assessment",
    )
    action, token = build_deep_linking_response(
        platform,
        "42",
        "https://moodle.test/mod/lti/contentitem_return.php",
        "round-trip",
        [activity],
        "http://localhost:5173",
        {"activity-1": {"description": "A quiz", "score_maximum": 5}},
    )
    assert action.startswith("https://moodle.test/")
    claims = jwt.decode(token, public, algorithms=["RS256"], audience="https://moodle.test")
    items = claims["https://purl.imsglobal.org/spec/lti-dl/claim/content_items"]
    assert items[0]["custom"]["activity_id"] == "activity-1"
    assert items[0]["lineItem"]["scoreMaximum"] == 5
    assert claims["https://purl.imsglobal.org/spec/lti/claim/message_type"] == "LtiDeepLinkingResponse"
    with pytest.raises(LtiError):
        build_deep_linking_response(
            platform,
            "42",
            "https://evil.example/steal",
            "",
            [activity],
            "http://localhost:5173",
            {},
        )
    get_settings.cache_clear()
