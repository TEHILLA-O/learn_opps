"""Grading rules. The browser is not the authority."""

from decimal import Decimal

import pytest

from app.assessments import (
    ResponseFormatError,
    grade_assessment,
    grade_question,
    normalise_text,
    public_questions,
)


def single():
    return {
        "id": "q1",
        "type": "single",
        "prompt": "Pick one",
        "options": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}],
        "correct": ["b"],
        "max_marks": 2,
        "feedback_correct": "yes",
        "feedback_incorrect": "no",
    }


def test_single_choice_and_zero_score():
    wrong = grade_question(single(), {"selected": ["a"]})
    assert wrong.awarded == Decimal("0")
    assert wrong.correct is False
    right = grade_question(single(), {"selected": ["b"]})
    assert right.awarded == Decimal("2.0000")


def test_partial_credit_without_negative_marking():
    question = {
        "id": "q2",
        "type": "multiple",
        "prompt": "Pick both",
        "options": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}, {"id": "c", "text": "C"}],
        "correct": ["a", "b"],
        "max_marks": 2,
        "partial_credit": True,
        "negative_marking": False,
        "feedback_correct": "yes",
        "feedback_incorrect": "no",
        "feedback_partial": "part",
    }
    partial = grade_question(question, {"selected": ["a", "c"]})
    assert partial.awarded == Decimal("1.0000")
    assert partial.correct is False
    assert "part" in partial.feedback
    full = grade_question(question, {"selected": ["b", "a"]})
    assert full.correct is True
    assert full.awarded == Decimal("2.0000")


def test_negative_marking_is_clamped_at_zero():
    question = {
        "id": "q2",
        "type": "multiple",
        "prompt": "Pick",
        "options": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}],
        "correct": ["a"],
        "max_marks": 1,
        "partial_credit": True,
        "negative_marking": True,
        "feedback_correct": "yes",
        "feedback_incorrect": "no",
    }
    graded = grade_question(question, {"selected": ["b"]})
    assert graded.awarded == Decimal("0")


def test_short_and_numerical():
    short = {
        "id": "s",
        "type": "short",
        "prompt": "Name",
        "accepted": ["The Period Covered"],
        "max_marks": 1,
        "feedback_correct": "yes",
        "feedback_incorrect": "no",
    }
    assert normalise_text("  the   period covered. ") == "the period covered"
    assert grade_question(short, {"text": "The period covered."}).correct is True
    number = {
        "id": "n",
        "type": "numerical",
        "prompt": "Rate",
        "expected": 32,
        "tolerance": 0.2,
        "max_marks": 1,
        "feedback_correct": "yes",
        "feedback_incorrect": "no",
    }
    assert grade_question(number, {"number": "32,1"}).correct is True
    assert grade_question(number, {"number": 40}).correct is False
    with pytest.raises(ResponseFormatError):
        grade_question(number, {"number": "many"})


def test_pass_threshold_boundary_and_hidden_keys():
    questions = [single()]
    failed = grade_assessment(questions, {"q1": {"selected": ["a"]}}, 0.6)
    assert failed.passed is False
    assert failed.normalised == Decimal("0")
    passed = grade_assessment(questions, {"q1": {"selected": ["b"]}}, 1)
    assert passed.passed is True
    published = public_questions(questions)
    assert "correct" not in published[0]
    assert "feedback_correct" not in published[0]
