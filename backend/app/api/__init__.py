"""HTTP API."""

from __future__ import annotations

import csv
import io
import time

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import __version__
from app.config import get_settings
from app.db import get_db, init_database
from app.lti.keys import jwks
from app.lti.protocol import LtiError, begin_login, validate_launch
from app.models import (
    AccessibilityFinding,
    AccessibilityTestRun,
    ActivityDefinition,
    AssessmentAttempt,
    CourseMembership,
    GradeSyncJob,
    IntegrationFailure,
    LearningEventOutbox,
    ManualA11yCheck,
    PlatformDeployment,
    PlatformRegistration,
    ReportRun,
    RosterSyncJob,
    ToolUser,
    utcnow,
)
from app.security import (
    LTI_COOKIE,
    SESSION_COOKIE,
    cookie_params,
    current_session,
    limiter,
    require_csrf,
)
from app.seed import seed
from app.services.learning import (
    DomainError,
    analytics_payload,
    atlas_for,
    complete_section,
    course_bundle,
    create_activity,
    deep_link_form,
    dev_login,
    establish_lti_session,
    exchange_ticket,
    get_user,
    learner_activity_view,
    operations_summary,
    publish_activity,
    record_heartbeat,
    refresh_roster,
    retry_event,
    retry_grade,
    save_activity_draft,
    save_response,
    search,
    start_attempt,
    submit_attempt,
    visible_courses,
)
from app.worker import start_worker
from app.xapi.delivery import probe_lrs

router = APIRouter(prefix="/api/v1")
lti_router = APIRouter()
_lrs_cache: dict = {"at": 0.0, "body": {"state": "unknown"}}


class DevLoginIn(BaseModel):
    pseudonym: str
    secret: str


class TicketIn(BaseModel):
    ticket: str


class ResponseIn(BaseModel):
    question_id: str
    response: dict


class SectionIn(BaseModel):
    section_id: str


class ActivityIn(BaseModel):
    title: str
    activity_type: str
    slug: str | None = None
    description: str = ""
    gradable: bool = False
    required: bool = True
    module_title: str = "Module"
    position: int = 0
    estimated_minutes: int = 15
    learning_objectives: list[str] = Field(default_factory=list)
    sections: list[dict] = Field(default_factory=list)


class DraftIn(BaseModel):
    description: str | None = None
    content: dict


class DeepLinkIn(BaseModel):
    activity_ids: list[str]


class PlatformIn(BaseModel):
    name: str
    issuer: str
    client_id: str
    deployment_id: str
    auth_login_url: str
    token_url: str
    jwks_url: str


class FindingIn(BaseModel):
    page: str
    rule_id: str
    impact: str
    description: str
    reproduction: str = ""
    remediation: str = ""
    status: str = "open"


class ManualIn(BaseModel):
    result: str
    notes: str = ""
    tester: str = ""


class RunIn(BaseModel):
    tool: str
    git_commit: str = ""
    pages: list[str] = Field(default_factory=list)
    violation_count: int = 0
    status: str = "completed"
    note: str = ""
    findings: list[FindingIn] = Field(default_factory=list)


def db_dep(db: Session = Depends(get_db)) -> Session:
    return db


def principal(request: Request, db: Session = Depends(get_db)) -> tuple[object, ToolUser]:
    record = current_session(request, db)
    if record is None:
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "Sign in from Moodle or the local demonstration login."})
    require_csrf(request, record)
    return record, get_user(db, record.user_id)


def _error(exc: Exception) -> JSONResponse:
    if isinstance(exc, DomainError):
        return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})
    if isinstance(exc, LtiError):
        return JSONResponse(status_code=400, content={"error": {"code": exc.category, "message": exc.message}})
    raise exc


def _me(db: Session, record, user: ToolUser) -> dict:
    return {
        "id": user.id,
        "display_name": user.display_name,
        "role": user.primary_role,
        "pseudonym": user.pseudonym,
        "csrf_token": record.csrf_token,
        "session": {
            "source": record.source,
            "course_id": record.course_id,
            "activity_id": record.activity_id,
            "message_type": record.message_type,
            "expires_at": record.expires_at.isoformat(),
        },
    }


