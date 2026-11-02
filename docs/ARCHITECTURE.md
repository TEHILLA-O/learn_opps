# Architecture

Moodle owns LMS courses, enrolments, and the gradebook. LearnOps owns activities, attempts, tool-side progress, xAPI generation, and integration health.

```
Moodle
  |  LTI 1.3 launch, Deep Linking, NRPS, AGS
  v
LearnOps API
  |-- activities and attempts (authoritative score)
  |-- progress rules
  |-- grade sync jobs
  |-- learning-event outbox ----> SQL LRS
  v
React workspaces
```

A score in an attempt is not a Moodle grade. A grade sync job becomes `synced` only after Assignment and Grade Services accepts the score and a read-back matches it (`ags_readback`). If the score is accepted but cannot be read back, the state is `needs_reconciliation` with `ags_accepted`.

xAPI statements are interoperable records. They are not the grade database. Statement ids are UUIDs derived from the event key, so a retry does not create another learning event.

Identity is the platform issuer, deployment, and subject. Email is not required and is not the key.

Sessions come from a one-time launch ticket or, in development only, a gated local profile. Course access is checked on the membership row, not from a query parameter.
