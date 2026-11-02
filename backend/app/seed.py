"""Northstar Learning Institute demonstration cohort.

Records are internally consistent: scores come from the grading engine, progress
comes from the progress rules, and xAPI payloads are real statements. Historical
rows are labelled synthetic_seed and are not described as live Moodle writes.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assessments import grade_assessment
from app.models import (
    AccessibilityFinding,
    AccessibilityTestRun,
    ActivityDefinition,
    ActivityPrerequisite,
    ActivityVersion,
    AssessmentAttempt,
    AssessmentResponse,
    CourseContext,
    CourseMembership,
    GradeSyncJob,
    GradingResult,
    IntegrationFailure,
    LaunchAudit,
    LearningEventOutbox,
    LearningObjective,
    ManualA11yCheck,
    ObjectiveAlignment,
    ToolUser,
    utcnow,
)
from app.progress.engine import recompute_progress
from app.xapi.statements import build_statement, score_result, statement_id_for

FIRST = [
    "Imani", "Leo", "Sofia", "Harun", "Mei", "Owen", "Aisha", "Nikolai", "Freya", "Jamal",
    "Priyanka", "Ellis", "Noor", "Theo", "Amara", "Hugo", "Leila", "Soren", "Yara", "Felix",
    "Hana", "Idris", "Marta", "Kenji", "Amina", "Rowan", "Selam", "Victor", "Chioma", "Lars",
    "Nadia", "Omar", "Bea", "Tariq", "Ines", "Pavel", "Ruthie", "Samir", "Tove", "Wesley",
    "Xia", "Yusuf", "Zola", "Arthur", "Basma", "Cai", "Dalia", "Eben", "Farah", "Gita",
    "Hassan", "Iris", "Jasmin", "Kofi", "Lina", "Malik", "Nia", "Orla", "Petra", "Quinn",
]
LAST = [
    "Abebe", "Berg", "Costa", "Diallo", "Evans", "Farouk", "Garcia", "Hughes", "Ibrahim", "Jensen",
    "Khan", "Larsson", "Mensah", "Novak", "Okafor", "Petrov", "Quintero", "Rossi", "Sato", "Traore",
    "Ueda", "Varga", "Walsh", "Xu", "Yilmaz", "Zimmer", "Almeida", "Becker", "Chowdhury", "Duarte",
    "Elsherif", "Fontaine", "Gupta", "Haddad", "Ivanov", "Johansson", "Kimura", "Lopez", "Moreau", "Nakamura",
    "Osei", "Park", "Rahman", "Silva", "Tanaka", "Usman", "Vogel", "Wang", "Yeboah", "Zhou",
    "Adeyemi", "Brown", "Carter", "Dawson", "Edwards", "Fischer", "Green", "Hassan", "Iqbal", "Jones",
]


def _id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://learnops.local/seed/{name}"))


def seed(db: Session) -> bool:
    if db.scalar(select(CourseContext).where(CourseContext.code == "DA101")):
        return False
    instructors = _people(
        [
            ("instructor-amira", "Amira Shah", "instructor"),
            ("instructor-jonah", "Jonah Adeyemi", "instructor"),
            ("instructor-priya", "Priya Raman", "instructor"),
            ("instructor-helen", "Helen Okonkwo", "instructor"),
            ("instructor-mateo", "Mateo Alvarez", "instructor"),
            ("instructor-ruth", "Ruth Bergman", "instructor"),
        ]
    )
    admin = _people([("admin-nia", "Nia Okeke", "administrator")])[0]
    learners = []
    for index in range(60):
        learners.append(
            _user(
                "learner-01" if index == 0 else f"learner-{index + 1:02d}",
                f"{FIRST[index]} {LAST[index]}",
                "learner",
            )
        )
    for person in instructors + [admin] + learners:
        db.add(person)
    db.flush()

    catalogue = _catalogue()
    courses = []
    for spec in catalogue:
        course = CourseContext(
            id=_id(spec["code"]),
            code=spec["code"],
            title=spec["title"],
            summary=spec["summary"],
            data_origin="synthetic_seed",
        )
        db.add(course)
        courses.append(course)
    db.flush()

    staff = {
        "DA101": [instructors[0], instructors[1]],
        "PY201": [instructors[2], instructors[3]],
        "FT301": [instructors[4]],
        "DS401": [instructors[5]],
    }
    groups = {
        "DA101": learners[0:22],
        "PY201": learners[22:40],
        "FT301": learners[40:56],
        "DS401": learners[56:60] + learners[0:12],
    }
    for course in courses:
        for index, person in enumerate(staff[course.code]):
            db.add(
                CourseMembership(
                    course_id=course.id,
                    user_id=person.id,
                    role="instructor",
                    section="A" if index == 0 else "B",
                    source="seed",
                )
            )
        for index, person in enumerate(groups[course.code]):
            db.add(
                CourseMembership(
                    course_id=course.id,
                    user_id=person.id,
                    role="learner",
                    section="A" if index % 2 == 0 else "B",
                    source="seed",
                )
            )
    db.flush()

    for course, spec in zip(courses, catalogue, strict=True):
        objectives = []
        for position, (code, statement) in enumerate(spec["objectives"]):
            objective = LearningObjective(
                id=_id(f"{course.code}:{code}"),
                course_id=course.id,
                code=code,
                statement=statement,
                position=position,
            )
            db.add(objective)
            objectives.append(objective)
        db.flush()
        made = []
        for position, activity_spec in enumerate(spec["activities"]):
            activity = ActivityDefinition(
                id=_id(f"{course.code}:{activity_spec['slug']}"),
                course_id=course.id,
                activity_type=activity_spec["type"],
                title=activity_spec["title"],
                slug=activity_spec["slug"],
                status="published",
                gradable=activity_spec.get("gradable", False),
                required=activity_spec.get("required", True),
                module_title=activity_spec["module"],
                position=position,
                estimated_minutes=activity_spec.get("minutes", 20),
                data_origin="synthetic_seed",
            )
            content = {
                "sections": activity_spec.get("sections", []),
                "questions": activity_spec.get("questions", []),
                "settings": activity_spec.get("settings", {}),
                "completion": activity_spec["completion"],
                "resources": activity_spec.get("resources", []),
                "learning_objectives": [item[0] for item in spec["objectives"]],
            }
            version = ActivityVersion(
                id=_id(f"{course.code}:{activity_spec['slug']}:v1"),
                activity_id=activity.id,
                version_number=1,
                title=activity.title,
                description=activity_spec["description"],
                content=content,
                published_at=utcnow() - timedelta(days=40),
            )
            activity.current_version_id = version.id
            db.add(activity)
            db.add(version)
            made.append((activity, version, activity_spec))
        db.flush()
        by_slug = {activity.slug: activity for activity, _version, _spec in made}
        for activity, _version, activity_spec in made:
            for slug in activity_spec.get("requires", []):
                db.add(
                    ActivityPrerequisite(
                        activity_id=activity.id,
                        prerequisite_activity_id=by_slug[slug].id,
                        rule="completed",
                    )
                )
            for code in activity_spec.get("objectives", []):
                db.add(
                    ObjectiveAlignment(
                        activity_id=activity.id,
                        objective_id=_id(f"{course.code}:{code}"),
                    )
                )
        db.flush()
        _simulate(db, course, groups[course.code], made)

    db.add(
        AccessibilityTestRun(
            tool="seed-note",
            pages=["learner home", "assessment", "atlas", "instructor analytics"],
            violation_count=0,
            status="not_a_scan",
            note="No automated scan has been imported yet. Run the Playwright accessibility suite to record a real axe-core result.",
        )
    )
    db.add(
        AccessibilityFinding(
            page="frontend/a11y-fixtures/defects.html",
            rule_id="image-alt",
            impact="critical",
            description="A fixture image outside the product interface has no alternative text.",
            reproduction="Open the fixture file used by the accessibility test, not a LearnOps workspace.",
            remediation="Give the image a text alternative. Do not copy this pattern into the product UI.",
            status="fixture",
            source="fixture",
        )
    )
    for area, procedure in MANUAL_CHECKS:
        db.add(ManualA11yCheck(area=area, procedure=procedure, result="not_run"))
    db.add(
        IntegrationFailure(
            component="lti",
            category="invalid_issuer",
            message="Demonstration record: a launch from an untrusted issuer was rejected during a tabletop exercise.",
            correlation_id=_id("failure-issuer"),
            retry_state="resolved",
            data_origin="synthetic_seed",
            resolved_at=utcnow() - timedelta(days=2),
        )
    )
    db.add(
        LaunchAudit(
            success=False,
            issuer="https://untrusted.example",
            error_category="invalid_issuer",
            message_type="LtiResourceLinkRequest",
        )
    )
    db.flush()
    return True


def _people(rows: list[tuple[str, str, str]]) -> list[ToolUser]:
    return [_user(pseudonym, name, role) for pseudonym, name, role in rows]


def _user(pseudonym: str, name: str, role: str) -> ToolUser:
    given, _, family = name.partition(" ")
    return ToolUser(
        id=_id(pseudonym),
        display_name=name,
        given_name=given,
        family_name=family,
        primary_role=role,
        pseudonym=pseudonym,
        data_origin="synthetic_seed",
    )


def _simulate(db: Session, course: CourseContext, learners: list[ToolUser], made: list) -> None:
    ordered = sorted(made, key=lambda item: item[0].position)
    for index, learner in enumerate(learners):
        profile = index % 5
        for activity, version, spec in ordered:
            if not activity.required and profile != 0:
                continue
            if profile == 4:
                continue
            if profile == 3 and activity.position > 0:
                continue
            if profile == 2 and activity.position > 3:
                continue
            if activity.activity_type == "lesson":
                sections = spec["completion"].get("required_sections") or [
                    section["id"] for section in spec.get("sections", [])
                ]
                use = sections if profile != 3 else sections[:1]
                from app.models import ActivityCheckpoint

                for section_id in use:
                    db.add(
                        ActivityCheckpoint(
                            user_id=learner.id,
                            activity_version_id=version.id,
                            section_id=section_id,
                            completed_at=utcnow() - timedelta(days=20 - activity.position),
                        )
                    )
                db.flush()
                _event(db, learner, course, activity, "completed" if profile != 3 else "progressed", f"{learner.pseudonym}:{activity.slug}:lesson")
            else:
                miss_last = profile in {1, 2}
                responses = {
                    question["id"]: _answer(question, wrong=miss_last and question is spec["questions"][-1])
                    for question in spec.get("questions", [])
                }
                graded = grade_assessment(
                    spec.get("questions", []),
                    responses,
                    float((spec.get("settings") or {}).get("pass_threshold", 0.6)),
                )
                attempt = AssessmentAttempt(
                    id=_id(f"attempt:{learner.pseudonym}:{activity.slug}"),
                    activity_id=activity.id,
                    activity_version_id=version.id,
                    user_id=learner.id,
                    course_id=course.id,
                    attempt_number=1,
                    state="graded",
                    submitted_at=utcnow() - timedelta(days=12 - min(activity.position, 10)),
                    raw_score=float(graded.raw_score),
                    max_score=float(graded.max_score),
                    normalised_score=float(graded.normalised),
                    passed=graded.passed,
                    data_origin="synthetic_seed",
                )
                db.add(attempt)
                db.flush()
                for item in graded.questions:
                    db.add(
                        AssessmentResponse(
                            attempt_id=attempt.id,
                            question_id=item.question_id,
                            response=item.response,
                            awarded=float(item.awarded),
                            max_marks=float(item.maximum),
                            correct=item.correct,
                            feedback=item.feedback,
                        )
                    )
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
                if activity.gradable:
                    failed_sync = index % 11 == 0
                    db.add(
                        GradeSyncJob(
                            attempt_id=attempt.id,
                            user_id=learner.id,
                            activity_id=activity.id,
                            course_id=course.id,
                            raw_score=float(graded.raw_score),
                            max_score=float(graded.max_score),
                            normalised_score=float(graded.normalised),
                            status="retryable_failure" if failed_sync else "synced",
                            verification_source="unverified" if failed_sync else "synthetic_seed",
                            last_error="Demonstration record: the gradebook was unreachable during the exercise." if failed_sync else "",
                            data_origin="synthetic_seed",
                            attempt_count=1 if failed_sync else 0,
                        )
                    )
                _event(
                    db,
                    learner,
                    course,
                    activity,
                    "passed" if graded.passed else "failed",
                    f"{learner.pseudonym}:{activity.slug}:result",
                    score_result(float(graded.raw_score), float(graded.max_score), graded.passed, True),
                )
            recompute_progress(db, learner.id, activity, version, origin="synthetic_seed")


def _answer(question: dict, wrong: bool) -> dict:
    kind = question["type"]
    if kind in {"single", "true_false"}:
        correct = question["correct"][0]
        if not wrong:
            return {"selected": [correct]}
        other = next(option["id"] for option in question["options"] if option["id"] != correct)
        return {"selected": [other]}
    if kind == "multiple":
        if not wrong:
            return {"selected": list(question["correct"])}
        return {"selected": [question["options"][0]["id"]]}
    if kind == "short":
        return {"text": question["accepted"][0] if not wrong else "not quite"}
    if not wrong:
        return {"number": question["expected"]}
    return {"number": float(question["expected"]) + float(question.get("tolerance", 0)) + 5}


def _event(db, learner, course, activity, verb, key, result=None) -> None:
    home = "https://learnops.local/pseudonyms"
    statement = build_statement(
        event_key=key,
        verb_key=verb,
        actor_home_page=home,
        actor_name=learner.pseudonym,
        activity_iri=f"https://learnops.local/activities/{activity.id}",
        activity_name=activity.title,
        activity_type=activity.activity_type,
        result=result,
        course_iri=f"https://learnops.local/courses/{course.id}",
        registration=str(uuid.uuid5(uuid.NAMESPACE_URL, key)),
    )
    statement["id"] = statement_id_for(key)
    pending = key.endswith("learner-01:graded-quiz:result")
    db.add(
        LearningEventOutbox(
            statement_id=statement["id"],
            user_id=learner.id,
            course_id=course.id,
            activity_id=activity.id,
            verb_key=verb,
            event_key=key,
            payload=statement,
            status="pending" if pending else "not_sent",
            data_origin="synthetic_seed",
        )
    )


def _section(sid: str, title: str, paragraphs: list[str]) -> dict:
    return {"id": sid, "title": title, "blocks": [{"type": "paragraph", "text": text} for text in paragraphs]}


def _single(qid, prompt, options, correct, ok, no, objective=None) -> dict:
    return {
        "id": qid,
        "type": "single",
        "prompt": prompt,
        "options": [{"id": key, "text": label} for key, label in options],
        "correct": [correct],
        "max_marks": 1,
        "feedback_correct": ok,
        "feedback_incorrect": no,
        "objective_id": objective,
    }


def _catalogue() -> list[dict]:
    settings = {
        "attempt_limit": 3,
        "pass_threshold": 0.6,
        "feedback_policy": "after_submit",
        "show_correct_after_submit": True,
        "time_limit_minutes": None,
        "partial_credit": True,
        "negative_marking": False,
    }
    return [
        _course(
            "DA101",
            "Introduction to Data Analytics",
            "How analysts frame a question, inspect data, and explain a result without overclaiming.",
            [
                ("DA-1", "Frame an analytical question with a defined population and measure."),
                ("DA-2", "Distinguish description from causation when reading a chart."),
                ("DA-3", "Interpret a simple distribution and a comparison of groups."),
            ],
            [
                _lesson(
                    "framing-questions",
                    "Framing an analytical question",
                    "Start with the decision the analysis is meant to inform.",
                    "Questions worth asking",
                    ["DA-1"],
                    [
                        _section("s1", "A decision, not a dataset", ["An analysis starts from a decision someone needs to make. Naming the decision keeps later charts attached to a purpose."]),
                        _section("s2", "Population and measure", ["Write down who is included and what is being counted. A percentage without a denominator is not yet a result."]),
                        _section("s3", "What would change your mind", ["State the observation that would lead you to a different recommendation. That sentence is a check on confirmation."]),
                    ],
                ),
                _lesson(
                    "reading-comparisons",
                    "Reading comparisons carefully",
                    "Charts invite stories. The stories still have to fit the comparison that was made.",
                    "Evidence in view",
                    ["DA-2"],
                    [
                        _section("s1", "What the chart can support", ["A chart of completion by module can show where completion is lower. It cannot, by itself, show why."]),
                        _section("s2", "Groups that differ", ["If two cohorts were taught differently and also started with different experience, both differences travel together."]),
                        _section("s3", "Language that stays honest", ["Prefer 'completion is lower in this module' to 'this module is poorly taught'."]),
                    ],
                    requires=["framing-questions"],
                ),
                _quiz(
                    "checkpoint-measures",
                    "knowledge_check",
                    "Checkpoint: measures and denominators",
                    "A short formative check. Completion follows submission, not a perfect score.",
                    "Checks",
                    ["DA-1", "DA-3"],
                    [
                        _single("q1", "A completion rate needs which pair of figures?", [("a", "A colour and a title"), ("b", "A numerator and a denominator"), ("c", "A prediction and a rank")], "b", "The rate is the numerator divided by the stated denominator.", "Name both the count and the population it came from."),
                        _single("q2", "Which sentence stays within the evidence?", [("a", "Module 3 caused learners to disengage."), ("b", "Completion is lower in Module 3 than in the other modules."), ("c", "Learners in Module 3 lack ability.")], "b", "The comparison is descriptive.", "Avoid a cause or a judgement the data does not contain."),
                        {
                            "id": "q3",
                            "type": "numerical",
                            "prompt": "12 of 30 enrolled learners completed every required activity. What is the completion rate as a percentage?",
                            "expected": 40,
                            "tolerance": 0.1,
                            "max_marks": 1,
                            "feedback_correct": "12 divided by 30 is 40%.",
                            "feedback_incorrect": "Divide the learners who completed every required activity by the enrolled learners.",
                        },
                    ],
                    {**settings, "pass_threshold": 0.0},
                    {"type": "checkpoint_submitted"},
                    requires=["reading-comparisons"],
                ),
                _case(requires=["checkpoint-measures"]),
                _graded(requires=["case-outlier"]),
                _lesson(
                    "optional-story",
                    "Optional: writing the finding",
                    "Practice a short finding that a colleague could check.",
                    "Going further",
                    ["DA-2"],
                    [
                        _section("s1", "Lead with the comparison", ["State the groups, the measure, and the period before you offer an interpretation."]),
                        _section("s2", "Leave the door open", ["Name one missing piece of information that would change how you read the result."]),
                    ],
                    required=False,
                ),
            ],
        ),
        _course(
            "PY201",
            "Python for Business",
            "Readable Python for people who work with tables, checks, and small automations.",
            [
                ("PY-1", "Choose a clear data structure for a small business record."),
                ("PY-2", "Write a condition that can be tested with an example."),
                ("PY-3", "Explain what a function returns, including an empty input."),
            ],
            _standard_track(
                "A ledger row",
                "Conditions worth testing",
                "Which structure fits a customer record with a name and a balance?",
                [("a", "A dictionary with named fields"), ("b", "A single unsorted string"), ("c", "A comment")],
                "a",
                "A function returns 0 for an empty list of invoices. Which test is useful?",
                [("a", "Call it with no invoices and expect 0"), ("b", "Check that the file is long"), ("c", "Rename the function until it looks formal")],
                "a",
            ),
        ),
        _course(
            "FT301",
            "Financial Technology Foundations",
            "Payments, records, and the difference between a ledger entry and a story about money.",
            [
                ("FT-1", "Describe a payment as a transfer between accounts."),
                ("FT-2", "Separate an available balance from an uncleared payment."),
                ("FT-3", "Recognise why reconciliation compares two records of the same event."),
            ],
            _standard_track(
                "A transfer, not a vibe",
                "Reconciliation",
                "A payment is best described as:",
                [("a", "A transfer recorded against accounts"), ("b", "A colour on a dashboard"), ("c", "Proof that a customer is satisfied")],
                "a",
                "Reconciliation is useful because it:",
                [("a", "Checks two records of the same event"), ("b", "Hides differences automatically"), ("c", "Replaces the ledger")],
                "a",
            ),
        ),
        _course(
            "DS401",
            "Digital Systems and Security",
            "How to reason about identity, access, and failure without treating every log line as an incident.",
            [
                ("DS-1", "Explain the difference between authentication and authorisation."),
                ("DS-2", "Identify a replayed credential as a distinct failure from a wrong password."),
                ("DS-3", "State what a log line does and does not prove."),
            ],
            _standard_track(
                "Identity and access",
                "What a log can show",
                "Authorisation answers which question?",
                [("a", "What may this identity do?"), ("b", "Is the password long?"), ("c", "Which font is in use?")],
                "a",
                "A successful login log line proves:",
                [("a", "That the presented credential was accepted at that time"), ("b", "That the person is currently studying"), ("c", "That no other account exists")],
                "a",
            ),
        ),
    ]


def _course(code, title, summary, objectives, activities) -> dict:
    return {"code": code, "title": title, "summary": summary, "objectives": objectives, "activities": activities}


def _lesson(slug, title, description, module, objectives, sections, requires=None, required=True) -> dict:
    return {
        "slug": slug,
        "type": "lesson",
        "title": title,
        "description": description,
        "module": module,
        "objectives": objectives,
        "sections": sections,
        "completion": {"type": "sections", "required_sections": [section["id"] for section in sections]},
        "requires": requires or [],
        "required": required,
        "minutes": 15,
    }


def _quiz(slug, kind, title, description, module, objectives, questions, settings, completion, requires=None, gradable=False) -> dict:
    return {
        "slug": slug,
        "type": kind,
        "title": title,
        "description": description,
        "module": module,
        "objectives": objectives,
        "questions": questions,
        "settings": settings,
        "completion": completion,
        "requires": requires or [],
        "gradable": gradable,
        "minutes": 20,
        "sections": [],
    }


def _case(requires) -> dict:
    return _quiz(
        "case-outlier",
        "case_study",
        "Case: the weekend spike",
        "A support team sees more sign-ins on Sunday. Decide what you can say.",
        "Cases",
        ["DA-2"],
        [
            _single(
                "q1",
                "The Sunday count is higher than the midweek median. What is a supported statement?",
                [("a", "Sunday sign-ins were higher than the midweek median in this period."), ("b", "The product is failing on Sundays."), ("c", "Learners are less capable at weekends.")],
                "a",
                "You stayed with the comparison that was measured.",
                "The count does not identify a cause.",
            ),
            {
                "id": "q2",
                "type": "short",
                "prompt": "Name one extra fact you would want before recommending a staffing change. Use the word 'period' or 'population'.",
                "accepted": ["the period covered", "the population included", "which population", "what period"],
                "max_marks": 1,
                "feedback_correct": "Naming the period or the population is the right kind of caution.",
                "feedback_incorrect": "Ask about the period covered or the population included.",
            },
        ],
        {"attempt_limit": 3, "pass_threshold": 0.5, "feedback_policy": "after_submit", "show_correct_after_submit": True},
        {"type": "checkpoint_submitted"},
        requires=requires,
    )


def _graded(requires) -> dict:
    return _quiz(
        "graded-quiz",
        "graded_assessment",
        "Graded assessment: reading a result",
        "A scored assessment. Your LearnOps score is authoritative here. A Moodle grade exists only after grade passback succeeds.",
        "Assessment",
        ["DA-1", "DA-3"],
        [
            _single("q1", "Which figure belongs in the denominator of a course completion rate for required work?", [("a", "Enrolled learners in the stated population"), ("b", "Page views"), ("c", "Minutes the browser tab was open")], "a", "The denominator is the population you claimed to describe.", "Page views and open tabs are not the enrolment population."),
            {
                "id": "q2",
                "type": "multiple",
                "prompt": "Which two items should travel with a reported percentage?",
                "options": [
                    {"id": "a", "text": "The numerator"},
                    {"id": "b", "text": "The denominator"},
                    {"id": "c", "text": "A claim about talent"},
                ],
                "correct": ["a", "b"],
                "max_marks": 2,
                "partial_credit": True,
                "negative_marking": False,
                "feedback_correct": "Numerator and denominator keep the percentage inspectable.",
                "feedback_incorrect": "Report the count and the population, not a judgement about talent.",
                "feedback_partial": "One of the two reporting items was selected.",
            },
            {
                "id": "q3",
                "type": "true_false",
                "prompt": "A low score on one quiz is proof that a learner lacks ability.",
                "options": [{"id": "true", "text": "True"}, {"id": "false", "text": "False"}],
                "correct": ["false"],
                "max_marks": 1,
                "feedback_correct": "A score is an outcome on a task, not a measure of a person's ability.",
                "feedback_incorrect": "Treat the score as an outcome of this assessment only.",
            },
            {
                "id": "q4",
                "type": "numerical",
                "prompt": "8 learners out of 25 submitted attempts missed question 4. What percentage missed it?",
                "expected": 32,
                "tolerance": 0.2,
                "max_marks": 1,
                "feedback_correct": "8 divided by 25 is 32%.",
                "feedback_incorrect": "Divide 8 by 25 and express the result as a percentage.",
            },
        ],
        {"attempt_limit": 3, "pass_threshold": 0.6, "feedback_policy": "after_submit", "show_correct_after_submit": True, "partial_credit": True},
        {"type": "assessment_submitted"},
        requires=requires,
        gradable=True,
    )


def _standard_track(lesson_a, lesson_b, prompt_a, options_a, correct_a, prompt_b, options_b, correct_b) -> list[dict]:
    settings = {"attempt_limit": 3, "pass_threshold": 0.6, "feedback_policy": "after_submit", "show_correct_after_submit": True}
    return [
        _lesson(
            "orientation",
            lesson_a,
            "The opening lesson states the terms the rest of the course will use.",
            "Foundations",
            [],
            [
                _section("s1", "Terms", [f"{lesson_a}. Keep a short glossary as you go."]),
                _section("s2", "A worked example", ["Follow one example from start to finish before you generalise."]),
            ],
        ),
        _lesson(
            "core-practice",
            lesson_b,
            "Practice with a case you can check by hand.",
            "Practice",
            [],
            [
                _section("s1", "Try it by hand", [lesson_b]),
                _section("s2", "Compare with a colleague's reading", ["If you disagree, point at the step where the readings split."]),
            ],
            requires=["orientation"],
        ),
        _quiz(
            "knowledge-check",
            "knowledge_check",
            "Knowledge check",
            "Formative questions with feedback after submission.",
            "Checks",
            [],
            [
                _single("q1", prompt_a, options_a, correct_a, "That matches the definition used in this course.", "Re-read the orientation lesson and try the contrast again."),
                _single("q2", prompt_b, options_b, correct_b, "That is the check this course is aiming at.", "Look for the example that could actually be tested."),
            ],
            {**settings, "pass_threshold": 0},
            {"type": "checkpoint_submitted"},
            requires=["core-practice"],
        ),
        _quiz(
            "case-study",
            "case_study",
            "Case study",
            "A short scenario. Completion follows a submitted response.",
            "Cases",
            [],
            [
                _single("q1", prompt_a, options_a, correct_a, "You applied the definition to the case.", "Separate the definition from a neighbouring idea."),
                {
                    "id": "q2",
                    "type": "short",
                    "prompt": "In a few words, what would you check next?",
                    "accepted": ["the record", "the source", "the log", "the balance", "the test"],
                    "max_marks": 1,
                    "feedback_correct": "Checking the underlying record is a sound next step.",
                    "feedback_incorrect": "Name the record, source, log, balance, or test you would inspect.",
                },
            ],
            settings,
            {"type": "checkpoint_submitted"},
            requires=["knowledge-check"],
        ),
        _quiz(
            "graded-assessment",
            "graded_assessment",
            "Graded assessment",
            "Scored on the server. Grade passback to Moodle is a separate, verified step.",
            "Assessment",
            [],
            [
                _single("q1", prompt_a, options_a, correct_a, "Correct.", "Review the opening definition."),
                _single("q2", prompt_b, options_b, correct_b, "Correct.", "Review the practice lesson."),
                {
                    "id": "q3",
                    "type": "true_false",
                    "prompt": "A single metric is enough to make a high-stakes decision about a person.",
                    "options": [{"id": "true", "text": "True"}, {"id": "false", "text": "False"}],
                    "correct": ["false"],
                    "max_marks": 1,
                    "feedback_correct": "A metric can inform a decision. It should not be the decision.",
                    "feedback_incorrect": "Keep the metric in its place as evidence, not a verdict.",
                },
            ],
            settings,
            {"type": "assessment_submitted"},
            requires=["case-study"],
            gradable=True,
        ),
        _lesson(
            "optional-extension",
            "Optional extension",
            "A further note for learners who want another example.",
            "Extension",
            [],
            [_section("s1", "Another pass", ["Repeat the same reasoning on a smaller example and write the result in one sentence."])],
            required=False,
        ),
    ]


MANUAL_CHECKS = [
    ("Keyboard navigation", "Using only a keyboard, move through the command ribbon, open a workspace, start an assessment, select an answer, and submit."),
    ("Screen reader", "With a screen reader, confirm the assessment questions expose their prompts, the error summary is announced, and chart summaries are available as text."),
    ("Zoom and reflow", "Set the browser zoom to 200% and confirm the learner activity and atlas list view remain usable without a horizontal scroll for text."),
    ("Colour contrast", "Check text and the focus indicator against the ivory and navy surfaces, including the sage completion state."),
    ("Dynamic content", "Submit an assessment and confirm the result is announced without moving focus unexpectedly."),
    ("Focus management", "Open and close the command palette and the inspector. Focus should return to the control that opened them."),
]
