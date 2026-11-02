# LearnOps

LearnOps is an independent learning tool that connects to Moodle. Moodle stays the system of record for courses, enrolments, and the gradebook. LearnOps runs the activity, scores the attempt, records an xAPI statement, and returns a grade only through a verified Assignment and Grade Services call.

The Northstar Learning Institute demonstration cohort is stored in LearnOps and labelled `synthetic_seed`. Those rows are calculated from real attempts and completion rules. They are not described as live Moodle gradebook writes.

## What a working launch proves

1. Moodle opens LearnOps with LTI 1.3.
2. The launch token is checked for issuer, audience, signature, expiry, nonce, state, and deployment.
3. The learner keeps the course and role from that launch.
4. An instructor can return a Deep Linking selection to Moodle.
5. A learner submits an assessment. The score is calculated on the server.
6. A grade reaches Moodle only after Assignment and Grade Services accepts it, and read-back confirms it when the scope allows.
7. The same attempt produces an xAPI statement that is delivered to a Learning Record Store, with retries that do not create a second event.
8. Teachers see progress and question outcomes calculated from those records. Learners cannot open another learner's attempt.

## Stack

| Piece | Choice |
| --- | --- |
| LMS | Moodle 5.3 LTS (5 October 2026). PHP 8.3, MariaDB 11.4. General support to 4 October 2027, security support to 1 October 2029. GPL-3.0. |
| Tool | FastAPI, SQLAlchemy, PostgreSQL (SQLite for local tests) |
| Learning records | Yet Analytics SQL LRS `v0.9.9`, xAPI 1.0.3 and 2.0.0. Apache-2.0. |
| Interface | React, TypeScript, Vite, Tailwind CSS |
| Signatures | PyJWT and `cryptography`. LearnOps does not implement RSA itself. |

## Local demonstration without waiting for Moodle

```powershell
copy .env.example .env
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
$env:LEARNOPS_DEV_LOGIN="true"
$env:LEARNOPS_DEV_LOGIN_SECRET="local-dev-only"
$env:LEARNOPS_AUTO_SEED="true"
.\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

If port 8000 is already used on the machine, pick another port and point the Vite proxy in `frontend/vite.config.ts` at it.

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and choose **Imani Abebe** (learner) or **Amira Shah** (instructor). The banner says this is a local demonstration session, not an LTI launch.

The local login is off unless `LEARNOPS_DEV_LOGIN=true`. Do not enable it on a shared host.

## Full stack, including Moodle and the LRS

```powershell
docker compose up -d postgres lrs backend frontend
```

Moodle is a separate, slower boot. See [docs/MOODLE_INTEGRATION.md](docs/MOODLE_INTEGRATION.md).

- LearnOps UI: http://localhost:5173
- API and OpenAPI: http://localhost:8000/docs
- LRS admin: http://localhost:8081/admin (`learnops` / `learnops-lrs-demo` in the Compose file; local demo only)
- Moodle, after bootstrap: http://localhost:8080

`docker compose down` stops the containers. Volumes keep Moodle and the databases. `docker compose down -v` removes them.

## Tests

```powershell
cd backend
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check app tests
```

The automated suite covers scoring, xAPI shape, content import, a signed LTI launch, rejected issuers and replayed nonces, Deep Linking signatures, learner isolation, and the wording of a question insight. It does not start Moodle. A live Moodle launch is a manual step in the demo walkthrough, and it is not marked successful until that launch returns.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [LTI 1.3](docs/LTI_13.md)
- [LTI Advantage](docs/LTI_ADVANTAGE.md)
- [Moodle](docs/MOODLE_INTEGRATION.md)
- [xAPI](docs/XAPI_EVENT_MODEL.md)
- [Learning Record Store](docs/LRS_INTEGRATION.md)
- [Assessment](docs/ASSESSMENT_ENGINE.md)
- [Gradebook sync](docs/GRADEBOOK_SYNC.md)
- [Analytics](docs/LEARNING_ANALYTICS.md)
- [Progress](docs/PROGRESS_CALCULATIONS.md)
- [Accessibility](docs/ACCESSIBILITY.md)
- [Privacy](docs/PRIVACY.md)
- [Content](docs/CONTENT_INTEROPERABILITY.md)
- [Runbook](docs/INTEGRATION_RUNBOOK.md)
- [Testing](docs/TESTING.md)
- [Interface](docs/UI_DESIGN_SYSTEM.md)
- [Walkthrough](docs/DEMO_WALKTHROUGH.md)

## Limits

LearnOps is not a certified LTI or xAPI product, and an axe-core run is not a WCAG conformance claim. SCORM packages are not executed. H5P can be referenced by an embed URL; its internal score is not treated as the LearnOps grade. The demonstration cohort is fictional. Predictive risk scores are not calculated.
