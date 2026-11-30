# Failure modes, fixes, and results

Honest engineering notes for this project. Nothing here is invented for polish.

## What can go wrong

- **The dev login enabled on a shared host.** `LEARNOPS_DEV_LOGIN=true` lets anyone pick a learner or instructor without an LTI launch. Impact: impersonation and grade tampering. Mitigation: it is off by default and the banner says it is a local session; never enable it outside a laptop.
- **A launch token that should be refused.** Impact: a forged or replayed launch could open a course as someone else. Mitigation: issuer, audience, signature, expiry, nonce, state and deployment are all checked, and tests cover an unknown issuer and a replayed nonce.
- **Grades that never reach Moodle.** Impact: a learner's score shows in LearnOps but not in the gradebook. Mitigation: a grade is only treated as synced after Assignment and Grade Services accepts it, and read back confirms it when the scope allows. A grade-sync row is not marked verified until then.
- **Duplicate or lost xAPI statements.** Impact: inflated or missing learning records in the LRS. Mitigation: statements have stable ids and delivery retries do not create a second event.
- **Demo LRS credentials reused.** The Compose file ships a local only LRS login. Impact: an exposed LRS would be open. Mitigation: change it before running anywhere but localhost.

## What went wrong

Nothing recorded yet. A live Moodle launch and a live LRS round trip are manual steps that are not covered by the automated suite.

## Results

- The backend test suite covers scoring rules, xAPI statement shape, content import, a signed LTI launch, rejected issuers, replayed nonces, Deep Linking signatures and learner isolation (`docs/TESTING.md`).
- Not run as automated checks: a live Moodle container, a live LRS round trip and a screen reader pass.
