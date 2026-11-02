# Integration runbook

## Health

`GET /api/v1/system/health` reports the LRS probe and whether any platform is registered. "Configured" means a registration exists. It does not mean a launch has succeeded. Launch success is a row in `launch_audits` with an LTI message type.

## Recover

| Failure | Action |
| --- | --- |
| Grade `retryable_failure` | Staff retry from Assessment Lab or `POST /api/v1/grade-sync/{id}/retry`. The job stays failed until the new call is verified. |
| Grade `permanent_failure` because there is no line item | Insert the activity again with Deep Linking so Moodle sends a line item, then retry. |
| xAPI `failed` | An administrator calls `POST /api/v1/learning-events/{id}/retry`. |
| NRPS unavailable | The course has not had a launch that advertised the service. The screen says so. |
| LRS unavailable | Start the `lrs` container. Pending rows retry. They are not counted twice. |

Correlation ids are on integration failure rows. Private keys and tokens are not included in those messages.

## Versions

The API reports `version` from the package. Platform registrations, deployments, and the tool JWKS kid `learnops-1` are the integration configuration to compare after an update.

## Local reset

`docker compose down` keeps data. `docker compose down -v` deletes the LearnOps database, the LRS volume, and the Moodle volume. The next start seeds Northstar again when `LEARNOPS_AUTO_SEED` is true.
