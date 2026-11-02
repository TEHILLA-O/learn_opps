"""Learning, identity, and integration workflows."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.analytics import engine as analytics
from app.assessments import grade_assessment, public_questions
from app.config import get_settings
from app.lti import ags as ags_client
from app.lti import nrps as nrps_client
from app.lti.ags import AgsError
from app.lti.deeplink import build_deep_linking_response
from app.lti.nrps import NrpsUnavailable
from app.lti.protocol import AGS_CLAIM, CLAIM, DL_CLAIM, NRPS_CLAIM
from app.lti.roles import can_author, can_teach, map_roles
from app.models import (
    Accommodation,
    ActiveTimeSample,
    ActivityCheckpoint,
    ActivityDefinition,
    ActivityPrerequisite,
    ActivityVersion,
    AppSession,
    AssessmentAttempt,
    AssessmentResponse,
    CourseContext,
    CourseMembership,
    GradebookLineItem,
    GradeSyncJob,
    GradingResult,
    IntegrationFailure,
    LaunchAudit,
    LaunchTicket,
    LearnerProgress,
    LearningEventOutbox,
    ObjectiveAlignment,
    PlatformRegistration,
    PlatformUserMapping,
    ResourceLink,
    RosterSyncJob,
    ToolUser,
    XapiDeliveryAttempt,
    new_id,
    utcnow,
)
from app.progress.engine import (
    LOCKED,
    course_progress_summary,
    prerequisites_met,
    recompute_progress,
)
from app.security import audit, new_token
from app.xapi.delivery import deliver_statement
from app.xapi.statements import build_statement, score_result, statement_id_for


class DomainError(Exception):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        self.code = code
        self.message = message
        self.status = status
        super().__init__(message)


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def get_user(db: Session, user_id: str) -> ToolUser:
    user = db.get(ToolUser, user_id)
    if user is None:
        raise DomainError("unknown_user", "The user record no longer exists.", 401)
    return user


def membership(db: Session, user_id: str, course_id: str) -> CourseMembership | None:
    return db.scalar(
        select(CourseMembership).where(
            CourseMembership.user_id == user_id,
            CourseMembership.course_id == course_id,
            CourseMembership.status == "Active",
        )
    )


def assert_course_reader(db: Session, user: ToolUser, course_id: str) -> CourseMembership | None:
    if user.primary_role == "administrator":
        return membership(db, user.id, course_id)
    row = membership(db, user.id, course_id)
    if row is None:
        raise DomainError("forbidden", "You do not have access to this course.", 403)
    return row


def assert_course_author(db: Session, user: ToolUser, course_id: str) -> None:
    if user.primary_role == "administrator":
        return
    row = membership(db, user.id, course_id)
    if row is None or not can_author(row.role):
        raise DomainError("forbidden", "Authoring is limited to instructors in this course.", 403)


def assert_course_teacher(db: Session, user: ToolUser, course_id: str) -> None:
    if user.primary_role == "administrator":
        return
    row = membership(db, user.id, course_id)
    if row is None or not can_teach(row.role):
        raise DomainError("forbidden", "Teaching tools are limited to staff in this course.", 403)


def published_version(db: Session, activity: ActivityDefinition) -> ActivityVersion:
    if not activity.current_version_id or activity.status != "published":
        raise DomainError("unpublished", "This activity is not published.", 403)
    version = db.get(ActivityVersion, activity.current_version_id)
    if version is None:
        raise DomainError("missing_version", "The published version is missing.", 404)
    return version


def load_activity(db: Session, activity_id: str) -> ActivityDefinition:
    activity = db.get(ActivityDefinition, activity_id)
    if activity is None:
        raise DomainError("not_found", "The activity was not found.", 404)
    return activity


def learner_activity_view(db: Session, user: ToolUser, activity: ActivityDefinition, preview: bool) -> dict:
    assert_course_reader(db, user, activity.course_id)
    author = False
    try:
        assert_course_author(db, user, activity.course_id)
        author = True
    except DomainError:
        author = user.primary_role == "administrator"
    if activity.status != "published" and not (preview and author):
        raise DomainError("unpublished", "This activity is not available to learners.", 403)
    if preview and author:
        version = db.scalar(
            select(ActivityVersion)
            .where(ActivityVersion.activity_id == activity.id)
            .order_by(ActivityVersion.version_number.desc())
        )
    else:
        version = published_version(db, activity)
    if version is None:
        raise DomainError("missing_version", "This activity has no content version.", 404)
    allowed, blocking = prerequisites_met(db, user.id, activity.id)
    progress = db.scalar(
        select(LearnerProgress).where(
            LearnerProgress.user_id == user.id,
            LearnerProgress.activity_id == activity.id,
        )
    )
    content = version.content or {}
    questions = content.get("questions") or []
    return {
        "activity": _activity_brief(activity),
        "version": {"id": version.id, "number": version.version_number, "title": version.title},
        "description": version.description,
        "sections": content.get("sections") or [],
        "questions": public_questions(questions) if questions else [],
        "settings": {
            "attempt_limit": (content.get("settings") or {}).get("attempt_limit"),
            "pass_threshold": (content.get("settings") or {}).get("pass_threshold"),
            "feedback_policy": (content.get("settings") or {}).get("feedback_policy", "after_submit"),
            "time_limit_minutes": (content.get("settings") or {}).get("time_limit_minutes"),
            "estimated_minutes": activity.estimated_minutes,
        },
        "completion": content.get("completion") or {},
        "resources": content.get("resources") or [],
        "locked": not allowed and not author,
        "blocking_activity_ids": blocking,
        "progress": _progress_brief(progress),
        "preview": bool(preview and author),
    }


def _activity_brief(activity: ActivityDefinition) -> dict:
    return {
        "id": activity.id,
        "course_id": activity.course_id,
        "type": activity.activity_type,
        "title": activity.title,
        "slug": activity.slug,
        "status": activity.status,
        "gradable": activity.gradable,
        "required": activity.required,
        "module_title": activity.module_title,
        "position": activity.position,
        "estimated_minutes": activity.estimated_minutes,
    }


def _progress_brief(progress: LearnerProgress | None) -> dict | None:
    if progress is None:
        return None
    return {
        "state": progress.state,
        "completed": progress.completed,
        "mastered": progress.mastered,
        "score_ratio": float(progress.score_ratio) if progress.score_ratio is not None else None,
    }


def _actor(db: Session, user: ToolUser) -> tuple[str, str]:
    mapping = db.scalar(
        select(PlatformUserMapping).where(PlatformUserMapping.user_id == user.id)
    )
    if mapping:
        platform = db.get(PlatformRegistration, mapping.platform_id)
        if platform:
            return platform.issuer, mapping.subject
    return get_settings().public_base_url.rstrip("/") + "/pseudonyms", user.pseudonym


def enqueue_event(
    db: Session,
    *,
    user: ToolUser,
    verb_key: str,
    event_key: str,
    activity: ActivityDefinition | None,
    course: CourseContext | None,
    result: dict | None = None,
    origin: str = "live",
    registration: str | None = None,
) -> LearningEventOutbox:
    existing = db.scalar(select(LearningEventOutbox).where(LearningEventOutbox.event_key == event_key))
    if existing:
        return existing
    home, name = _actor(db, user)
    settings = get_settings()
    activity_iri = (
        f"{settings.public_base_url.rstrip('/')}/activities/{activity.id}"
        if activity
        else f"{settings.public_base_url.rstrip('/')}/events/{event_key}"
    )
    course_iri = None
    if course:
        course_iri = f"{settings.public_base_url.rstrip('/')}/courses/{course.id}"
    statement = build_statement(
        event_key=event_key,
        verb_key=verb_key,
        actor_home_page=home,
        actor_name=name,
        activity_iri=activity_iri,
        activity_name=activity.title if activity else verb_key,
        activity_type=activity.activity_type if activity else "lesson",
        result=result,
        course_iri=course_iri,
        registration=registration,
    )
    # Keep the id stable even if build_statement is called again for the same key.
    statement["id"] = statement_id_for(event_key)
    row = LearningEventOutbox(
        statement_id=statement["id"],
        user_id=user.id,
        course_id=course.id if course else None,
        activity_id=activity.id if activity else None,
        verb_key=verb_key,
        event_key=event_key,
        payload=statement,
        status="pending",
        data_origin=origin,
    )
    db.add(row)
    db.flush()
    return row


def complete_section(db: Session, user: ToolUser, activity_id: str, section_id: str) -> dict:
    activity = load_activity(db, activity_id)
    assert_course_reader(db, user, activity.course_id)
    version = published_version(db, activity)
    allowed, blocking = prerequisites_met(db, user.id, activity.id)
    if not allowed:
        raise DomainError("locked", "Finish the prerequisite activities first.", 409)
    sections = {section["id"] for section in (version.content or {}).get("sections", [])}
    if section_id not in sections:
        raise DomainError("unknown_section", "That section is not part of this activity version.", 404)
    existing = db.scalar(
        select(ActivityCheckpoint).where(
            ActivityCheckpoint.user_id == user.id,
            ActivityCheckpoint.activity_version_id == version.id,
            ActivityCheckpoint.section_id == section_id,
        )
    )
    if existing is None:
        db.add(
            ActivityCheckpoint(
                user_id=user.id,
                activity_version_id=version.id,
                section_id=section_id,
            )
        )
        db.flush()
    course = db.get(CourseContext, activity.course_id)
    enqueue_event(
        db,
        user=user,
        verb_key="progressed",
        event_key=f"section:{user.id}:{version.id}:{section_id}",
        activity=activity,
        course=course,
        result={"completion": False, "extensions": {"https://learnops.local/xapi/section": section_id}},
    )
    progress = recompute_progress(db, user.id, activity, version)
    if progress.completed:
        enqueue_event(
            db,
            user=user,
            verb_key="completed",
            event_key=f"completed:{user.id}:{activity.id}:{version.id}",
            activity=activity,
            course=course,
            result={"completion": True},
        )
    return {"progress": _progress_brief(progress), "section_id": section_id}


def start_attempt(db: Session, user: ToolUser, activity_id: str) -> dict:
    activity = load_activity(db, activity_id)
    assert_course_reader(db, user, activity.course_id)
    version = published_version(db, activity)
    content = version.content or {}
    questions = content.get("questions") or []
    if not questions:
        raise DomainError("not_an_assessment", "This activity does not have questions.", 409)
    allowed, _blocking = prerequisites_met(db, user.id, activity.id)
    if not allowed:
        raise DomainError("locked", "Finish the prerequisite activities first.", 409)
    settings = content.get("settings") or {}
    limit = settings.get("attempt_limit")
    submitted = db.scalars(
        select(AssessmentAttempt).where(
            AssessmentAttempt.user_id == user.id,
            AssessmentAttempt.activity_id == activity.id,
            AssessmentAttempt.state.in_(["submitted", "graded"]),
        )
    ).all()
    if limit is not None and len(submitted) >= int(limit):
        raise DomainError("attempt_limit", "The attempt limit for this assessment has been reached.", 409)
    open_attempt = db.scalar(
        select(AssessmentAttempt).where(
            AssessmentAttempt.user_id == user.id,
            AssessmentAttempt.activity_version_id == version.id,
            AssessmentAttempt.state == "in_progress",
        )
    )
    if open_attempt:
        return _attempt_payload(db, open_attempt, version, include_feedback=False)
    number = len(submitted) + len(
        db.scalars(
            select(AssessmentAttempt).where(
                AssessmentAttempt.user_id == user.id,
                AssessmentAttempt.activity_version_id == version.id,
                AssessmentAttempt.state == "in_progress",
            )
        ).all()
    ) + 1
    accommodation = db.scalar(select(Accommodation).where(Accommodation.user_id == user.id))
    multiplier = float(accommodation.time_multiplier) if accommodation else 1
    untimed = bool(accommodation and accommodation.untimed)
    due_at = None
    minutes = settings.get("time_limit_minutes")
    if minutes and not untimed:
        due_at = utcnow() + timedelta(minutes=float(minutes) * multiplier)
    attempt = AssessmentAttempt(
        activity_id=activity.id,
        activity_version_id=version.id,
        user_id=user.id,
        course_id=activity.course_id,
        attempt_number=number,
        state="in_progress",
        due_at=due_at,
        time_multiplier=multiplier,
        max_score=sum(float(question.get("max_marks", 1)) for question in questions),
    )
    db.add(attempt)
    db.flush()
    course = db.get(CourseContext, activity.course_id)
    enqueue_event(
        db,
        user=user,
        verb_key="started",
        event_key=f"started:{attempt.id}",
        activity=activity,
        course=course,
        registration=attempt.id,
    )
    enqueue_event(
        db,
        user=user,
        verb_key="attempted",
        event_key=f"attempted:{attempt.id}",
        activity=activity,
        course=course,
        registration=attempt.id,
    )
    recompute_progress(db, user.id, activity, version)
    return _attempt_payload(db, attempt, version, include_feedback=False)


def save_response(db: Session, user: ToolUser, attempt_id: str, question_id: str, response: dict) -> dict:
    attempt = _own_attempt(db, user, attempt_id)
    if attempt.state != "in_progress":
        raise DomainError("closed", "This attempt is no longer open.", 409)
    _ensure_open_time(attempt)
    version = db.get(ActivityVersion, attempt.activity_version_id)
    questions = {item["id"]: item for item in (version.content or {}).get("questions", [])}
    if question_id not in questions:
        raise DomainError("unknown_question", "That question is not in this attempt.", 404)
    row = db.scalar(
        select(AssessmentResponse).where(
            AssessmentResponse.attempt_id == attempt.id,
            AssessmentResponse.question_id == question_id,
        )
    )
    if row is None:
        row = AssessmentResponse(attempt_id=attempt.id, question_id=question_id, response=response)
        db.add(row)
    else:
        row.response = response
    db.flush()
    return {"saved": True, "question_id": question_id}


def submit_attempt(db: Session, user: ToolUser, attempt_id: str) -> dict:
    attempt = _own_attempt(db, user, attempt_id)
    version = db.get(ActivityVersion, attempt.activity_version_id)
    if attempt.state == "graded":
        return _attempt_payload(db, attempt, version, include_feedback=True)
    if attempt.state != "in_progress":
        raise DomainError("closed", "This attempt cannot be submitted.", 409)
    _ensure_open_time(attempt)
    content = version.content or {}
    questions = content.get("questions") or []
    stored = {
        row.question_id: row.response
        for row in db.scalars(
            select(AssessmentResponse).where(AssessmentResponse.attempt_id == attempt.id)
        ).all()
    }
    missing = [question["id"] for question in questions if question["id"] not in stored]
    if missing:
        raise DomainError("incomplete", "Answer every question before submitting.", 422)
    settings = content.get("settings") or {}
    try:
        graded = grade_assessment(questions, stored, float(settings.get("pass_threshold", 1)))
    except ValueError as exc:
        raise DomainError("invalid_response", str(exc), 422) from exc
    attempt.state = "graded"
    attempt.submitted_at = utcnow()
    attempt.raw_score = float(graded.raw_score)
    attempt.max_score = float(graded.max_score)
    attempt.normalised_score = float(graded.normalised)
    attempt.passed = graded.passed
    for item in graded.questions:
        row = db.scalar(
            select(AssessmentResponse).where(
                AssessmentResponse.attempt_id == attempt.id,
                AssessmentResponse.question_id == item.question_id,
            )
        )
        row.awarded = float(item.awarded)
        row.max_marks = float(item.maximum)
        row.correct = item.correct
        row.feedback = item.feedback
    db.add(
        GradingResult(
            attempt_id=attempt.id,
            raw_score=float(graded.raw_score),
            max_score=float(graded.max_score),
            normalised_score=float(graded.normalised),
            passed=graded.passed,
            pass_threshold=float(graded.pass_threshold),
            detail=graded.as_dict(),
        )
    )
    activity = db.get(ActivityDefinition, attempt.activity_id)
    course = db.get(CourseContext, attempt.course_id)
    result = score_result(float(graded.raw_score), float(graded.max_score), graded.passed, True)
    enqueue_event(
        db,
        user=user,
        verb_key="passed" if graded.passed else "failed",
        event_key=f"result:{attempt.id}",
        activity=activity,
        course=course,
        result=result,
        registration=attempt.id,
    )
    for item in graded.questions:
        enqueue_event(
            db,
            user=user,
            verb_key="answered",
            event_key=f"answered:{attempt.id}:{item.question_id}",
            activity=activity,
            course=course,
            result={"success": item.correct, "score": {"raw": float(item.awarded), "min": 0, "max": float(item.maximum)}},
            registration=attempt.id,
        )
    progress = recompute_progress(db, user.id, activity, version)
    if progress.completed:
        enqueue_event(
            db,
            user=user,
            verb_key="completed",
            event_key=f"completed:{user.id}:{activity.id}:{version.id}",
            activity=activity,
            course=course,
            result={"completion": True, "success": graded.passed},
            registration=attempt.id,
        )
    if activity.gradable:
        _queue_grade_sync(db, attempt, activity)
    db.flush()
    return _attempt_payload(db, attempt, version, include_feedback=True)


def _queue_grade_sync(db: Session, attempt: AssessmentAttempt, activity: ActivityDefinition) -> GradeSyncJob:
    existing = db.scalar(
        select(GradeSyncJob).where(
            GradeSyncJob.attempt_id == attempt.id,
            GradeSyncJob.grade_revision == 1,
        )
    )
    if existing:
        return existing
    link = db.scalar(
        select(ResourceLink).where(ResourceLink.activity_id == activity.id).order_by(ResourceLink.updated_at.desc())
    )
    line_item = None
    if link and link.lineitem_url:
        line_item = db.scalar(
            select(GradebookLineItem).where(GradebookLineItem.lineitem_url == link.lineitem_url)
        )
        if line_item is None:
            line_item = GradebookLineItem(
                activity_id=activity.id,
                course_id=activity.course_id,
                platform_id=link.platform_id,
                resource_link_id=link.resource_link_id,
                lineitem_url=link.lineitem_url,
                score_maximum=float(attempt.max_score or 0),
                label=activity.title,
            )
            db.add(line_item)
            db.flush()
    job = GradeSyncJob(
        attempt_id=attempt.id,
        line_item_id=line_item.id if line_item else None,
        user_id=attempt.user_id,
        activity_id=activity.id,
        course_id=activity.course_id,
        raw_score=float(attempt.raw_score or 0),
        max_score=float(attempt.max_score or 0),
        normalised_score=float(attempt.normalised_score or 0),
        status="pending",
        verification_source="unverified",
    )
    db.add(job)
    db.flush()
    return job


def process_grade_job(db: Session, job: GradeSyncJob, client: httpx.Client | None = None) -> GradeSyncJob:
    if job.status == "synced" and job.verification_source in {"ags_readback", "ags_accepted"}:
        return job
    job.status = "sending"
    job.attempt_count += 1
    job.updated_at = utcnow()
    link = db.scalar(select(ResourceLink).where(ResourceLink.activity_id == job.activity_id))
    line_item = db.get(GradebookLineItem, job.line_item_id) if job.line_item_id else None
    lineitem_url = line_item.lineitem_url if line_item else (link.lineitem_url if link else "")
    if not lineitem_url:
        job.status = "permanent_failure"
        job.verification_source = "unverified"
        job.last_error = "No Moodle line item is linked. Add the activity with Deep Linking so grade passback has a target."
        _failure(db, "ags", "missing_lineitem", job.last_error, job.course_id, job.activity_id)
        return job
    platform = None
    if link:
        platform = db.get(PlatformRegistration, link.platform_id)
    if line_item and line_item.platform_id:
        platform = db.get(PlatformRegistration, line_item.platform_id)
    if platform is None or platform.status != "active":
        job.status = "permanent_failure"
        job.last_error = "The trusted platform registration for this grade is not active."
        return job
    mapping = db.scalar(
        select(PlatformUserMapping).where(
            PlatformUserMapping.user_id == job.user_id,
            PlatformUserMapping.platform_id == platform.id,
        )
    )
    if mapping is None:
        job.status = "permanent_failure"
        job.last_error = "The learner has no platform subject, so a grade cannot be addressed."
        return job
    try:
        scopes = [ags_client.SCORE_SCOPE, ags_client.RESULT_SCOPE]
        token = ags_client.fetch_service_token(db, platform, scopes, client=client)
        payload = ags_client.score_payload(mapping.subject, float(job.raw_score), float(job.max_score))
        response = ags_client.submit_score(lineitem_url, token, payload, client=client)
    except AgsError as exc:
        job.remote_status_code = exc.status_code
        job.last_error = exc.message
        job.status = "retryable_failure" if exc.category in {"token_rejected"} else "permanent_failure"
        if exc.category == "missing_scope":
            job.status = "permanent_failure"
        _failure(db, "ags", exc.category, exc.message, job.course_id, job.activity_id)
        return job
    except httpx.HTTPError as exc:
        job.status = "retryable_failure"
        job.last_error = f"Network error while contacting the gradebook: {exc.__class__.__name__}"
        _failure(db, "ags", "network", job.last_error, job.course_id, job.activity_id)
        return job
    job.remote_status_code = response.status_code
    if response.status_code in {429, 500, 502, 503, 504}:
        job.status = "retryable_failure"
        job.last_error = f"The gradebook returned HTTP {response.status_code}."
        return job
    if response.status_code == 409:
        job.status = "needs_reconciliation"
        job.last_error = "The gradebook reported a conflict. Compare the tool score with the current gradebook value."
        return job
    if response.status_code >= 400:
        job.status = "permanent_failure"
        job.last_error = f"The gradebook rejected the score (HTTP {response.status_code})."
        return job
    try:
        readback = ags_client.read_results(lineitem_url, token, mapping.subject, client=client)
    except httpx.HTTPError as exc:
        job.status = "needs_reconciliation"
        job.verification_source = "ags_accepted"
        job.last_error = f"Score accepted but read-back failed: {exc.__class__.__name__}"
        return job
    if readback.status_code in {401, 403}:
        job.status = "needs_reconciliation"
        job.verification_source = "ags_accepted"
        job.last_error = "The score was accepted. Result read-back is not permitted with the granted scopes."
        return job
    if readback.status_code >= 400:
        job.status = "needs_reconciliation"
        job.verification_source = "ags_accepted"
        job.last_error = f"The score was accepted but read-back returned HTTP {readback.status_code}."
        return job
    if _readback_matches(readback.json(), mapping.subject, float(job.raw_score), float(job.max_score)):
        job.status = "synced"
        job.verification_source = "ags_readback"
        job.last_error = ""
        return job
    job.status = "needs_reconciliation"
    job.verification_source = "ags_accepted"
    job.last_error = "The gradebook accepted a score, but the read-back value does not match the tool score."
    return job


def _readback_matches(body: object, subject: str, raw: float, maximum: float) -> bool:
    rows = body if isinstance(body, list) else []
    if isinstance(body, dict):
        rows = body.get("results") or body.get("members") or []
    for row in rows:
        if str(row.get("userId")) != subject:
            continue
        given = row.get("resultScore", row.get("scoreGiven"))
        cap = row.get("resultMaximum", row.get("scoreMaximum"))
        if given is None or cap is None:
            continue
        if abs(float(given) - raw) <= 0.01 and abs(float(cap) - maximum) <= 0.01:
            return True
    return False


def process_outbox(db: Session, client: httpx.Client | None = None, limit: int = 25) -> int:
    rows = db.scalars(
        select(LearningEventOutbox)
        .where(LearningEventOutbox.status.in_(["pending", "retryable"]))
        .order_by(LearningEventOutbox.created_at)
        .limit(limit)
    ).all()
    handled = 0
    for row in rows:
        ok, code, error = deliver_statement(row.payload, client=client)
        db.add(
            XapiDeliveryAttempt(
                outbox_id=row.id,
                status_code=code,
                success=ok,
                error="" if ok else error,
            )
        )
        row.delivery_count += 1
        if ok:
            row.status = "delivered"
            row.delivered_at = utcnow()
            row.last_error = "" if error != "already_stored" else "already_stored"
        elif error.startswith("invalid_statement") or error.startswith("authentication_failure"):
            row.status = "failed"
            row.last_error = error
            _failure(db, "xapi", error.split(":", 1)[0], error, row.course_id, row.activity_id)
        else:
            row.status = "failed" if row.delivery_count >= 5 else "retryable"
            row.last_error = error
            if row.status == "failed":
                _failure(db, "xapi", "delivery_failed", error, row.course_id, row.activity_id)
        handled += 1
    return handled


def retry_grade(db: Session, user: ToolUser, job_id: str) -> GradeSyncJob:
    job = db.get(GradeSyncJob, job_id)
    if job is None:
        raise DomainError("not_found", "The grade sync job was not found.", 404)
    assert_course_teacher(db, user, job.course_id)
    if job.status == "synced" and job.verification_source == "ags_readback":
        return job
    if job.status not in {"retryable_failure", "needs_reconciliation", "permanent_failure", "pending"}:
        raise DomainError("not_retryable", "This grade sync state cannot be retried.", 409)
    job.status = "pending"
    process_grade_job(db, job)
    audit(db, user.id, "grade_sync.retry", job.id, {"status": job.status})
    return job


def retry_event(db: Session, user: ToolUser, outbox_id: str) -> LearningEventOutbox:
    if user.primary_role != "administrator":
        raise DomainError("forbidden", "Retrying learning-record delivery is limited to operators.", 403)
    row = db.get(LearningEventOutbox, outbox_id)
    if row is None:
        raise DomainError("not_found", "The learning event was not found.", 404)
    if row.status == "delivered":
        return row
    row.status = "pending"
    process_outbox(db, limit=10)
    audit(db, user.id, "xapi.retry", row.id, {"status": row.status})
    return row


def record_heartbeat(db: Session, user: ToolUser, activity_id: str) -> dict:
    activity = load_activity(db, activity_id)
    assert_course_reader(db, user, activity.course_id)
    previous = db.scalars(
        select(ActiveTimeSample)
        .where(ActiveTimeSample.user_id == user.id, ActiveTimeSample.activity_id == activity.id)
        .order_by(ActiveTimeSample.recorded_at.desc())
        .limit(1)
    ).first()
    credited = 0
    now = utcnow()
    if previous is not None:
        delta = (now - _aware(previous.recorded_at)).total_seconds()
        if 15 <= delta <= 60:
            credited = int(delta)
    samples = db.scalars(
        select(ActiveTimeSample).where(
            ActiveTimeSample.user_id == user.id,
            ActiveTimeSample.activity_id == activity.id,
        )
    ).all()
    running = sum(sample.seconds for sample in samples)
    if running >= 7200:
        credited = 0
    elif running + credited > 7200:
        credited = 7200 - running
    if credited:
        db.add(ActiveTimeSample(user_id=user.id, activity_id=activity.id, seconds=credited))
    return {
        "credited_seconds": credited,
        "estimated_active_seconds": running + credited,
        "label": "Estimated active time from bounded heartbeats. Idle gaps are not counted. This is not proof of studying.",
        "cap_seconds": 7200,
    }


def _own_attempt(db: Session, user: ToolUser, attempt_id: str) -> AssessmentAttempt:
    attempt = db.get(AssessmentAttempt, attempt_id)
    if attempt is None or attempt.user_id != user.id:
        raise DomainError("not_found", "The attempt was not found.", 404)
    return attempt


def _ensure_open_time(attempt: AssessmentAttempt) -> None:
    if attempt.due_at and _aware(attempt.due_at) < utcnow():
        raise DomainError("expired", "The time allowed for this attempt has ended.", 409)


def _attempt_payload(db: Session, attempt: AssessmentAttempt, version: ActivityVersion, include_feedback: bool) -> dict:
    content = version.content or {}
    questions = content.get("questions") or []
    responses = db.scalars(
        select(AssessmentResponse).where(AssessmentResponse.attempt_id == attempt.id)
    ).all()
    by_id = {row.question_id: row for row in responses}
    settings = content.get("settings") or {}
    show = include_feedback and attempt.state == "graded" and settings.get("feedback_policy", "after_submit") != "none"
    reveal = show and settings.get("show_correct_after_submit", False)
    items = []
    for question in public_questions(questions):
        row = by_id.get(question["id"])
        entry = {"question": question, "response": row.response if row else None}
        if show and row:
            entry["awarded"] = float(row.awarded) if row.awarded is not None else None
            entry["correct"] = row.correct
            entry["feedback"] = row.feedback
            if reveal:
                original = next(item for item in questions if item["id"] == question["id"])
                if "correct" in original:
                    entry["correct_answer"] = original["correct"]
        items.append(entry)
    job = db.scalar(select(GradeSyncJob).where(GradeSyncJob.attempt_id == attempt.id))
    return {
        "id": attempt.id,
        "state": attempt.state,
        "attempt_number": attempt.attempt_number,
        "activity_id": attempt.activity_id,
        "version_id": attempt.activity_version_id,
        "due_at": attempt.due_at.isoformat() if attempt.due_at else None,
        "raw_score": float(attempt.raw_score) if attempt.raw_score is not None else None,
        "max_score": float(attempt.max_score) if attempt.max_score is not None else None,
        "normalised_score": float(attempt.normalised_score) if attempt.normalised_score is not None else None,
        "passed": attempt.passed,
        "questions": items,
        "grade_sync": None
        if job is None
        else {
            "id": job.id,
            "status": job.status,
            "verification_source": job.verification_source,
            "last_error": job.last_error,
            "data_origin": job.data_origin,
        },
    }


def _failure(db: Session, component: str, category: str, message: str, course_id: str | None, activity_id: str | None) -> None:
    db.add(
        IntegrationFailure(
            component=component,
            category=category,
            message=message[:500],
            correlation_id=new_id(),
            course_id=course_id,
            activity_id=activity_id,
            retry_state="open",
        )
    )


def create_session(
    db: Session,
    user: ToolUser,
    source: str,
    course_id: str | None = None,
    activity_id: str | None = None,
    platform_id: str | None = None,
    deployment_id: str = "",
    message_type: str = "",
    launch_context: dict | None = None,
) -> tuple[AppSession, LaunchTicket]:
    settings = get_settings()
    record = AppSession(
        user_id=user.id,
        source=source,
        course_id=course_id,
        activity_id=activity_id,
        platform_id=platform_id,
        deployment_id=deployment_id,
        message_type=message_type,
        launch_context=launch_context or {},
        csrf_token=new_token(),
        expires_at=utcnow() + timedelta(seconds=settings.access_token_ttl_seconds),
    )
    db.add(record)
    db.flush()
    ticket = LaunchTicket(
        session_id=record.id,
        expires_at=utcnow() + timedelta(seconds=settings.launch_ticket_ttl_seconds),
    )
    db.add(ticket)
    db.flush()
    return record, ticket


def exchange_ticket(db: Session, ticket_id: str) -> AppSession:
    ticket = db.get(LaunchTicket, ticket_id)
    if ticket is None or ticket.consumed_at is not None:
        raise DomainError("invalid_ticket", "This launch ticket is invalid.", 401)
    if _aware(ticket.expires_at) < utcnow():
        raise DomainError("expired_ticket", "This launch ticket has expired.", 401)
    ticket.consumed_at = utcnow()
    session = db.get(AppSession, ticket.session_id)
    if session is None:
        raise DomainError("invalid_ticket", "This launch ticket is invalid.", 401)
    return session


def dev_login(db: Session, pseudonym: str) -> tuple[AppSession, LaunchTicket]:
    user = db.scalar(select(ToolUser).where(ToolUser.pseudonym == pseudonym))
    if user is None:
        raise DomainError("unknown_user", "That demonstration profile does not exist.", 404)
    return create_session(db, user, source="dev")


def establish_lti_session(db: Session, validated: dict) -> tuple[AppSession, LaunchTicket, str]:
    platform: PlatformRegistration = validated["platform"]
    claims = validated["claims"]
    deployment_id = validated["deployment_id"]
    subject = validated["subject"]
    roles = claims.get(CLAIM + "roles") or []
    role = map_roles(roles)
    mapping = db.scalar(
        select(PlatformUserMapping).where(
            PlatformUserMapping.platform_id == platform.id,
            PlatformUserMapping.deployment_id == deployment_id,
            PlatformUserMapping.subject == subject,
        )
    )
    if mapping:
        user = db.get(ToolUser, mapping.user_id)
    else:
        name = claims.get("name") or " ".join(
            part for part in (claims.get("given_name"), claims.get("family_name")) if part
        )
        user = ToolUser(
            display_name=name or f"LTI user {subject[:8]}",
            given_name=claims.get("given_name") or "",
            family_name=claims.get("family_name") or "",
            primary_role=role,
            pseudonym=f"lti-{uuid.uuid4().hex[:12]}",
            data_origin="live",
        )
        db.add(user)
        db.flush()
        mapping = PlatformUserMapping(
            platform_id=platform.id,
            deployment_id=deployment_id,
            subject=subject,
            user_id=user.id,
        )
        db.add(mapping)
    if role == "administrator" or (
        user.primary_role != "administrator" and _rank(role) > _rank(user.primary_role)
    ):
        user.primary_role = role
    context = claims.get(CLAIM + "context") or {}
    course = _resolve_course(db, platform, context)
    if course is not None:
        row = membership(db, user.id, course.id)
        if row is None:
            db.add(
                CourseMembership(
                    course_id=course.id,
                    user_id=user.id,
                    role=role,
                    section=str(context.get("label") or "A")[:40],
                    status="Active",
                    source="lti",
                )
            )
        elif _rank(role) > _rank(row.role):
            row.role = role
    custom = claims.get(CLAIM + "custom") or {}
    activity_id = custom.get("activity_id") or custom.get("activityid")
    activity = db.get(ActivityDefinition, activity_id) if activity_id else None
    if activity and course and activity.course_id != course.id:
        activity = None
    resource = claims.get(CLAIM + "resource_link") or {}
    ags = claims.get(AGS_CLAIM) or {}
    nrps = claims.get(NRPS_CLAIM) or {}
    if resource.get("id"):
        link = db.scalar(
            select(ResourceLink).where(
                ResourceLink.platform_id == platform.id,
                ResourceLink.deployment_id == deployment_id,
                ResourceLink.resource_link_id == str(resource["id"]),
            )
        )
        if link is None:
            link = ResourceLink(
                platform_id=platform.id,
                deployment_id=deployment_id,
                resource_link_id=str(resource["id"]),
            )
            db.add(link)
        link.course_id = course.id if course else None
        link.activity_id = activity.id if activity else link.activity_id
        link.context_id = str(context.get("id") or "")
        link.context_title = str(context.get("title") or "")
        link.lineitem_url = str(ags.get("lineitem") or link.lineitem_url or "")
        link.lineitems_url = str(ags.get("lineitems") or link.lineitems_url or "")
        link.ags_scopes = list(ags.get("scope") or [])
        link.nrps_memberships_url = str(nrps.get("context_memberships_url") or "")
        link.updated_at = utcnow()
        if course and link.nrps_memberships_url:
            course.nrps_memberships_url = link.nrps_memberships_url
    deep_link = {}
    destination = "/atlas"
    if validated["message_type"] == "LtiDeepLinkingRequest":
        settings_claim = claims.get(DL_CLAIM + "deep_linking_settings") or {}
        deep_link = {
            "return_url": settings_claim.get("deep_link_return_url"),
            "data": settings_claim.get("data") or "",
            "accept_types": settings_claim.get("accept_types") or ["ltiResourceLink"],
        }
        destination = "/studio/select"
    elif activity:
        destination = f"/learn/{activity.id}"
    db.add(
        LaunchAudit(
            success=True,
            issuer=platform.issuer,
            client_id=platform.client_id,
            deployment_id=deployment_id,
            message_type=validated["message_type"],
            course_id=course.id if course else None,
            user_id=user.id,
        )
    )
    record, ticket = create_session(
        db,
        user,
        source="lti",
        course_id=course.id if course else None,
        activity_id=activity.id if activity else None,
        platform_id=platform.id,
        deployment_id=deployment_id,
        message_type=validated["message_type"],
        launch_context=deep_link,
    )
    audit(db, user.id, "lti.launch", platform.issuer, {"message_type": validated["message_type"]})
    return record, ticket, destination


def _rank(role: str) -> int:
    return {"administrator": 4, "instructor": 3, "teachingassistant": 2, "learner": 1}.get(role, 0)


def _resolve_course(db: Session, platform: PlatformRegistration, context: dict) -> CourseContext | None:
    if not context:
        return None
    context_id = str(context.get("id") or "")
    label = str(context.get("label") or "")
    title = str(context.get("title") or label or "Untitled course")
    existing = None
    if context_id:
        existing = db.scalar(
            select(CourseContext).where(
                CourseContext.platform_id == platform.id,
                CourseContext.lms_context_id == context_id,
            )
        )
    if existing is None and label:
        existing = db.scalar(select(CourseContext).where(CourseContext.code == label))
    if existing is None and label:
        existing = db.scalar(select(CourseContext).where(CourseContext.code == label.upper()))
    if existing:
        existing.platform_id = platform.id
        if context_id:
            existing.lms_context_id = context_id
        if title:
            existing.lms_context_label = label
        return existing
    code = label or f"LTI-{context_id[:12] or uuid.uuid4().hex[:8]}"
    course = CourseContext(
        code=code[:40],
        title=title[:300],
        summary="Course context created from an LTI launch.",
        platform_id=platform.id,
        lms_context_id=context_id,
        lms_context_label=label,
        data_origin="live",
    )
    db.add(course)
    db.flush()
    return course


def atlas_for(db: Session, user: ToolUser, course_id: str) -> dict:
    assert_course_reader(db, user, course_id)
    teacher = False
    try:
        assert_course_teacher(db, user, course_id)
        teacher = True
    except DomainError:
        teacher = user.primary_role == "administrator"
    activities = db.scalars(
        select(ActivityDefinition)
        .where(ActivityDefinition.course_id == course_id)
        .order_by(ActivityDefinition.position)
    ).all()
    if not teacher:
        activities = [item for item in activities if item.status == "published"]
    prereqs = db.scalars(
        select(ActivityPrerequisite).where(
            ActivityPrerequisite.activity_id.in_([item.id for item in activities] or ["__none__"])
        )
    ).all()
    alignments = db.scalars(
        select(ObjectiveAlignment).where(
            ObjectiveAlignment.activity_id.in_([item.id for item in activities] or ["__none__"])
        )
    ).all()
    personal = {
        row.activity_id: row
        for row in db.scalars(
            select(LearnerProgress).where(
                LearnerProgress.user_id == user.id,
                LearnerProgress.course_id == course_id,
            )
        ).all()
    }
    enrolled = db.scalar(
        select(CourseMembership).where(
            CourseMembership.course_id == course_id,
            CourseMembership.role == "learner",
            CourseMembership.status == "Active",
        )
    )
    learner_count = len(
        db.scalars(
            select(CourseMembership).where(
                CourseMembership.course_id == course_id,
                CourseMembership.role == "learner",
                CourseMembership.status == "Active",
            )
        ).all()
    )
    nodes = []
    for activity in activities:
        own = personal.get(activity.id)
        allowed, blocking = prerequisites_met(db, user.id, activity.id)
        state = own.state if own else "not_started"
        if not allowed and state == "not_started":
            state = LOCKED
        node = {
            "id": activity.id,
            "title": activity.title,
            "type": activity.activity_type,
            "module": activity.module_title,
            "position": activity.position,
            "required": activity.required,
            "status": activity.status,
            "state": state,
            "completed": bool(own and own.completed),
            "mastered": bool(own and own.mastered),
            "blocking": blocking,
        }
        if teacher:
            done = db.scalar(
                select(LearnerProgress).where(
                    LearnerProgress.activity_id == activity.id,
                    LearnerProgress.completed.is_(True),
                )
            )
            completed_count = len(
                db.scalars(
                    select(LearnerProgress).where(
                        LearnerProgress.activity_id == activity.id,
                        LearnerProgress.completed.is_(True),
                    )
                ).all()
            )
            node["class_completed"] = completed_count
            node["class_enrolled"] = learner_count
            node["class_definition"] = "Learners with this activity completed, over active learner enrolments."
            _ = done
            _ = enrolled
        nodes.append(node)
    edges = [
        {
            "source": row.prerequisite_activity_id,
            "target": row.activity_id,
            "kind": "prerequisite",
            "rule": row.rule,
        }
        for row in prereqs
    ]
    objective_edges = [
        {"source": row.objective_id, "target": row.activity_id, "kind": "objective"}
        for row in alignments
    ]
    return {
        "course_id": course_id,
        "nodes": nodes,
        "edges": edges,
        "objective_links": objective_edges,
        "viewer": "teacher" if teacher else "learner",
        "note": "Connections are stored prerequisites or objective alignments. Display order alone does not create a path.",
    }


def course_bundle(db: Session, user: ToolUser, course_id: str) -> dict:
    course = db.get(CourseContext, course_id)
    if course is None:
        raise DomainError("not_found", "The course was not found.", 404)
    assert_course_reader(db, user, course_id)
    summary = course_progress_summary(db, course_id, user.id)
    graph = atlas_for(db, user, course_id)
    next_activity = None
    for node in graph["nodes"]:
        if node["required"] and not node["completed"] and node["state"] != LOCKED and node["status"] == "published":
            next_activity = {"id": node["id"], "title": node["title"], "type": node["type"]}
            break
    return {
        "course": {
            "id": course.id,
            "code": course.code,
            "title": course.title,
            "summary": course.summary,
            "data_origin": course.data_origin,
        },
        "progress": summary,
        "next_activity": next_activity,
        "atlas": graph,
    }


def visible_courses(db: Session, user: ToolUser) -> list[CourseContext]:
    if user.primary_role == "administrator":
        return list(db.scalars(select(CourseContext).order_by(CourseContext.code)).all())
    ids = [
        row.course_id
        for row in db.scalars(
            select(CourseMembership).where(
                CourseMembership.user_id == user.id,
                CourseMembership.status == "Active",
            )
        ).all()
    ]
    if not ids:
        return []
    return list(
        db.scalars(select(CourseContext).where(CourseContext.id.in_(ids)).order_by(CourseContext.code)).all()
    )


def search(db: Session, user: ToolUser, query: str) -> dict:
    courses = visible_courses(db, user)
    course_ids = [course.id for course in courses]
    needle = f"%{query.strip()}%"
    found_courses = [
        {"kind": "course", "id": course.id, "title": course.title, "code": course.code}
        for course in courses
        if query.lower() in course.title.lower() or query.lower() in course.code.lower()
    ]
    activities = []
    if course_ids and query.strip():
        rows = db.scalars(
            select(ActivityDefinition).where(
                ActivityDefinition.course_id.in_(course_ids),
                or_(ActivityDefinition.title.ilike(needle), ActivityDefinition.slug.ilike(needle)),
            )
        ).all()
        for row in rows:
            if row.status != "published" and user.primary_role == "learner":
                continue
            activities.append(
                {"kind": "activity", "id": row.id, "title": row.title, "course_id": row.course_id, "type": row.activity_type}
            )
    return {"courses": found_courses, "activities": activities}


def refresh_roster(db: Session, user: ToolUser, course_id: str, client: httpx.Client | None = None) -> dict:
    assert_course_teacher(db, user, course_id)
    course = db.get(CourseContext, course_id)
    if course is None:
        raise DomainError("not_found", "The course was not found.", 404)
    job = RosterSyncJob(course_id=course.id, platform_id=course.platform_id, status="running")
    db.add(job)
    db.flush()
    if not course.nrps_memberships_url or not course.platform_id:
        job.status = "unavailable"
        job.error = "Names and Roles is not available for this course. The last LTI launch did not include the service."
        job.finished_at = utcnow()
        return {"job_id": job.id, "status": job.status, "message": job.error}
    platform = db.get(PlatformRegistration, course.platform_id)
    try:
        token = ags_client.fetch_service_token(db, platform, [nrps_client.NRPS_SCOPE], client=client)
        payload = nrps_client.fetch_memberships(course.nrps_memberships_url, token, client=client)
    except (AgsError, NrpsUnavailable) as exc:
        job.status = "unavailable" if isinstance(exc, NrpsUnavailable) else "failed"
        job.error = exc.message
        job.finished_at = utcnow()
        return {"job_id": job.id, "status": job.status, "message": job.error}
    processed = 0
    for member in payload.get("members") or []:
        subject = member.get("user_id") or member.get("userId")
        if not subject:
            continue
        status = member.get("status") or "Active"
        role = map_roles(member.get("roles") or [])
        mapping = db.scalar(
            select(PlatformUserMapping).where(
                PlatformUserMapping.platform_id == platform.id,
                PlatformUserMapping.subject == subject,
            )
        )
        if mapping is None:
            person = ToolUser(
                display_name=member.get("name") or f"Member {subject[:8]}",
                given_name=member.get("given_name") or "",
                family_name=member.get("family_name") or "",
                primary_role=role,
                pseudonym=f"lti-{uuid.uuid4().hex[:12]}",
                data_origin="live",
            )
            db.add(person)
            db.flush()
            db.add(
                PlatformUserMapping(
                    platform_id=platform.id,
                    deployment_id="",
                    subject=subject,
                    user_id=person.id,
                )
            )
            tool_user_id = person.id
        else:
            tool_user_id = mapping.user_id
        row = membership(db, tool_user_id, course.id)
        if row is None:
            db.add(
                CourseMembership(
                    course_id=course.id,
                    user_id=tool_user_id,
                    role=role,
                    status=status if status in {"Active", "Inactive"} else "Active",
                    source="nrps",
                )
            )
        else:
            row.role = role
            row.status = status if status in {"Active", "Inactive"} else row.status
            row.source = "nrps"
        processed += 1
    job.users_processed = processed
    job.status = "completed"
    job.finished_at = utcnow()
    audit(db, user.id, "roster.refresh", course.id, {"users": processed})
    return {"job_id": job.id, "status": job.status, "users_processed": processed}


def deep_link_form(db: Session, user: ToolUser, session: AppSession, activity_ids: list[str]) -> dict:
    if session.message_type != "LtiDeepLinkingRequest":
        raise DomainError("not_deep_linking", "This session is not a Deep Linking launch.", 409)
    context = session.launch_context or {}
    return_url = context.get("return_url")
    if not return_url:
        raise DomainError("invalid_return_url", "The Deep Linking return URL is missing.", 400)
    platform = db.get(PlatformRegistration, session.platform_id)
    if platform is None:
        raise DomainError("unknown_platform", "The platform for this launch is not available.", 400)
    activities = []
    versions = {}
    for activity_id in activity_ids:
        activity = load_activity(db, activity_id)
        assert_course_author(db, user, activity.course_id)
        if activity.status != "published":
            raise DomainError("unpublished", f"{activity.title} must be published before it is linked.", 409)
        version = published_version(db, activity)
        activities.append(activity)
        maximum = sum(float(question.get("max_marks", 1)) for question in (version.content or {}).get("questions", []))
        versions[activity.id] = {"description": version.description, "score_maximum": maximum if activity.gradable else 0}
    action, token = build_deep_linking_response(
        platform,
        session.deployment_id,
        return_url,
        context.get("data") or "",
        activities,
        get_settings().public_base_url,
        versions,
    )
    audit(db, user.id, "lti.deep_link", ",".join(activity_ids), {"count": len(activities)})
    return {"action": action, "fields": {"JWT": token}}


def operations_summary(db: Session) -> dict:
    def count(model, **filters):
        query = select(model)
        for key, value in filters.items():
            query = query.where(getattr(model, key) == value)
        return len(db.scalars(query).all())

    launches = db.scalars(select(LaunchAudit)).all()
    return {
        "lti_launches": len(launches),
        "lti_launch_successes": sum(1 for row in launches if row.success),
        "lti_launch_failures": sum(1 for row in launches if not row.success),
        "grade_jobs": count(GradeSyncJob),
        "grade_failures": len(
            db.scalars(
                select(GradeSyncJob).where(
                    GradeSyncJob.status.in_(["retryable_failure", "permanent_failure", "needs_reconciliation"])
                )
            ).all()
        ),
        "xapi_pending": count(LearningEventOutbox, status="pending"),
        "xapi_delivered": count(LearningEventOutbox, status="delivered"),
        "xapi_failed": count(LearningEventOutbox, status="failed"),
        "open_failures": count(IntegrationFailure, retry_state="open"),
    }


def save_activity_draft(db: Session, user: ToolUser, activity_id: str, content: dict, description: str | None = None) -> ActivityVersion:
    from app.content.packages import sanitise_package, validate_package

    activity = load_activity(db, activity_id)
    assert_course_author(db, user, activity.course_id)
    document = {
        "format": "learnops-activity",
        "format_version": 1,
        "activity": {
            "title": content.get("title") or activity.title,
            "type": activity.activity_type,
            "learning_objectives": content.get("learning_objectives") or ["Objective"],
            "sections": content.get("sections") or [],
            "questions": content.get("questions") or [],
        },
    }
    errors = validate_package(document)
    if errors:
        raise DomainError("invalid_content", " ".join(errors), 422)
    sanitise_package(document)
    body = {
        "sections": document["activity"]["sections"],
        "questions": document["activity"]["questions"],
        "settings": content.get("settings") or {},
        "completion": content.get("completion") or {"type": "sections"},
        "resources": content.get("resources") or [],
        "learning_objectives": document["activity"]["learning_objectives"],
    }
    latest = db.scalar(
        select(ActivityVersion)
        .where(ActivityVersion.activity_id == activity.id)
        .order_by(ActivityVersion.version_number.desc())
    )
    if latest and latest.published_at is None:
        latest.content = body
        latest.title = activity.title
        if description is not None:
            latest.description = description
        version = latest
    else:
        version = ActivityVersion(
            activity_id=activity.id,
            version_number=(latest.version_number + 1) if latest else 1,
            title=activity.title,
            description=description if description is not None else (latest.description if latest else ""),
            content=body,
        )
        db.add(version)
    activity.updated_at = utcnow()
    db.flush()
    audit(db, user.id, "activity.draft", activity.id, {"version": version.version_number})
    return version


def publish_activity(db: Session, user: ToolUser, activity_id: str) -> ActivityDefinition:
    activity = load_activity(db, activity_id)
    assert_course_author(db, user, activity.course_id)
    latest = db.scalar(
        select(ActivityVersion)
        .where(ActivityVersion.activity_id == activity.id)
        .order_by(ActivityVersion.version_number.desc())
    )
    if latest is None:
        raise DomainError("missing_version", "Add content before publishing.", 409)
    if latest.published_at is None:
        latest.published_at = utcnow()
    activity.current_version_id = latest.id
    activity.status = "published"
    activity.updated_at = utcnow()
    audit(db, user.id, "activity.publish", activity.id, {"version": latest.version_number})
    return activity


def create_activity(db: Session, user: ToolUser, course_id: str, payload: dict) -> ActivityDefinition:
    assert_course_author(db, user, course_id)
    slug = payload.get("slug") or payload["title"].lower().replace(" ", "-")[:160]
    activity = ActivityDefinition(
        course_id=course_id,
        activity_type=payload["activity_type"],
        title=payload["title"],
        slug=slug,
        status="draft",
        gradable=bool(payload.get("gradable")),
        required=bool(payload.get("required", True)),
        module_title=payload.get("module_title") or "Module",
        position=int(payload.get("position") or 0),
        estimated_minutes=int(payload.get("estimated_minutes") or 15),
        data_origin="live",
    )
    db.add(activity)
    db.flush()
    db.add(
        ActivityVersion(
            activity_id=activity.id,
            version_number=1,
            title=activity.title,
            description=payload.get("description") or "",
            content={
                "sections": payload.get("sections") or [],
                "questions": [],
                "settings": {"attempt_limit": 3, "pass_threshold": 0.6, "feedback_policy": "after_submit", "show_correct_after_submit": True},
                "completion": {"type": "sections", "required_sections": []},
                "resources": [],
                "learning_objectives": payload.get("learning_objectives") or [],
            },
        )
    )
    audit(db, user.id, "activity.create", activity.id, {})
    return activity


def analytics_payload(db: Session, user: ToolUser, course_id: str, days: int | None) -> dict:
    assert_course_teacher(db, user, course_id)
    course = db.get(CourseContext, course_id)
    return {
        "course_id": course_id,
        "data_origin": course.data_origin if course else "unknown",
        "generated_at": utcnow().isoformat(),
        "metrics": analytics.course_metrics(db, course_id, days),
        "modules": analytics.module_comparison(db, course_id),
        "objectives": analytics.objective_matrix(db, course_id),
        "flow": analytics.stage_flow(db, course_id),
        "caution": "These figures describe recorded activity. They are not a measure of intelligence, effort, or teaching quality.",
    }
