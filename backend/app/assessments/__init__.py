"""Deterministic assessment grading.

Scores are calculated on the server. The browser never supplies the authoritative result.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal


class ResponseFormatError(ValueError):
    pass


def _decimal(value: float | int | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _ratio(raw: Decimal, maximum: Decimal) -> Decimal:
    if maximum == 0:
        return Decimal("0")
    return (raw / maximum).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def normalise_text(value: str) -> str:
    text = value.strip().casefold()
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[.?!]+$", "", text).strip()
    return text


def parse_number(value: object) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ResponseFormatError("A numeric answer is required.")
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    text = str(value).strip().replace(" ", "")
    if text.count(",") == 1 and text.count(".") == 0:
        text = text.replace(",", ".")
    try:
        return Decimal(text)
    except Exception as exc:
        raise ResponseFormatError("Enter a number, using digits and an optional decimal point.") from exc


@dataclass
class QuestionGrade:
    question_id: str
    awarded: Decimal
    maximum: Decimal
    correct: bool
    feedback: str
    response: dict


@dataclass
class AssessmentGrade:
    raw_score: Decimal
    max_score: Decimal
    normalised: Decimal
    passed: bool
    pass_threshold: Decimal
    questions: list[QuestionGrade] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "raw_score": float(self.raw_score),
            "max_score": float(self.max_score),
            "normalised": float(self.normalised),
            "passed": self.passed,
            "pass_threshold": float(self.pass_threshold),
            "questions": [
                {
                    "question_id": item.question_id,
                    "awarded": float(item.awarded),
                    "maximum": float(item.maximum),
                    "correct": item.correct,
                    "feedback": item.feedback,
                }
                for item in self.questions
            ],
        }


def _choice_ids(response: dict) -> list[str]:
    selected = response.get("selected")
    if selected is None and "value" in response:
        selected = response["value"]
    if isinstance(selected, str):
        selected = [selected]
    if not isinstance(selected, list) or not all(isinstance(item, str) for item in selected):
        raise ResponseFormatError("Choose at least one option.")
    return selected


def grade_question(question: dict, response: dict) -> QuestionGrade:
    qtype = question["type"]
    maximum = _decimal(question.get("max_marks", 1))
    qid = question["id"]
    if qtype in {"single", "true_false"}:
        selected = _choice_ids(response)
        if len(selected) != 1:
            raise ResponseFormatError("Select one answer.")
        correct_ids = [str(item) for item in question["correct"]]
        ok = selected == correct_ids or selected[0] in correct_ids and len(correct_ids) == 1
        # Exact single match.
        ok = selected[0] == correct_ids[0]
        awarded = maximum if ok else Decimal("0")
        feedback = question["feedback_correct"] if ok else question["feedback_incorrect"]
        return QuestionGrade(qid, awarded, maximum, ok, feedback, {"selected": selected})

    if qtype == "multiple":
        selected = set(_choice_ids(response))
        if not selected:
            raise ResponseFormatError("Select at least one answer.")
        option_ids = {option["id"] for option in question.get("options", [])}
        if not selected.issubset(option_ids):
            raise ResponseFormatError("The response contains an unknown option.")
        correct = set(question["correct"])
        if question.get("partial_credit"):
            if not correct:
                awarded = Decimal("0")
            else:
                unit = maximum / Decimal(len(correct))
                awarded = unit * len(selected & correct)
                if question.get("negative_marking"):
                    awarded -= unit * len(selected - correct)
                if awarded < 0:
                    awarded = Decimal("0")
                if awarded > maximum:
                    awarded = maximum
            awarded = _decimal(awarded)
        else:
            awarded = maximum if selected == correct else Decimal("0")
        ok = selected == correct
        feedback = question["feedback_correct"] if ok else question["feedback_incorrect"]
        if question.get("partial_credit") and Decimal("0") < awarded < maximum:
            feedback = question.get("feedback_partial") or "Part of the answer matched the marking guide."
        return QuestionGrade(qid, awarded, maximum, ok, feedback, {"selected": sorted(selected)})

    if qtype == "short":
        text = response.get("text", response.get("value"))
        if not isinstance(text, str) or not text.strip():
            raise ResponseFormatError("Enter a short answer.")
        normalised = normalise_text(text)
        accepted = [normalise_text(item) for item in question.get("accepted", [])]
        ok = normalised in accepted
        awarded = maximum if ok else Decimal("0")
        feedback = question["feedback_correct"] if ok else question["feedback_incorrect"]
        return QuestionGrade(qid, awarded, maximum, ok, feedback, {"text": text})

    if qtype == "numerical":
        number = parse_number(response.get("number", response.get("value")))
        expected = Decimal(str(question["expected"]))
        tolerance = Decimal(str(question.get("tolerance", 0)))
        ok = abs(number - expected) <= tolerance
        awarded = maximum if ok else Decimal("0")
        feedback = question["feedback_correct"] if ok else question["feedback_incorrect"]
        return QuestionGrade(qid, awarded, maximum, ok, feedback, {"number": str(number)})

    raise ResponseFormatError(f"Unsupported question type: {qtype}")


def grade_assessment(questions: list[dict], responses: dict[str, dict], pass_threshold: float) -> AssessmentGrade:
    graded = [grade_question(question, responses.get(question["id"], {})) for question in questions]
    raw = sum((item.awarded for item in graded), Decimal("0"))
    maximum = sum((item.maximum for item in graded), Decimal("0"))
    raw = _decimal(raw)
    maximum = _decimal(maximum)
    normalised = _ratio(raw, maximum)
    threshold = Decimal(str(pass_threshold)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    return AssessmentGrade(
        raw_score=raw,
        max_score=maximum,
        normalised=normalised,
        passed=normalised >= threshold,
        pass_threshold=threshold,
        questions=graded,
    )


def public_questions(questions: list[dict]) -> list[dict]:
    """Student payload. Answer keys and marking rules stay on the server."""
    hidden = {
        "correct",
        "accepted",
        "expected",
        "tolerance",
        "feedback_correct",
        "feedback_incorrect",
        "feedback_partial",
        "negative_marking",
        "partial_credit",
    }
    published = []
    for question in questions:
        item = {key: value for key, value in question.items() if key not in hidden}
        if "options" in item:
            item["options"] = [
                {"id": option["id"], "text": option["text"]} for option in item["options"]
            ]
        published.append(item)
    return published
