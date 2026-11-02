# Gradebook synchronisation

LearnOps calculates the attempt. Moodle's gradebook changes only when Assignment and Grade Services accepts a score for a line item.

| State | Meaning |
| --- | --- |
| pending | Not sent yet |
| sending | Request in progress |
| synced | Read-back matched `scoreGiven` and `scoreMaximum` |
| needs_reconciliation | Accepted, or conflicted, without a matching read-back |
| retryable_failure | Timeout, network, or 5xx. Safe to retry. |
| permanent_failure | Rejected, or there is no line item |

`verification_source` is `ags_readback`, `ags_accepted`, `synthetic_seed`, or `unverified`. Coverage counts only `ags_readback` and `ags_accepted`.

The worker forwards live jobs. Demonstration jobs stay labelled until someone retries them, and a retry then talks to the real service. Retrying a row that is already verified does not send a second score.

Teacher overrides in Moodle are not copied back into the attempt. The tool score and the gradebook sync state are shown separately.
