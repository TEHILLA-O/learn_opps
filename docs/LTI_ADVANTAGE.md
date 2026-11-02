# LTI Advantage

## Deep Linking 2.0

An `LtiDeepLinkingRequest` opens Course Studio. The instructor selects published activities. LearnOps signs an `LtiDeepLinkingResponse` with the tool key and posts `JWT` to the return URL from the launch.

The return URL host must match the trusted platform issuer. The content item carries `custom.activity_id`. Gradable activities include a `lineItem` with `scoreMaximum` set to the sum of question marks, not a percentage.

## Assignment and Grade Services 2.0

The service token is a client-credentials grant with a `private_key_jwt` assertion. A learner launch token is never sent to the grade service.

Scopes requested:

- `https://purl.imsglobal.org/spec/lti-ags/scope/score`
- `https://purl.imsglobal.org/spec/lti-ags/scope/result.readonly`

The score body uses `scoreGiven` and `scoreMaximum` on the attempt's raw scale. Zero is a valid score. Values above the maximum are rejected before they are sent.

After a 2xx response, LearnOps reads results for that user. A match sets `synced` / `ags_readback`. A conflict or a missing read-back scope sets `needs_reconciliation`. Network failures and HTTP 5xx stay `retryable_failure`. A missing line item is a `permanent_failure` until Deep Linking or the launch supplies one.

Demonstration rows use `verification_source=synthetic_seed`. They are excluded from the verified coverage metric.

## Names and Roles 2.0

Roster refresh calls the membership URL from the launch claim, with the NRPS scope only. If the launch did not include the service, the job status is `unavailable`. LearnOps does not fall back to a Moodle administrator token.

Scope: `https://purl.imsglobal.org/spec/lti-nrps/scope/contextmembership.readonly`