@router.get("/system/health")
def health(db: Session = Depends(get_db)) -> dict:
    now = time.monotonic()
    if now - _lrs_cache["at"] > 30:
        _lrs_cache["body"] = probe_lrs()
        _lrs_cache["at"] = now
    platforms = db.scalars(select(PlatformRegistration)).all()
    active = [row for row in platforms if row.status == "active"]
    return {
        "status": "ok",
        "version": __version__,
        "lrs": _lrs_cache["body"],
        "platforms": {
            "configured": len(active),
            "state": "configured" if active else "not_configured",
        },
        "dev_login": get_settings().dev_login,
    }


@router.post("/system/dev-login")
def login(body: DevLoginIn, request: Request, db: Session = Depends(get_db)) -> Response:
    settings = get_settings()
    if not settings.dev_login:
        raise HTTPException(status_code=404, detail={"code": "disabled", "message": "Local demonstration login is disabled."})
    if not settings.dev_login_secret or body.secret != settings.dev_login_secret:
        raise HTTPException(status_code=401, detail={"code": "invalid_secret", "message": "The demonstration login secret was not accepted."})
    if not limiter.allow(f"dev:{request.client.host if request.client else 'local'}", 20, 60):
        raise HTTPException(status_code=429, detail={"code": "rate_limited", "message": "Too many login attempts."})
    _record, ticket = dev_login(db, body.pseudonym)
    return JSONResponse({"ticket": ticket.id})


@router.post("/system/exchange")
def exchange(body: TicketIn, db: Session = Depends(get_db)) -> Response:
    try:
        record = exchange_ticket(db, body.ticket)
    except DomainError as exc:
        return _error(exc)
    user = get_user(db, record.user_id)
    response = JSONResponse(_me(db, record, user))
    response.set_cookie(SESSION_COOKIE, record.id, max_age=60 * 60 * 8, **cookie_params())
    return response


