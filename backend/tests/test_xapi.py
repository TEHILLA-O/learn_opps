"""xAPI statement shape and stable identifiers."""

from app.xapi.statements import build_statement, statement_id_for, validate_statement


def test_statement_is_stable_and_valid():
    first = statement_id_for("learner:quiz:passed")
    assert first == statement_id_for("learner:quiz:passed")
    statement = build_statement(
        event_key="learner:quiz:passed",
        verb_key="passed",
        actor_home_page="https://lms.example",
        actor_name="subject-1",
        activity_iri="https://learnops.local/activities/quiz",
        activity_name="Quiz",
        activity_type="graded_assessment",
        result={"score": {"raw": 0, "min": 0, "max": 5, "scaled": 0}, "success": False, "completion": True},
        course_iri="https://learnops.local/courses/da101",
        registration=first,
    )
    assert validate_statement(statement) == []
    assert statement["verb"]["id"] == "http://adlnet.gov/expapi/verbs/passed"
    assert statement["actor"]["account"]["name"] == "subject-1"
    assert "mbox" not in statement["actor"]


def test_invalid_scaled_score_is_rejected():
    statement = build_statement(
        event_key="bad",
        verb_key="completed",
        actor_home_page="https://lms.example",
        actor_name="subject-1",
        activity_iri="https://learnops.local/activities/quiz",
        activity_name="Quiz",
        activity_type="lesson",
    )
    statement["result"] = {"score": {"scaled": 2}}
    assert any("scaled" in error for error in validate_statement(statement))
