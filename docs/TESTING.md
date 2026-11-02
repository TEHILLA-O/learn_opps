# Testing

Backend tests use SQLite and a signed platform key generated in the test. They do not require Docker.

```powershell
cd backend
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check app tests
```

Covered:

- Single-choice, partial credit, negative marking clamped at zero, short-answer normalisation, numerical tolerance, a zero score, and the pass boundary
- Student payloads without answer keys
- xAPI statement shape, stable ids, and a rejected scaled score
- Content import that strips script markup
- AGS score body uses raw marks and rejects a raw value above the maximum
- Deep Linking JWT content items and a rejected foreign return URL
- A full LTI login and launch, an unknown issuer, and a replayed nonce
- Server-side grading of the Northstar quiz, a grade-sync row that is not marked verified, and a second learner receiving 404 for the attempt
- The question insight sentence matches the stored incorrect rate

Not covered by the automated suite: a live Moodle container, a live LRS round trip, and a manual screen-reader pass. Those are in the demo walkthrough and the accessibility checklist. Do not describe them as done until they have been run.

GitHub Actions runs the backend tests and the frontend typecheck and production build. It does not boot Moodle on every push.

Frontend accessibility tests, when the app is already running:

```powershell
cd frontend
npx playwright test
```