@router.post("/system/logout")
def logout(request: Request, db: Session = Depends(get_db)) -> Response:
    record = current_session(request, db)
    if record:
        db.delete(record)
    response = JSONResponse({"ok": True})
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/me")
def me(principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    record, user = principal
    return _me(db, record, user)


@router.get("/courses")
def courses(principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    rows = visible_courses(db, user)
    return {
        "courses": [
            {"id": row.id, "code": row.code, "title": row.title, "summary": row.summary, "data_origin": row.data_origin}
            for row in rows
        ]
    }


@router.get("/courses/{course_id}")
def course_detail(course_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        return course_bundle(db, user, course_id)
    except DomainError as exc:
        return _error(exc)


@router.get("/courses/{course_id}/atlas")
def atlas(course_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        return atlas_for(db, user, course_id)
    except DomainError as exc:
        return _error(exc)


@router.get("/courses/{course_id}/analytics")
def course_analytics(course_id: str, days: int | None = None, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        return analytics_payload(db, user, course_id, days)
    except DomainError as exc:
        return _error(exc)


@router.get("/courses/{course_id}/activities/{activity_id}/questions")
def question_detail(course_id: str, activity_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    from app.analytics.engine import question_analysis
    from app.services.learning import assert_course_teacher

    _record, user = principal
    try:
        assert_course_teacher(db, user, course_id)
    except DomainError as exc:
        return _error(exc)
    return question_analysis(db, activity_id)


@router.get("/courses/{course_id}/roster")
def roster(course_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    from app.services.learning import assert_course_teacher

    _record, user = principal
    try:
        assert_course_teacher(db, user, course_id)
    except DomainError as exc:
        return _error(exc)
    rows = db.execute(
        select(CourseMembership, ToolUser)
        .join(ToolUser, ToolUser.id == CourseMembership.user_id)
        .where(CourseMembership.course_id == course_id)
        .order_by(ToolUser.display_name)
    ).all()
    latest = db.scalar(
        select(RosterSyncJob).where(RosterSyncJob.course_id == course_id).order_by(RosterSyncJob.started_at.desc())
    )
    return {
        "members": [
            {
                "user_id": person.id,
                "display_name": person.display_name,
                "pseudonym": person.pseudonym,
                "role": member.role,
                "section": member.section,
                "status": member.status,
                "source": member.source,
            }
            for member, person in rows
        ],
        "last_sync": None
        if latest is None
        else {
            "id": latest.id,
            "status": latest.status,
            "users_processed": latest.users_processed,
            "error": latest.error,
            "started_at": latest.started_at.isoformat(),
            "finished_at": latest.finished_at.isoformat() if latest.finished_at else None,
        },
    }


@router.post("/courses/{course_id}/roster/refresh")
def roster_refresh(course_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        return refresh_roster(db, user, course_id)
    except DomainError as exc:
        return _error(exc)


@router.post("/courses/{course_id}/activities")
def post_activity(course_id: str, body: ActivityIn, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        activity = create_activity(db, user, course_id, body.model_dump())
    except DomainError as exc:
        return _error(exc)
    return {"id": activity.id, "status": activity.status}


@router.get("/activities/{activity_id}")
def get_activity(activity_id: str, preview: bool = False, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    activity = db.get(ActivityDefinition, activity_id)
    if activity is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "The activity was not found."})
    try:
        return learner_activity_view(db, user, activity, preview)
    except DomainError as exc:
        return _error(exc)


@router.put("/activities/{activity_id}/draft")
def put_draft(activity_id: str, body: DraftIn, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        version = save_activity_draft(db, user, activity_id, body.content, body.description)
    except DomainError as exc:
        return _error(exc)
    return {"version_id": version.id, "version_number": version.version_number, "published": version.published_at is not None}


@router.post("/activities/{activity_id}/publish")
def post_publish(activity_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        activity = publish_activity(db, user, activity_id)
    except DomainError as exc:
        return _error(exc)
    return {"id": activity.id, "status": activity.status, "version_id": activity.current_version_id}


@router.post("/activities/{activity_id}/sections")
def post_section(activity_id: str, body: SectionIn, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        return complete_section(db, user, activity_id, body.section_id)
    except DomainError as exc:
        return _error(exc)


@router.post("/activities/{activity_id}/attempts")
def post_attempt(activity_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        return start_attempt(db, user, activity_id)
    except DomainError as exc:
        return _error(exc)


@router.post("/activities/{activity_id}/heartbeat")
def heartbeat(activity_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        return record_heartbeat(db, user, activity_id)
    except DomainError as exc:
        return _error(exc)


@router.put("/attempts/{attempt_id}/responses")
def put_response(attempt_id: str, body: ResponseIn, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        return save_response(db, user, attempt_id, body.question_id, body.response)
    except DomainError as exc:
        return _error(exc)


@router.post("/attempts/{attempt_id}/submit")
def post_submit(attempt_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        return submit_attempt(db, user, attempt_id)
    except DomainError as exc:
        return _error(exc)


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    from app.models import ActivityVersion

    record, user = principal
    attempt = db.get(AssessmentAttempt, attempt_id)
    if attempt is None or (attempt.user_id != user.id and user.primary_role == "learner"):
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "The attempt was not found."})
    if attempt.user_id != user.id:
        from app.services.learning import assert_course_teacher

        try:
            assert_course_teacher(db, user, attempt.course_id)
        except DomainError as exc:
            return _error(exc)
    version = db.get(ActivityVersion, attempt.activity_version_id)
    from app.services.learning import _attempt_payload

    return _attempt_payload(db, attempt, version, include_feedback=attempt.state == "graded")


@router.get("/grade-sync")
def grade_sync(course_id: str | None = None, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    query = select(GradeSyncJob)
    if user.primary_role != "administrator":
        taught = [
            row.course_id
            for row in db.scalars(
                select(CourseMembership).where(
                    CourseMembership.user_id == user.id,
                    CourseMembership.role.in_(["instructor", "teachingassistant"]),
                )
            ).all()
        ]
        if not taught:
            return {"jobs": []}
        query = query.where(GradeSyncJob.course_id.in_(taught))
    if course_id:
        query = query.where(GradeSyncJob.course_id == course_id)
    rows = db.scalars(query.order_by(GradeSyncJob.updated_at.desc()).limit(200)).all()
    return {
        "jobs": [
            {
                "id": row.id,
                "course_id": row.course_id,
                "activity_id": row.activity_id,
                "user_id": row.user_id,
                "raw_score": float(row.raw_score),
                "max_score": float(row.max_score),
                "status": row.status,
                "verification_source": row.verification_source,
                "last_error": row.last_error,
                "data_origin": row.data_origin,
                "attempt_count": row.attempt_count,
            }
            for row in rows
        ]
    }


@router.post("/grade-sync/{job_id}/retry")
def grade_retry(job_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        job = retry_grade(db, user, job_id)
    except DomainError as exc:
        return _error(exc)
    return {"id": job.id, "status": job.status, "verification_source": job.verification_source, "last_error": job.last_error}


@router.get("/learning-events")
def events(
    course_id: str | None = None,
    status: str | None = None,
    verb: str | None = None,
    principal=Depends(principal),
    db: Session = Depends(get_db),
) -> dict:
    _record, user = principal
    query = select(LearningEventOutbox)
    if user.primary_role == "learner":
        query = query.where(LearningEventOutbox.user_id == user.id)
    elif user.primary_role != "administrator":
        taught = [
            row.course_id
            for row in db.scalars(select(CourseMembership).where(CourseMembership.user_id == user.id)).all()
        ]
        query = query.where(LearningEventOutbox.course_id.in_(taught or ["__none__"]))
    if course_id:
        query = query.where(LearningEventOutbox.course_id == course_id)
    if status:
        query = query.where(LearningEventOutbox.status == status)
    if verb:
        query = query.where(LearningEventOutbox.verb_key == verb)
    rows = db.scalars(query.order_by(LearningEventOutbox.created_at.desc()).limit(100)).all()
    return {
        "events": [
            {
                "id": row.id,
                "statement_id": row.statement_id,
                "verb": row.verb_key,
                "status": row.status,
                "course_id": row.course_id,
                "activity_id": row.activity_id,
                "delivery_count": row.delivery_count,
                "last_error": row.last_error,
                "data_origin": row.data_origin,
                "created_at": row.created_at.isoformat(),
                "statement": row.payload,
            }
            for row in rows
        ]
    }


@router.post("/learning-events/{event_id}/retry")
def event_retry(event_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    try:
        row = retry_event(db, user, event_id)
    except DomainError as exc:
        return _error(exc)
    return {"id": row.id, "status": row.status, "last_error": row.last_error}


@router.get("/search")
def find(q: str = "", principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    return search(db, user, q)


@router.get("/operations/summary")
def ops(principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    if user.primary_role != "administrator":
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Operations is limited to administrators."})
    return operations_summary(db)


@router.get("/operations/failures")
def failures(principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    if user.primary_role not in {"administrator", "instructor"}:
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Failure records are limited to staff."})
    rows = db.scalars(select(IntegrationFailure).order_by(IntegrationFailure.created_at.desc()).limit(100)).all()
    return {
        "failures": [
            {
                "id": row.id,
                "component": row.component,
                "category": row.category,
                "message": row.message,
                "correlation_id": row.correlation_id,
                "retry_state": row.retry_state,
                "data_origin": row.data_origin,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    }


@router.get("/platforms")
def platforms(principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    if user.primary_role != "administrator":
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Platform registration is limited to administrators."})
    rows = db.scalars(select(PlatformRegistration)).all()
    payload = []
    for row in rows:
        deployments = db.scalars(select(PlatformDeployment).where(PlatformDeployment.platform_id == row.id)).all()
        payload.append(
            {
                "id": row.id,
                "name": row.name,
                "issuer": row.issuer,
                "client_id": row.client_id,
                "status": row.status,
                "auth_login_url": row.auth_login_url,
                "jwks_url": row.jwks_url,
                "deployments": [item.deployment_id for item in deployments],
            }
        )
    return {"platforms": payload}


@router.post("/platforms")
def register_platform(body: PlatformIn, request: Request, db: Session = Depends(get_db)) -> dict:
    token = request.headers.get("x-bootstrap-token", "")
    settings = get_settings()
    record = current_session(request, db)
    allowed = False
    if settings.bootstrap_token and token == settings.bootstrap_token:
        allowed = True
    elif record is not None:
        user = get_user(db, record.user_id)
        allowed = user.primary_role == "administrator"
    if not allowed:
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Platform registration requires an administrator or the bootstrap token."})
    existing = db.scalar(
        select(PlatformRegistration).where(
            PlatformRegistration.issuer == body.issuer,
            PlatformRegistration.client_id == body.client_id,
        )
    )
    if existing is None:
        existing = PlatformRegistration(
            name=body.name,
            issuer=body.issuer,
            client_id=body.client_id,
            auth_login_url=body.auth_login_url,
            token_url=body.token_url,
            jwks_url=body.jwks_url,
            status="active",
            data_origin="configured",
        )
        db.add(existing)
        db.flush()
    else:
        existing.auth_login_url = body.auth_login_url
        existing.token_url = body.token_url
        existing.jwks_url = body.jwks_url
        existing.status = "active"
    deployment = db.scalar(
        select(PlatformDeployment).where(
            PlatformDeployment.platform_id == existing.id,
            PlatformDeployment.deployment_id == body.deployment_id,
        )
    )
    if deployment is None:
        db.add(PlatformDeployment(platform_id=existing.id, deployment_id=body.deployment_id, name=body.name))
    return {"id": existing.id, "issuer": existing.issuer, "deployment_id": body.deployment_id, "status": existing.status}


@router.post("/lti/deep-link")
def deep_link(body: DeepLinkIn, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    record, user = principal
    try:
        return deep_link_form(db, user, record, body.activity_ids)
    except (DomainError, LtiError) as exc:
        return _error(exc)


@router.get("/reports/courses/{course_id}")
def report(course_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    record, user = principal
    try:
        payload = analytics_payload(db, user, course_id, None)
    except DomainError as exc:
        return _error(exc)
    db.add(
        ReportRun(
            course_id=course_id,
            requested_by=user.id,
            report_type="course_progress",
            definition={
                "completion": "Learners who completed every required published activity / active learner enrolments.",
                "sources": ["learner_progress", "assessment_attempts", "grade_sync_jobs", "learning_event_outbox"],
            },
        )
    )
    payload["report_note"] = "Figures are calculated from LearnOps records for this course. A synthetic_seed origin means the cohort was loaded for demonstration."
    payload["requested_by"] = user.pseudonym
    _ = record
    return payload


@router.get("/reports/courses/{course_id}/export")
def report_csv(course_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> Response:
    _record, user = principal
    try:
        payload = analytics_payload(db, user, course_id, None)
    except DomainError as exc:
        return _error(exc)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["metric", "numerator", "denominator", "ratio", "definition", "source"])
    for name, metric in payload["metrics"].items():
        if not isinstance(metric, dict) or "definition" not in metric:
            continue
        writer.writerow(
            [
                name,
                metric.get("numerator", ""),
                metric.get("denominator", ""),
                metric.get("ratio", metric.get("value", "")),
                metric.get("definition", ""),
                metric.get("source", ""),
            ]
        )
    return Response(
        buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{course_id}-progress.csv"'},
    )


@router.get("/accessibility/runs")
def a11y_runs(principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, _user = principal
    runs = db.scalars(select(AccessibilityTestRun).order_by(AccessibilityTestRun.created_at.desc())).all()
    findings = db.scalars(select(AccessibilityFinding).order_by(AccessibilityFinding.created_at.desc())).all()
    checks = db.scalars(select(ManualA11yCheck)).all()
    return {
        "runs": [
            {
                "id": row.id,
                "tool": row.tool,
                "git_commit": row.git_commit,
                "pages": row.pages,
                "violation_count": row.violation_count,
                "status": row.status,
                "note": row.note,
                "created_at": row.created_at.isoformat(),
            }
            for row in runs
        ],
        "findings": [
            {
                "id": row.id,
                "page": row.page,
                "rule_id": row.rule_id,
                "impact": row.impact,
                "description": row.description,
                "reproduction": row.reproduction,
                "remediation": row.remediation,
                "status": row.status,
                "source": row.source,
            }
            for row in findings
        ],
        "manual_checks": [
            {"id": row.id, "area": row.area, "procedure": row.procedure, "result": row.result, "notes": row.notes}
            for row in checks
        ],
        "conformance_note": "An automated scan does not establish WCAG 2.2 AA conformance.",
    }


@router.post("/accessibility/runs")
def post_run(body: RunIn, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    if user.primary_role not in {"administrator", "instructor"}:
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Recording a test run is limited to staff."})
    run = AccessibilityTestRun(
        tool=body.tool,
        git_commit=body.git_commit,
        pages=body.pages,
        violation_count=body.violation_count,
        status=body.status,
        note=body.note,
    )
    db.add(run)
    db.flush()
    for finding in body.findings:
        db.add(
            AccessibilityFinding(
                run_id=run.id,
                page=finding.page,
                rule_id=finding.rule_id,
                impact=finding.impact,
                description=finding.description,
                reproduction=finding.reproduction,
                remediation=finding.remediation,
                status=finding.status,
                source="automated",
            )
        )
    return {"id": run.id}


@router.patch("/accessibility/checks/{check_id}")
def patch_check(check_id: str, body: ManualIn, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    _record, user = principal
    if user.primary_role not in {"administrator", "instructor"}:
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Manual checks are recorded by staff."})
    row = db.get(ManualA11yCheck, check_id)
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "The checklist item was not found."})
    row.result = body.result
    row.notes = body.notes
    row.tester = body.tester or user.display_name
    row.updated_at = utcnow()
    return {"id": row.id, "result": row.result}


@router.get("/content/activities/{activity_id}/export")
def export_activity(activity_id: str, principal=Depends(principal), db: Session = Depends(get_db)) -> dict:
    from app.models import ActivityVersion
    from app.services.learning import assert_course_author, load_activity

    _record, user = principal
    try:
        activity = load_activity(db, activity_id)
        assert_course_author(db, user, activity.course_id)
    except DomainError as exc:
        return _error(exc)
    version = db.get(ActivityVersion, activity.current_version_id) if activity.current_version_id else None
    return {
        "format": "learnops-activity",
        "format_version": 1,
        "activity": {
            "title": activity.title,
            "type": activity.activity_type,
            "slug": activity.slug,
            "learning_objectives": (version.content or {}).get("learning_objectives", []) if version else [],
            "sections": (version.content or {}).get("sections", []) if version else [],
            "questions": (version.content or {}).get("questions", []) if version else [],
        },
    }


@lti_router.get("/lti/jwks")
def public_jwks() -> dict:
    return jwks()


@lti_router.api_route("/lti/login", methods=["GET", "POST"])
async def lti_login(request: Request, db: Session = Depends(get_db)) -> Response:
    if not limiter.allow("lti-login", 60, 60):
        return JSONResponse(status_code=429, content={"error": {"code": "rate_limited", "message": "Too many login initiations."}})
    if request.method == "POST":
        form = await request.form()
        params = {key: str(value) for key, value in form.items()}
    else:
        params = {key: value for key, value in request.query_params.items()}
    try:
        location, cookie = begin_login(db, params)
    except LtiError as exc:
        from app.models import LaunchAudit

        db.add(LaunchAudit(success=False, issuer=params.get("iss", ""), client_id=params.get("client_id", ""), error_category=exc.category))
        return JSONResponse(status_code=400, content={"error": {"code": exc.category, "message": exc.message}})
    response = RedirectResponse(location, status_code=302)
    response.set_cookie(LTI_COOKIE, cookie, max_age=600, **cookie_params())
    return response


@lti_router.post("/lti/launch")
async def lti_launch(request: Request, db: Session = Depends(get_db)) -> Response:
    form = await request.form()
    id_token = str(form.get("id_token", ""))
    state = str(form.get("state", ""))
    try:
        validated = validate_launch(db, id_token, state, request.cookies.get(LTI_COOKIE))
        _record, ticket, destination = establish_lti_session(db, validated)
    except LtiError as exc:
        from app.models import LaunchAudit

        db.add(LaunchAudit(success=False, error_category=exc.category, message_type="launch"))
        db.add(
            IntegrationFailure(
                component="lti",
                category=exc.category,
                message=exc.message,
                retry_state="open",
                data_origin="live",
            )
        )
        return HTMLResponse(_launch_error(exc.message), status_code=400)
    settings = get_settings()
    target = f"{settings.public_base_url.rstrip('/')}/session/established?ticket={ticket.id}&next={destination}"
    response = RedirectResponse(target, status_code=303)
    response.delete_cookie(LTI_COOKIE, path="/")
    return response


def _launch_error(message: str) -> str:
    safe = (
        message.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>LearnOps launch</title></head>
<body><main><h1>LearnOps could not open this launch</h1><p>{safe}</p>
<p>If this page was embedded, open the activity in a new window from Moodle and try again.</p></main></body></html>"""


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="LearnOps", version=__version__, description="Learning integration, assessment, and analytics.")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Correlation-Id"] = request.headers.get("x-correlation-id", "")
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    app.include_router(lti_router)
    app.include_router(router)

    @app.on_event("startup")
    def _startup() -> None:
        init_database()
        from app.lti.keys import ensure_tool_keys

        ensure_tool_keys()
        if settings.auto_seed:
            from app.db import get_session_factory

            db = get_session_factory()()
            try:
                seed(db)
                db.commit()
            finally:
                db.close()
        if settings.worker_enabled and not getattr(app.state, "worker_started", False):
            app.state.stop_worker = start_worker()
            app.state.worker_started = True

    return app


# Imported by uvicorn as app.main:app
app = create_app()
