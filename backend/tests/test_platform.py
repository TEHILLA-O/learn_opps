import json

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm

from app.config import get_settings
from app.db import reset_caches


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LEARNOPS_DATABASE_URL", "sqlite:///" + (tmp_path / "learnops.db").as_posix())
    monkeypatch.setenv("LEARNOPS_AUTO_SEED", "true")
    monkeypatch.setenv("LEARNOPS_DEV_LOGIN", "true")
    monkeypatch.setenv("LEARNOPS_DEV_LOGIN_SECRET", "secret")
    monkeypatch.setenv("LEARNOPS_PUBLIC_BASE_URL", "http://testserver")
    monkeypatch.setenv("LEARNOPS_WORKER_ENABLED", "false")
    monkeypatch.setenv("LEARNOPS_BOOTSTRAP_TOKEN", "bootstrap")
    monkeypatch.setenv("LEARNOPS_KEY_DIR", str(tmp_path / "keys"))
    monkeypatch.setenv("LEARNOPS_COOKIE_SECURE", "false")
    get_settings.cache_clear()
    reset_caches()
    from app.api import create_app

    application = create_app()
    with TestClient(application) as test_client:
        yield test_client
    get_settings.cache_clear()
    reset_caches()


def login(client: TestClient, pseudonym: str) -> dict:
    ticket = client.post(
        "/api/v1/system/dev-login",
        json={"pseudonym": pseudonym, "secret": "secret"},
    )
    assert ticket.status_code == 200, ticket.text
    exchanged = client.post("/api/v1/system/exchange", json={"ticket": ticket.json()["ticket"]})
    assert exchanged.status_code == 200, exchanged.text
    client.headers["x-csrf-token"] = exchanged.json()["csrf_token"]
    return exchanged.json()


def test_learner_cannot_see_answer_keys_or_other_results(client: TestClient):
    me = login(client, "learner-01")
    courses = client.get("/api/v1/courses").json()["courses"]
    course = next(item for item in courses if item["code"] == "DA101")
    bundle = client.get(f"/api/v1/courses/{course['id']}").json()
    assert bundle["progress"]["ratio"] == 1
    quiz = next(node for node in bundle["atlas"]["nodes"] if node["title"].startswith("Graded assessment"))
    activity = client.get(f"/api/v1/activities/{quiz['id']}")
    assert activity.status_code == 200
    payload = activity.json()
    assert payload["questions"]
    assert "correct" not in payload["questions"][0]
    denied = client.get(f"/api/v1/courses/{course['id']}/analytics")
    assert denied.status_code == 403
    assert me["session"]["source"] == "dev"


def test_submission_is_graded_on_the_server_and_grade_sync_is_not_assumed(client: TestClient):
    login(client, "learner-02")
    courses = client.get("/api/v1/courses").json()["courses"]
    course = next(item for item in courses if item["code"] == "DA101")
    quiz = next(
        node
        for node in client.get(f"/api/v1/courses/{course['id']}").json()["atlas"]["nodes"]
        if node["title"].startswith("Graded assessment")
    )
    started = client.post(f"/api/v1/activities/{quiz['id']}/attempts")
    assert started.status_code == 200, started.text
    attempt = started.json()
    answers = {
        "q1": {"selected": ["a"]},
        "q2": {"selected": ["a", "b"]},
        "q3": {"selected": ["false"]},
        "q4": {"number": 32},
    }
    for question_id, response in answers.items():
        saved = client.put(
            f"/api/v1/attempts/{attempt['id']}/responses",
            json={"question_id": question_id, "response": response},
        )
        assert saved.status_code == 200, saved.text
    submitted = client.post(f"/api/v1/attempts/{attempt['id']}/submit")
    assert submitted.status_code == 200, submitted.text
    body = submitted.json()
    assert body["raw_score"] == 5
    assert body["max_score"] == 5
    assert body["passed"] is True
    assert body["grade_sync"]["status"] in {"pending", "permanent_failure", "sending"}
    assert body["grade_sync"]["verification_source"] != "ags_readback"
    client.cookies.clear()
    login(client, "learner-03")
    hidden = client.get(f"/api/v1/attempts/{attempt['id']}")
    assert hidden.status_code == 404


