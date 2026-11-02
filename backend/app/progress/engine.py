"""Course progress from explicit completion rules.

Completion and mastery are separate. Optional activities are excluded from the
required-progress denominator.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    ActivityCheckpoint,
    ActivityDefinition,
    ActivityPrerequisite,
    ActivityVersion,
    AssessmentAttempt,
    LearnerProgress,
    utcnow,
)

LOCKED = "locked"
NOT_STARTED = "not_started"
IN_PROGRESS = "in_progress"
COMPLETED = "completed"
NEEDS_ATTENTION = "needs_attention"
UNAVAILABLE = "unavailable"


@dataclass
class ProgressSnapshot:
    state: str
    completed: bool
    mastered: bool
    score_ratio: float | None
    detail: str


def activity_settings(version: ActivityVersion) -> dict:
    content = version.content or {}
    return content.get("settings") or {}


def completion_rule(version: ActivityVersion) -> dict:
    content = version.content or {}
    return content.get("completion") or {"type": "viewed"}


def evaluate_activity(
    session: Session,
    user_id: str,
    activity: ActivityDefinition,
    version: ActivityVersion,
) -> ProgressSnapshot:
    rule = completion_rule(version)
    rule_type = rule.get("type", "assessment_submitted")
    checkpoints = session.scalars(
        select(ActivityCheckpoint).where(
            ActivityCheckpoint.user_id == user_id,
            ActivityCheckpoint.activity_version_id == version.id,
        )
    ).all()
    done_sections = {row.section_id for row in checkpoints}
    attempts = session.scalars(
        select(AssessmentAttempt)
        .where(
            AssessmentAttempt.user_id == user_id,
            AssessmentAttempt.activity_id == activity.id,
            AssessmentAttempt.state == "graded",
        )
        .order_by(AssessmentAttempt.attempt_number.desc())
    ).all()
    best = None
    if attempts:
        best = max(attempts, key=lambda row: float(row.normalised_score or 0))
    score_ratio = float(best.normalised_score) if best and best.normalised_score is not None else None
    mastered = bool(best and best.passed)

    if rule_type == "sections":
        required = rule.get("required_sections") or [
            section["id"] for section in (version.content or {}).get("sections", [])
        ]
        if not required:
            return ProgressSnapshot(NOT_STARTED, False, False, score_ratio, "No sections are configured.")
        if not done_sections:
            return ProgressSnapshot(NOT_STARTED, False, False, score_ratio, "No sections are complete.")
        if set(required).issubset(done_sections):
            return ProgressSnapshot(COMPLETED, True, mastered, score_ratio, "Required sections are complete.")
        return ProgressSnapshot(IN_PROGRESS, False, False, score_ratio, "Some required sections remain.")

    if rule_type == "checkpoint_submitted":
        if best is None:
            return ProgressSnapshot(NOT_STARTED, False, False, None, "The checkpoint has not been submitted.")
        return ProgressSnapshot(
            COMPLETED, True, mastered, score_ratio, "The checkpoint has been submitted."
        )

    if rule_type == "min_score":
        threshold = float(rule.get("min_score_ratio", activity_settings(version).get("pass_threshold", 0.6)))
        if best is None:
            return ProgressSnapshot(NOT_STARTED, False, False, None, "No graded attempt has been submitted.")
        if score_ratio is not None and score_ratio >= threshold:
            return ProgressSnapshot(COMPLETED, True, True, score_ratio, "The passing score has been reached.")
        return ProgressSnapshot(
            NEEDS_ATTENTION,
            False,
            False,
            score_ratio,
            "A submitted attempt is below the score required for completion.",
        )

    # assessment_submitted: completion does not require mastery.
    if best is None:
        started = session.scalar(
            select(AssessmentAttempt.id).where(
                AssessmentAttempt.user_id == user_id,
                AssessmentAttempt.activity_id == activity.id,
            )
        )
        if started:
            return ProgressSnapshot(IN_PROGRESS, False, False, None, "An attempt is in progress.")
        return ProgressSnapshot(NOT_STARTED, False, False, None, "The assessment has not been submitted.")
    return ProgressSnapshot(
        COMPLETED,
        True,
        mastered,
        score_ratio,
        "Submitted. Mastery is recorded separately from completion.",
    )


def prerequisites_met(session: Session, user_id: str, activity_id: str) -> tuple[bool, list[str]]:
    rows = session.scalars(
        select(ActivityPrerequisite).where(ActivityPrerequisite.activity_id == activity_id)
    ).all()
    blocking: list[str] = []
    for row in rows:
        progress = session.scalar(
            select(LearnerProgress).where(
                LearnerProgress.user_id == user_id,
                LearnerProgress.activity_id == row.prerequisite_activity_id,
            )
        )
        required_mastery = row.rule == "mastered"
        ok = bool(progress and (progress.mastered if required_mastery else progress.completed))
        if not ok:
            blocking.append(row.prerequisite_activity_id)
    return (not blocking, blocking)


def recompute_progress(
    session: Session,
    user_id: str,
    activity: ActivityDefinition,
    version: ActivityVersion,
    origin: str = "live",
) -> LearnerProgress:
    snapshot = evaluate_activity(session, user_id, activity, version)
    progress = session.scalar(
        select(LearnerProgress).where(
            LearnerProgress.user_id == user_id,
            LearnerProgress.activity_id == activity.id,
        )
    )
    if progress is None:
        progress = LearnerProgress(
            user_id=user_id,
            course_id=activity.course_id,
            activity_id=activity.id,
            data_origin=origin,
        )
        session.add(progress)
    if snapshot.state != NOT_STARTED and progress.started_at is None:
        progress.started_at = utcnow()
    progress.activity_version_id = version.id
    progress.state = snapshot.state
    progress.completed = snapshot.completed
    progress.mastered = snapshot.mastered
    progress.score_ratio = snapshot.score_ratio
    progress.updated_at = utcnow()
    if snapshot.completed and progress.completed_at is None:
        progress.completed_at = utcnow()
    if not snapshot.completed:
        progress.completed_at = None
    return progress


def course_progress_summary(session: Session, course_id: str, user_id: str) -> dict:
    activities = session.scalars(
        select(ActivityDefinition)
        .where(
            ActivityDefinition.course_id == course_id,
            ActivityDefinition.status == "published",
        )
        .order_by(ActivityDefinition.position)
    ).all()
    required = [item for item in activities if item.required]
    optional = [item for item in activities if not item.required]
    progress_rows = {
        row.activity_id: row
        for row in session.scalars(
            select(LearnerProgress).where(
                LearnerProgress.course_id == course_id,
                LearnerProgress.user_id == user_id,
            )
        ).all()
    }
    completed_required = [
        item
        for item in required
        if progress_rows.get(item.id) and progress_rows[item.id].completed
    ]
    denominator = len(required)
    numerator = len(completed_required)
    return {
        "metric": "required_activity_completion",
        "numerator": numerator,
        "denominator": denominator,
        "ratio": (numerator / denominator) if denominator else None,
        "definition": (
            "Completed required published activities divided by required published activities. "
            "Optional activities are excluded from both the numerator and the denominator."
        ),
        "optional_completed": sum(
            1 for item in optional if progress_rows.get(item.id) and progress_rows[item.id].completed
        ),
        "optional_total": len(optional),
        "mastered_required": sum(
            1 for item in required if progress_rows.get(item.id) and progress_rows[item.id].mastered
        ),
        "included_population": "the signed-in learner",
        "source": "learner_progress",
    }
