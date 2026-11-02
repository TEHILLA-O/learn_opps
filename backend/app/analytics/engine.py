"""Learning analytics calculated from stored records.

Every metric names its numerator, denominator, population, and source.
Low scores are described as assessment outcomes, not as judgements of ability.
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    ActivityDefinition,
    AssessmentAttempt,
    AssessmentResponse,
    CourseMembership,
    GradeSyncJob,
    LaunchAudit,
    LearnerProgress,
    LearningEventOutbox,
    LearningObjective,
    ObjectiveAlignment,
)


def _window(days: int | None) -> datetime | None:
    if not days:
        return None
    return datetime.now(timezone.utc) - timedelta(days=days)


def course_metrics(session: Session, course_id: str, days: int | None = None) -> dict:
    memberships = session.scalars(
        select(CourseMembership).where(
            CourseMembership.course_id == course_id,
            CourseMembership.role == "learner",
            CourseMembership.status == "Active",
        )
    ).all()
    learner_ids = [row.user_id for row in memberships]
    enrolled = len(learner_ids)
    since = _window(days)
    launch_query = select(LaunchAudit.user_id).where(
        LaunchAudit.course_id == course_id,
        LaunchAudit.success.is_(True),
        LaunchAudit.message_type.in_(["LtiResourceLinkRequest", "LtiDeepLinkingRequest"]),
    )
    if since:
        launch_query = launch_query.where(LaunchAudit.created_at >= since)
    launched = set(session.scalars(launch_query).all())
    launched &= set(learner_ids)

    required = session.scalars(
        select(ActivityDefinition).where(
            ActivityDefinition.course_id == course_id,
            ActivityDefinition.status == "published",
            ActivityDefinition.required.is_(True),
        )
    ).all()
    required_ids = [row.id for row in required]
    progress_rows = []
    if learner_ids and required_ids:
        query = select(LearnerProgress).where(
            LearnerProgress.course_id == course_id,
            LearnerProgress.user_id.in_(learner_ids),
            LearnerProgress.activity_id.in_(required_ids),
        )
        progress_rows = session.scalars(query).all()
    completed_pairs = {(row.user_id, row.activity_id) for row in progress_rows if row.completed}
    completion_numerator = len(completed_pairs)
    completion_denominator = enrolled * len(required_ids)

    fully_complete = 0
    for learner_id in learner_ids:
        if required_ids and all((learner_id, activity_id) in completed_pairs for activity_id in required_ids):
            fully_complete += 1

    attempt_query = select(AssessmentAttempt).where(
        AssessmentAttempt.course_id == course_id,
        AssessmentAttempt.state == "graded",
        AssessmentAttempt.user_id.in_(learner_ids or ["__none__"]),
    )
    if since:
        attempt_query = attempt_query.where(AssessmentAttempt.submitted_at >= since)
    attempts = session.scalars(attempt_query).all()
    ratios = [float(row.normalised_score) for row in attempts if row.normalised_score is not None]
    passed = sum(1 for row in attempts if row.passed)
    active = set()
    if since:
        active = {
            row.user_id
            for row in progress_rows
            if row.updated_at and _aware(row.updated_at) >= since
        }
    else:
        active = {row.user_id for row in progress_rows if row.state != "not_started"}

    sync_rows = session.scalars(
        select(GradeSyncJob).where(GradeSyncJob.course_id == course_id)
    ).all()
    verified = sum(1 for row in sync_rows if row.verification_source in {"ags_readback", "ags_accepted"})
    outbox = session.scalars(
        select(LearningEventOutbox).where(LearningEventOutbox.course_id == course_id)
    ).all()
    forwarded = [row for row in outbox if row.status != "not_sent"]
    delivered = sum(1 for row in forwarded if row.status == "delivered")
    outbox_for_rate = forwarded

    return {
        "enrolled_learners": {
            "value": enrolled,
            "definition": "Active learner memberships.",
            "source": "course_memberships",
            "sample_size": enrolled,
        },
        "learners_launched": metric(
            len(launched),
            enrolled,
            "Distinct learners with a successful LTI launch audit in the period.",
            "launch_audits",
            enrolled,
        ),
        "active_participants": metric(
            len(active),
            enrolled,
            "Learners with progress updated in the selected window. An open tab is not counted.",
            "learner_progress",
            enrolled,
        ),
        "activity_completion_count": metric(
            completion_numerator,
            completion_denominator,
            "Required published activity completions across enrolled learners.",
            "learner_progress",
            enrolled,
        ),
        "completion_rate": metric(
            fully_complete,
            enrolled,
            "Learners who completed every required published activity, divided by active learner enrolments.",
            "learner_progress",
            enrolled,
        ),
        "assessment_attempt_count": {
            "value": len(attempts),
            "definition": "Graded attempts in the period. Reattempts are separate attempts; delivery retries are not.",
            "source": "assessment_attempts",
            "sample_size": len(attempts),
        },
        "average_score": _average(ratios),
        "median_score": _median(ratios),
        "pass_rate": metric(
            passed,
            len(attempts),
            "Graded attempts at or above the attempt's pass threshold, divided by graded attempts.",
            "assessment_attempts",
            len(attempts),
        ),
        "grade_sync_coverage": metric(
            verified,
            len(sync_rows),
            "Grade sync jobs with a remote acceptance or read-back, divided by grade sync jobs. Synthetic demonstration rows are excluded from the verified count.",
            "grade_sync_jobs",
            len(sync_rows),
        ),
        "xapi_delivery_success_rate": metric(
            delivered,
            len(outbox_for_rate),
            "Delivered statements divided by statements that LearnOps attempted to forward. Historical demonstration events marked not_sent are excluded. Retries do not create extra events.",
            "learning_event_outbox",
            len(outbox_for_rate),
        ),
        "xapi_not_forwarded": len(outbox) - len(outbox_for_rate),
        "population": "Active learner memberships in this course.",
        "period_days": days,
    }


def metric(numerator: int, denominator: int, definition: str, source: str, sample_size: int) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "ratio": (numerator / denominator) if denominator else None,
        "definition": definition,
        "source": source,
        "sample_size": sample_size,
    }


def _average(ratios: list[float]) -> dict:
    value = statistics.fmean(ratios) if ratios else None
    return {
        "value": value,
        "sample_size": len(ratios),
        "definition": "Arithmetic mean of normalised scores on graded attempts. Empty when there are no attempts.",
        "source": "assessment_attempts",
    }


def _median(ratios: list[float]) -> dict:
    value = statistics.median(ratios) if ratios else None
    return {
        "value": value,
        "sample_size": len(ratios),
        "definition": "Median normalised score on graded attempts.",
        "source": "assessment_attempts",
    }


def question_analysis(session: Session, activity_id: str) -> dict:
    attempts = session.scalars(
        select(AssessmentAttempt).where(
            AssessmentAttempt.activity_id == activity_id,
            AssessmentAttempt.state == "graded",
        )
    ).all()
    attempt_ids = [row.id for row in attempts]
    responses = []
    if attempt_ids:
        responses = session.scalars(
            select(AssessmentResponse).where(AssessmentResponse.attempt_id.in_(attempt_ids))
        ).all()
    by_question: dict[str, list[AssessmentResponse]] = {}
    for response in responses:
        by_question.setdefault(response.question_id, []).append(response)
    questions = []
    insights = []
    for question_id, rows in sorted(by_question.items()):
        total = len(rows)
        incorrect = sum(1 for row in rows if row.correct is False)
        correct = sum(1 for row in rows if row.correct is True)
        counter: Counter[str] = Counter()
        for row in rows:
            if row.correct:
                continue
            payload = row.response or {}
            if "selected" in payload:
                counter[", ".join(payload["selected"])] += 1
            elif "text" in payload:
                counter[str(payload["text"]).strip().casefold()[:80]] += 1
            elif "number" in payload:
                counter[str(payload["number"])] += 1
        common = []
        if total >= 5:
            common = [
                {"value": value, "count": count}
                for value, count in counter.most_common(3)
                if count >= 2
            ]
        rate = (incorrect / total) if total else None
        questions.append(
            {
                "question_id": question_id,
                "attempts": total,
                "correct": correct,
                "incorrect": incorrect,
                "incorrect_rate": rate,
                "common_incorrect": common,
                "definition": "Incorrect responses divided by graded responses for this question.",
            }
        )
        if total >= 8 and rate is not None and rate >= 0.5:
            percent = round(rate * 100)
            insights.append(
                {
                    "tone": "observation",
                    "text": (
                        f"Question {question_id} was answered incorrectly in {percent}% of {total} submitted attempts."
                    ),
                    "caution": "This describes the response pattern. It does not establish why learners answered that way.",
                }
            )
    ratios = [float(row.normalised_score) for row in attempts if row.normalised_score is not None]
    distribution = _distribution(ratios)
    return {
        "attempt_count": len(attempts),
        "score_distribution": distribution,
        "questions": questions,
        "insights": insights,
        "sample_size": len(attempts),
    }


def _distribution(ratios: list[float]) -> list[dict]:
    bins = [(0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.0001)]
    labels = ["0–19%", "20–39%", "40–59%", "60–79%", "80–100%"]
    counts = []
    for (low, high), label in zip(bins, labels, strict=True):
        count = sum(1 for value in ratios if low <= value < high or (label == "80–100%" and value == 1))
        # The upper bound of the last bin includes 1.0 via 1.0001.
        counts.append({"label": label, "count": count})
    # Recompute cleanly to avoid the double condition.
    counts = []
    for index, ((low, high), label) in enumerate(zip(bins, labels, strict=True)):
        if index == len(bins) - 1:
            count = sum(1 for value in ratios if low <= value <= 1)
        else:
            count = sum(1 for value in ratios if low <= value < high)
        counts.append({"label": label, "count": count})
    return counts


def objective_matrix(session: Session, course_id: str) -> list[dict]:
    objectives = session.scalars(
        select(LearningObjective)
        .where(LearningObjective.course_id == course_id)
        .order_by(LearningObjective.position)
    ).all()
    rows = []
    for objective in objectives:
        alignments = session.scalars(
            select(ObjectiveAlignment).where(ObjectiveAlignment.objective_id == objective.id)
        ).all()
        activity_ids = [item.activity_id for item in alignments]
        ratios: list[float] = []
        if activity_ids:
            attempts = session.scalars(
                select(AssessmentAttempt).where(
                    AssessmentAttempt.activity_id.in_(activity_ids),
                    AssessmentAttempt.state == "graded",
                )
            ).all()
            ratios = [float(item.normalised_score) for item in attempts if item.normalised_score is not None]
        rows.append(
            {
                "objective_id": objective.id,
                "code": objective.code,
                "statement": objective.statement,
                "aligned_activities": len(activity_ids),
                "graded_attempts": len(ratios),
                "mean_score": statistics.fmean(ratios) if ratios else None,
                "definition": "Mean normalised score of graded attempts on activities aligned to this objective.",
            }
        )
    return rows


def stage_flow(session: Session, course_id: str) -> dict:
    """Counts learners moving along explicit prerequisite edges.

    A learner is in 'continued' when both activities are completed, and in
    'stopped' when the earlier activity is completed and the later one is not.
    Edges that are not stored prerequisites are omitted.
    """
    from app.models import ActivityPrerequisite

    activities = {
        row.id: row
        for row in session.scalars(
            select(ActivityDefinition).where(
                ActivityDefinition.course_id == course_id,
                ActivityDefinition.status == "published",
            )
        ).all()
    }
    prereqs = session.scalars(
        select(ActivityPrerequisite).where(ActivityPrerequisite.activity_id.in_(activities.keys() or ["__none__"]))
    ).all()
    learners = [
        row.user_id
        for row in session.scalars(
            select(CourseMembership).where(
                CourseMembership.course_id == course_id,
                CourseMembership.role == "learner",
                CourseMembership.status == "Active",
            )
        ).all()
    ]
    progress = {
        (row.user_id, row.activity_id): row
        for row in session.scalars(
            select(LearnerProgress).where(LearnerProgress.course_id == course_id)
        ).all()
    }
    edges = []
    for link in prereqs:
        if link.activity_id not in activities or link.prerequisite_activity_id not in activities:
            continue
        continued = 0
        stopped = 0
        not_reached = 0
        for learner_id in learners:
            before = progress.get((learner_id, link.prerequisite_activity_id))
            after = progress.get((learner_id, link.activity_id))
            before_done = bool(before and before.completed)
            after_done = bool(after and after.completed)
            if before_done and after_done:
                continued += 1
            elif before_done and not after_done:
                stopped += 1
            else:
                not_reached += 1
        edges.append(
            {
                "source": link.prerequisite_activity_id,
                "source_title": activities[link.prerequisite_activity_id].title,
                "target": link.activity_id,
                "target_title": activities[link.activity_id].title,
                "continued": continued,
                "stopped_after_source": stopped,
                "not_reached": not_reached,
                "population": len(learners),
            }
        )
    return {
        "definition": (
            "continued counts learners with both activities completed. "
            "stopped_after_source counts learners who completed the prerequisite and have not completed the next activity. "
            "The population is active learner enrolments. These are progress states, not evidence of why a learner stopped."
        ),
        "edges": edges,
        "reconciles_to": len(learners),
    }


def module_comparison(session: Session, course_id: str) -> list[dict]:
    activities = session.scalars(
        select(ActivityDefinition).where(
            ActivityDefinition.course_id == course_id,
            ActivityDefinition.status == "published",
            ActivityDefinition.required.is_(True),
        )
    ).all()
    enrolled = session.scalar(
        select(func.count())
        .select_from(CourseMembership)
        .where(
            CourseMembership.course_id == course_id,
            CourseMembership.role == "learner",
            CourseMembership.status == "Active",
        )
    ) or 0
    modules: dict[str, list[ActivityDefinition]] = {}
    for activity in activities:
        modules.setdefault(activity.module_title or "Course", []).append(activity)
    rows = []
    for name, items in modules.items():
        completed = 0
        possible = enrolled * len(items)
        if items:
            ids = [item.id for item in items]
            completed = session.scalar(
                select(func.count())
                .select_from(LearnerProgress)
                .where(
                    LearnerProgress.activity_id.in_(ids),
                    LearnerProgress.completed.is_(True),
                )
            ) or 0
        rows.append(
            {
                "module": name,
                "required_activities": len(items),
                "numerator": completed,
                "denominator": possible,
                "ratio": (completed / possible) if possible else None,
                "sample_size": enrolled,
                "definition": "Completed required activities in the module divided by enrolments times required activities.",
            }
        )
    return rows


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value
