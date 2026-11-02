"""Persistence model for LearnOps.

Moodle remains authoritative for LMS accounts, enrolments, and the gradebook.
These tables store tool-side activities, attempts, progress, and integration evidence.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class PlatformRegistration(Base):
    __tablename__ = "platform_registrations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    issuer: Mapped[str] = mapped_column(String(500))
    client_id: Mapped[str] = mapped_column(String(200))
    auth_login_url: Mapped[str] = mapped_column(String(1000))
    token_url: Mapped[str] = mapped_column(String(1000))
    jwks_url: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(40), default="active")
    data_origin: Mapped[str] = mapped_column(String(40), default="configured")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (UniqueConstraint("issuer", "client_id", name="uq_platform_issuer_client"),)


class PlatformDeployment(Base):
    __tablename__ = "platform_deployments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    platform_id: Mapped[str] = mapped_column(ForeignKey("platform_registrations.id"), index=True)
    deployment_id: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint("platform_id", "deployment_id", name="uq_platform_deployment"),
    )


class ToolUser(Base):
    __tablename__ = "tool_users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    display_name: Mapped[str] = mapped_column(String(200))
    given_name: Mapped[str] = mapped_column(String(120), default="")
    family_name: Mapped[str] = mapped_column(String(120), default="")
    primary_role: Mapped[str] = mapped_column(String(40), default="learner")
    pseudonym: Mapped[str] = mapped_column(String(64), unique=True)
    data_origin: Mapped[str] = mapped_column(String(40), default="live")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PlatformUserMapping(Base):
    __tablename__ = "platform_user_mappings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    platform_id: Mapped[str] = mapped_column(ForeignKey("platform_registrations.id"), index=True)
    deployment_id: Mapped[str] = mapped_column(String(200), default="")
    subject: Mapped[str] = mapped_column(String(300))
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint(
            "platform_id", "deployment_id", "subject", name="uq_platform_subject"
        ),
    )


class CourseContext(Base):
    __tablename__ = "course_contexts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text, default="")
    platform_id: Mapped[str | None] = mapped_column(
        ForeignKey("platform_registrations.id"), nullable=True
    )
    lms_context_id: Mapped[str] = mapped_column(String(300), default="")
    lms_context_label: Mapped[str] = mapped_column(String(200), default="")
    nrps_memberships_url: Mapped[str] = mapped_column(String(1000), default="")
    data_origin: Mapped[str] = mapped_column(String(40), default="synthetic_seed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CourseMembership(Base):
    __tablename__ = "course_memberships"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("course_contexts.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    role: Mapped[str] = mapped_column(String(40))
    section: Mapped[str] = mapped_column(String(40), default="A")
    status: Mapped[str] = mapped_column(String(40), default="Active")
    source: Mapped[str] = mapped_column(String(40), default="seed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (UniqueConstraint("course_id", "user_id", name="uq_course_user"),)


class LearningObjective(Base):
    __tablename__ = "learning_objectives"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("course_contexts.id"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    statement: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, default=0)


class ActivityDefinition(Base):
    __tablename__ = "activity_definitions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("course_contexts.id"), index=True)
    activity_type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    slug: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(40), default="draft")
    current_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    gradable: Mapped[bool] = mapped_column(Boolean, default=False)
    required: Mapped[bool] = mapped_column(Boolean, default=True)
    module_title: Mapped[str] = mapped_column(String(200), default="")
    position: Mapped[int] = mapped_column(Integer, default=0)
    estimated_minutes: Mapped[int] = mapped_column(Integer, default=15)
    data_origin: Mapped[str] = mapped_column(String(40), default="synthetic_seed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (UniqueConstraint("course_id", "slug", name="uq_course_activity_slug"),)


class ActivityVersion(Base):
    __tablename__ = "activity_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    activity_id: Mapped[str] = mapped_column(ForeignKey("activity_definitions.id"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[dict] = mapped_column(JSON)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint("activity_id", "version_number", name="uq_activity_version"),
    )


class ActivityPrerequisite(Base):
    __tablename__ = "activity_prerequisites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    activity_id: Mapped[str] = mapped_column(ForeignKey("activity_definitions.id"), index=True)
    prerequisite_activity_id: Mapped[str] = mapped_column(
        ForeignKey("activity_definitions.id"), index=True
    )
    rule: Mapped[str] = mapped_column(String(40), default="completed")

    __table_args__ = (
        UniqueConstraint("activity_id", "prerequisite_activity_id", name="uq_prerequisite"),
    )


class ObjectiveAlignment(Base):
    __tablename__ = "objective_alignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    activity_id: Mapped[str] = mapped_column(ForeignKey("activity_definitions.id"), index=True)
    objective_id: Mapped[str] = mapped_column(ForeignKey("learning_objectives.id"), index=True)

    __table_args__ = (
        UniqueConstraint("activity_id", "objective_id", name="uq_objective_alignment"),
    )


class ResourceLink(Base):
    __tablename__ = "resource_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    platform_id: Mapped[str] = mapped_column(ForeignKey("platform_registrations.id"))
    deployment_id: Mapped[str] = mapped_column(String(200))
    course_id: Mapped[str | None] = mapped_column(ForeignKey("course_contexts.id"), nullable=True)
    activity_id: Mapped[str | None] = mapped_column(
        ForeignKey("activity_definitions.id"), nullable=True
    )
    resource_link_id: Mapped[str] = mapped_column(String(300))
    context_id: Mapped[str] = mapped_column(String(300), default="")
    context_title: Mapped[str] = mapped_column(String(300), default="")
    lineitem_url: Mapped[str] = mapped_column(String(1000), default="")
    lineitems_url: Mapped[str] = mapped_column(String(1000), default="")
    ags_scopes: Mapped[list] = mapped_column(JSON, default=list)
    nrps_memberships_url: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint(
            "platform_id", "deployment_id", "resource_link_id", name="uq_resource_link"
        ),
    )


class ActivityCheckpoint(Base):
    __tablename__ = "activity_checkpoints"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    activity_version_id: Mapped[str] = mapped_column(ForeignKey("activity_versions.id"))
    section_id: Mapped[str] = mapped_column(String(80))
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint(
            "user_id", "activity_version_id", "section_id", name="uq_checkpoint"
        ),
    )


class AssessmentAttempt(Base):
    __tablename__ = "assessment_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    activity_id: Mapped[str] = mapped_column(ForeignKey("activity_definitions.id"), index=True)
    activity_version_id: Mapped[str] = mapped_column(ForeignKey("activity_versions.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    course_id: Mapped[str] = mapped_column(ForeignKey("course_contexts.id"), index=True)
    attempt_number: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(40), default="in_progress")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    time_multiplier: Mapped[float] = mapped_column(Numeric(6, 2), default=1)
    raw_score: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    max_score: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    normalised_score: Mapped[float | None] = mapped_column(Numeric(8, 6), nullable=True)
    passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    data_origin: Mapped[str] = mapped_column(String(40), default="live")

    __table_args__ = (
        UniqueConstraint(
            "activity_version_id", "user_id", "attempt_number", name="uq_attempt_number"
        ),
        Index("ix_attempt_user_activity", "user_id", "activity_id"),
    )


class AssessmentResponse(Base):
    __tablename__ = "assessment_responses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    attempt_id: Mapped[str] = mapped_column(ForeignKey("assessment_attempts.id"), index=True)
    question_id: Mapped[str] = mapped_column(String(80))
    response: Mapped[dict] = mapped_column(JSON)
    awarded: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    max_marks: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    feedback: Mapped[str] = mapped_column(Text, default="")

    __table_args__ = (UniqueConstraint("attempt_id", "question_id", name="uq_attempt_question"),)


class GradingResult(Base):
    __tablename__ = "grading_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    attempt_id: Mapped[str] = mapped_column(ForeignKey("assessment_attempts.id"), unique=True)
    raw_score: Mapped[float] = mapped_column(Numeric(10, 4))
    max_score: Mapped[float] = mapped_column(Numeric(10, 4))
    normalised_score: Mapped[float] = mapped_column(Numeric(8, 6))
    passed: Mapped[bool] = mapped_column(Boolean)
    pass_threshold: Mapped[float] = mapped_column(Numeric(8, 6))
    detail: Mapped[dict] = mapped_column(JSON)
    graded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GradebookLineItem(Base):
    __tablename__ = "gradebook_line_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    activity_id: Mapped[str] = mapped_column(ForeignKey("activity_definitions.id"), index=True)
    course_id: Mapped[str] = mapped_column(ForeignKey("course_contexts.id"))
    platform_id: Mapped[str | None] = mapped_column(
        ForeignKey("platform_registrations.id"), nullable=True
    )
    resource_link_id: Mapped[str] = mapped_column(String(300), default="")
    lineitem_url: Mapped[str] = mapped_column(String(1000), default="")
    score_maximum: Mapped[float] = mapped_column(Numeric(10, 4), default=100)
    label: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GradeSyncJob(Base):
    __tablename__ = "grade_sync_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    attempt_id: Mapped[str] = mapped_column(ForeignKey("assessment_attempts.id"), index=True)
    line_item_id: Mapped[str | None] = mapped_column(
        ForeignKey("gradebook_line_items.id"), nullable=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"))
    activity_id: Mapped[str] = mapped_column(ForeignKey("activity_definitions.id"))
    course_id: Mapped[str] = mapped_column(ForeignKey("course_contexts.id"))
    raw_score: Mapped[float] = mapped_column(Numeric(10, 4))
    max_score: Mapped[float] = mapped_column(Numeric(10, 4))
    normalised_score: Mapped[float] = mapped_column(Numeric(8, 6))
    status: Mapped[str] = mapped_column(String(40), default="pending")
    verification_source: Mapped[str] = mapped_column(String(40), default="unverified")
    remote_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
    grade_revision: Mapped[int] = mapped_column(Integer, default=1)
    data_origin: Mapped[str] = mapped_column(String(40), default="live")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (Index("ix_grade_sync_status", "status"),)


class LearnerProgress(Base):
    __tablename__ = "learner_progress"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    course_id: Mapped[str] = mapped_column(ForeignKey("course_contexts.id"), index=True)
    activity_id: Mapped[str] = mapped_column(ForeignKey("activity_definitions.id"), index=True)
    activity_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    state: Mapped[str] = mapped_column(String(40), default="not_started")
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    mastered: Mapped[bool] = mapped_column(Boolean, default=False)
    score_ratio: Mapped[float | None] = mapped_column(Numeric(8, 6), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    data_origin: Mapped[str] = mapped_column(String(40), default="live")

    __table_args__ = (
        UniqueConstraint("user_id", "activity_id", name="uq_user_activity_progress"),
    )


class LearningEventOutbox(Base):
    __tablename__ = "learning_event_outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    statement_id: Mapped[str] = mapped_column(String(36), unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    course_id: Mapped[str | None] = mapped_column(ForeignKey("course_contexts.id"), nullable=True)
    activity_id: Mapped[str | None] = mapped_column(
        ForeignKey("activity_definitions.id"), nullable=True
    )
    verb_key: Mapped[str] = mapped_column(String(40))
    event_key: Mapped[str] = mapped_column(String(200), unique=True)
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(40), default="pending")
    delivery_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
    data_origin: Mapped[str] = mapped_column(String(40), default="live")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("ix_outbox_status", "status"),)


class XapiDeliveryAttempt(Base):
    __tablename__ = "xapi_delivery_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    outbox_id: Mapped[str] = mapped_column(ForeignKey("learning_event_outbox.id"), index=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ActiveTimeSample(Base):
    __tablename__ = "active_time_samples"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    activity_id: Mapped[str] = mapped_column(ForeignKey("activity_definitions.id"))
    seconds: Mapped[int] = mapped_column(Integer)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LtiLoginState(Base):
    __tablename__ = "lti_login_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    state: Mapped[str] = mapped_column(String(200), unique=True)
    nonce: Mapped[str] = mapped_column(String(200), unique=True)
    issuer: Mapped[str] = mapped_column(String(500))
    client_id: Mapped[str] = mapped_column(String(200))
    target_link_uri: Mapped[str] = mapped_column(String(1000))
    deployment_id: Mapped[str] = mapped_column(String(200), default="")
    cookie_token: Mapped[str] = mapped_column(String(200))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UsedNonce(Base):
    __tablename__ = "used_nonces"

    nonce: Mapped[str] = mapped_column(String(200), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AppSession(Base):
    __tablename__ = "app_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    source: Mapped[str] = mapped_column(String(20))
    course_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    activity_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    platform_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    deployment_id: Mapped[str] = mapped_column(String(200), default="")
    message_type: Mapped[str] = mapped_column(String(80), default="")
    launch_context: Mapped[dict] = mapped_column(JSON, default=dict)
    csrf_token: Mapped[str] = mapped_column(String(80))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LaunchTicket(Base):
    __tablename__ = "launch_tickets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("app_sessions.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RosterSyncJob(Base):
    __tablename__ = "roster_sync_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("course_contexts.id"), index=True)
    platform_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="pending")
    users_processed: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IntegrationFailure(Base):
    __tablename__ = "integration_failures"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    component: Mapped[str] = mapped_column(String(40), index=True)
    category: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)
    correlation_id: Mapped[str] = mapped_column(String(64), default="")
    course_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    activity_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    retry_state: Mapped[str] = mapped_column(String(40), default="open")
    data_origin: Mapped[str] = mapped_column(String(40), default="live")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LaunchAudit(Base):
    __tablename__ = "launch_audits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    success: Mapped[bool] = mapped_column(Boolean)
    issuer: Mapped[str] = mapped_column(String(500), default="")
    client_id: Mapped[str] = mapped_column(String(200), default="")
    deployment_id: Mapped[str] = mapped_column(String(200), default="")
    message_type: Mapped[str] = mapped_column(String(80), default="")
    error_category: Mapped[str] = mapped_column(String(80), default="")
    course_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ServiceTokenCache(Base):
    __tablename__ = "service_token_cache"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    platform_id: Mapped[str] = mapped_column(ForeignKey("platform_registrations.id"))
    scope: Mapped[str] = mapped_column(String(800))
    access_token: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("platform_id", "scope", name="uq_token_scope"),)


class AccessibilityTestRun(Base):
    __tablename__ = "accessibility_test_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tool: Mapped[str] = mapped_column(String(80))
    git_commit: Mapped[str] = mapped_column(String(80), default="")
    pages: Mapped[list] = mapped_column(JSON, default=list)
    violation_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(40), default="completed")
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AccessibilityFinding(Base):
    __tablename__ = "accessibility_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("accessibility_test_runs.id"), nullable=True
    )
    page: Mapped[str] = mapped_column(String(200))
    rule_id: Mapped[str] = mapped_column(String(120))
    impact: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(Text)
    reproduction: Mapped[str] = mapped_column(Text, default="")
    remediation: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(40), default="open")
    source: Mapped[str] = mapped_column(String(40), default="automated")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ManualA11yCheck(Base):
    __tablename__ = "manual_a11y_checks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    area: Mapped[str] = mapped_column(String(80))
    procedure: Mapped[str] = mapped_column(Text)
    result: Mapped[str] = mapped_column(String(40), default="not_run")
    notes: Mapped[str] = mapped_column(Text, default="")
    tester: Mapped[str] = mapped_column(String(120), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LearnerGoal(Base):
    __tablename__ = "learner_goals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    course_id: Mapped[str] = mapped_column(ForeignKey("course_contexts.id"))
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReflectionNote(Base):
    __tablename__ = "reflection_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    activity_id: Mapped[str] = mapped_column(ForeignKey("activity_definitions.id"))
    body: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (UniqueConstraint("user_id", "activity_id", name="uq_reflection"),)


class ReportRun(Base):
    __tablename__ = "report_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("course_contexts.id"))
    requested_by: Mapped[str] = mapped_column(ForeignKey("tool_users.id"))
    report_type: Mapped[str] = mapped_column(String(80))
    definition: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action: Mapped[str] = mapped_column(String(80))
    target: Mapped[str] = mapped_column(String(200), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Accommodation(Base):
    __tablename__ = "accommodations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("tool_users.id"), index=True)
    course_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    time_multiplier: Mapped[float] = mapped_column(Numeric(6, 2), default=1)
    untimed: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(String(300), default="")
