# LTI 1.3

LearnOps is a tool. It does not trust an issuer unless that issuer and client id are stored as an active platform registration. Registration is an administrator action or a bootstrap call with `X-Bootstrap-Token`. A launch cannot register a new issuer.

## Endpoints

| Purpose | URL |
| --- | --- |
| Login initiation | `{PUBLIC_BASE_URL}/lti/login` |
| Launch / redirect | `{PUBLIC_BASE_URL}/lti/launch` |
| Public JWKS | `{PUBLIC_BASE_URL}/lti/jwks` |
| Deep Linking | same launch URL, message type `LtiDeepLinkingRequest` |

`PUBLIC_BASE_URL` defaults to `http://localhost:5173`. The Vite dev server and the nginx image proxy `/lti` and `/api` to the API, so the browser stays on one origin.

## Launch

1. Moodle sends the browser to `/lti/login` with `iss`, `login_hint`, `target_link_uri`, `client_id`, and `lti_deployment_id`.
2. LearnOps checks the issuer, client, deployment, and that the target link is on this tool. It stores a state and nonce and sets an HttpOnly cookie.
3. The browser is sent to the platform authentication URL with `response_type=id_token` and `response_mode=form_post`.
4. Moodle posts `id_token` and `state` to `/lti/launch`.
5. LearnOps requires the state cookie, then checks RS256, issuer, audience, expiry, issued-at, nonce, deployment, message type, and resource link. The nonce is stored and a second use is rejected.
6. A short-lived ticket opens the app. The cookie is the session after the ticket is exchanged once.

Only `RS256` is accepted. A missing state cookie is a failure. The activity should be opened in a new window when an embedded frame cannot return the cookie. Security checks are not turned off to make an iframe work.

On this workstation, Moodle and LearnOps are both on `localhost`, so the login cookie is same-site across ports. A deployed host needs HTTPS and `LEARNOPS_COOKIE_SAMESITE=none` with `LEARNOPS_COOKIE_SECURE=true`.

## Roles

LIS membership roles map to learner, instructor, teaching assistant, or administrator. The highest role in the claim wins. Teachers see analytics for courses where their membership says so. Learners can read their own attempts only.

## Moodle tool settings

See [MOODLE_INTEGRATION.md](MOODLE_INTEGRATION.md) for the current Moodle 5.3 fields. This is not an LTI 1.1 consumer key setup.
