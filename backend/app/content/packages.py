"""LearnOps content package validation.

Imported documents are data. They are not executed. HTML is reduced to plain text.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

ALLOWED_TYPES = {"lesson", "knowledge_check", "graded_assessment", "case_study", "reflection"}
QUESTION_TYPES = {"single", "multiple", "true_false", "short", "numerical"}
PACKAGE_VERSION = 1


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = False

    def handle_starttag(self, tag, attrs) -> None:
        if tag in {"script", "style"}:
            self._skip = True

    def handle_endtag(self, tag) -> None:
        if tag in {"script", "style"}:
            self._skip = False

    def handle_data(self, data) -> None:
        if not self._skip:
            self.parts.append(data)


def plain_text(value: str) -> str:
    parser = _TextExtractor()
    parser.feed(value)
    parser.close()
    text = " ".join(part.strip() for part in parser.parts if part.strip())
    return re.sub(r"\s+", " ", text).strip()


def validate_package(document: dict) -> list[str]:
    errors: list[str] = []
    if document.get("format") != "learnops-activity":
        errors.append("The file format must be learnops-activity.")
    if document.get("format_version") != PACKAGE_VERSION:
        errors.append("Unsupported content format version.")
    activity = document.get("activity")
    if not isinstance(activity, dict):
        return errors + ["The activity object is missing."]
    if not str(activity.get("title", "")).strip():
        errors.append("A title is required.")
    if activity.get("type") not in ALLOWED_TYPES:
        errors.append("The activity type is not supported.")
    objectives = activity.get("learning_objectives") or []
    if not objectives:
        errors.append("At least one learning objective is required.")
    sections = activity.get("sections") or []
    for index, section in enumerate(sections):
        if not section.get("title"):
            errors.append(f"Section {index + 1} is missing a title.")
        for block in section.get("blocks") or []:
            if block.get("type") == "image" and not block.get("alt"):
                errors.append(f"Section {index + 1} has an image without alt text.")
    questions = activity.get("questions") or []
    if activity.get("type") in {"knowledge_check", "graded_assessment", "case_study"} and not questions:
        errors.append("This activity type needs at least one question.")
    seen: set[str] = set()
    for question in questions:
        qid = str(question.get("id", ""))
        if not qid or qid in seen:
            errors.append("Each question needs a unique id.")
        seen.add(qid)
        if question.get("type") not in QUESTION_TYPES:
            errors.append(f"Question {qid or '?'} has an unsupported type.")
        if not str(question.get("prompt", "")).strip():
            errors.append(f"Question {qid or '?'} is missing a prompt.")
        if question.get("type") in {"single", "multiple", "true_false"}:
            options = question.get("options") or []
            if len(options) < 2:
                errors.append(f"Question {qid} needs at least two options.")
            if not question.get("correct"):
                errors.append(f"Question {qid} is missing a correct answer.")
        if question.get("type") == "short" and not question.get("accepted"):
            errors.append(f"Question {qid} is missing accepted answers.")
        if question.get("type") == "numerical" and "expected" not in question:
            errors.append(f"Question {qid} is missing an expected number.")
    prerequisites = document.get("prerequisites") or []
    if any(not item.get("activity_slug") for item in prerequisites):
        errors.append("A prerequisite is missing an activity slug.")
    return errors


def sanitise_package(document: dict) -> dict:
    activity = document["activity"]
    for section in activity.get("sections") or []:
        cleaned = []
        for block in section.get("blocks") or []:
            if block.get("type") == "html":
                cleaned.append({"type": "paragraph", "text": plain_text(block.get("html", ""))})
            else:
                if "text" in block:
                    block = {**block, "text": plain_text(str(block["text"]))}
                cleaned.append(block)
        section["blocks"] = cleaned
    return document
