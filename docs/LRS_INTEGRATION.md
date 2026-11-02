# Learning Record Store

The local store is Yet Analytics SQL LRS `v0.9.9`. It supports xAPI 1.0.3 and 2.0.0. The project is Apache-2.0. SQLite inside the container is enough for this demonstration; it is not a claim about institutional scale.

Compose publishes it on http://localhost:8081. The API key and secret in `.env.example` are local demo credentials.

LearnOps posts to `/xapi/statements?statementId={id}` with HTTP basic auth. The browser never receives the LRS secret.

Delivery states on the outbox: `pending`, `retryable`, `delivered`, `failed`, `not_sent`. Five unsuccessful attempts mark the row `failed`. An operator can retry a failed row from the API. A successful retry does not insert a second outbox event.

The health endpoint probes `GET /xapi/statements?limit=1`. `unavailable` means the store could not be reached. It is not reported as healthy by default.