def test_instructor_insight_matches_the_stored_attempts(client: TestClient):
    login(client, "instructor-amira")
    course = next(item for item in client.get("/api/v1/courses").json()["courses"] if item["code"] == "DA101")
    quiz = next(
        node
        for node in client.get(f"/api/v1/courses/{course['id']}").json()["atlas"]["nodes"]
        if node["title"].startswith("Graded assessment")
    )
    analysis = client.get(f"/api/v1/courses/{course['id']}/activities/{quiz['id']}/questions")
    assert analysis.status_code == 200, analysis.text
    q4 = next(item for item in analysis.json()["questions"] if item["question_id"] == "q4")
    insight = analysis.json()["insights"][0]["text"]
    percent = round(q4["incorrect_rate"] * 100)
    assert insight == f"Question q4 was answered incorrectly in {percent}% of {q4['attempts']} submitted attempts."
    assert "does not establish why" in analysis.json()["insights"][0]["caution"]


def test_lti_launch_rejects_bad_tokens_and_accepts_a_signed_one(client: TestClient):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(RSAAlgorithm.to_jwk(private.public_key()))
    jwk.update({"kid": "platform-1", "alg": "RS256", "use": "sig"})
    from app.lti import protocol as lti_protocol

    lti_protocol.set_jwks_fetcher(lambda _url: {"keys": [jwk]})
    registered = client.post(
        "/api/v1/platforms",
        headers={"x-bootstrap-token": "bootstrap"},
        json={
            "name": "Moodle test",
            "issuer": "https://moodle.test",
            "client_id": "client-1",
            "deployment_id": "42",
            "auth_login_url": "https://moodle.test/mod/lti/auth.php",
            "token_url": "https://moodle.test/mod/lti/token.php",
            "jwks_url": "https://moodle.test/mod/lti/certs.php",
        },
    )
    assert registered.status_code == 200, registered.text
    unknown = client.post(
        "/lti/login",
        data={
            "iss": "https://evil.example",
            "login_hint": "user",
            "target_link_uri": "http://testserver/lti/launch",
            "client_id": "client-1",
        },
        follow_redirects=False,
    )
    assert unknown.status_code == 400
    assert unknown.json()["error"]["code"] == "invalid_issuer"
    started = client.post(
        "/lti/login",
        data={
            "iss": "https://moodle.test",
            "client_id": "client-1",
            "login_hint": "learner-subject",
            "target_link_uri": "http://testserver/lti/launch",
            "lti_deployment_id": "42",
        },
        follow_redirects=False,
    )
    assert started.status_code == 302
    location = started.headers["location"]
    nonce = location.split("nonce=")[1].split("&")[0]
    state = location.split("state=")[1].split("&")[0]
    claims = {
        "iss": "https://moodle.test",
        "aud": "client-1",
        "sub": "learner-subject",
        "nonce": nonce,
        "https://purl.imsglobal.org/spec/lti/claim/message_type": "LtiResourceLinkRequest",
        "https://purl.imsglobal.org/spec/lti/claim/version": "1.3.0",
        "https://purl.imsglobal.org/spec/lti/claim/deployment_id": "42",
        "https://purl.imsglobal.org/spec/lti/claim/target_link_uri": "http://testserver/lti/launch",
        "https://purl.imsglobal.org/spec/lti/claim/resource_link": {"id": "resource-1"},
        "https://purl.imsglobal.org/spec/lti/claim/roles": [
            "http://purl.imsglobal.org/vocab/lis/v2/membership#Learner"
        ],
        "https://purl.imsglobal.org/spec/lti/claim/context": {
            "id": "course-9",
            "label": "DA101",
            "title": "Introduction to Data Analytics",
        },
    }
    import time

    now = int(time.time())
    claims["iat"] = now
    claims["exp"] = now + 300
    token = jwt.encode(claims, private, algorithm="RS256", headers={"kid": "platform-1"})
    launched = client.post("/lti/launch", data={"id_token": token, "state": state}, follow_redirects=False)
    assert launched.status_code == 303, launched.text
    assert "ticket=" in launched.headers["location"]
    replay = client.post("/lti/launch", data={"id_token": token, "state": state}, follow_redirects=False)
    assert replay.status_code == 400
    assert "nonce" in replay.text or "state" in replay.text
    lti_protocol.set_jwks_fetcher(None)
