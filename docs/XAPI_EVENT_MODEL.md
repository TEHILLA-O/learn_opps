# xAPI event model

Statements are built for xAPI 2.0 (IEEE 9274.1.1) and checked for the fields this tool sends. That check is not a conformance certificate.

The actor is an `account` Agent. `homePage` is the platform issuer for an LTI user, or the tool pseudonym namespace otherwise. `name` is the platform subject or the pseudonym. Email is not used as the inverse functional identifier.

| LearnOps verb | IRI | Note |
| --- | --- | --- |
| experienced | `http://adlnet.gov/expapi/verbs/experienced` | Reserved in the vocabulary |
| started | `http://adlnet.gov/expapi/verbs/initialized` | Display text is "started". ADL has no separate "started" verb. |
| progressed | `http://adlnet.gov/expapi/verbs/progressed` | A section checkpoint |
| completed | `http://adlnet.gov/expapi/verbs/completed` | Completion rule met |
| attempted | `http://adlnet.gov/expapi/verbs/attempted` | Assessment opened |
| answered | `http://adlnet.gov/expapi/verbs/answered` | One question |
| passed / failed | ADL `passed` and `failed` | Compared with the pass threshold |
| paused | `http://id.tincanapi.com/verb/paused` | Community IRI. ADL core has no `paused` verb. |
| resumed | `http://adlnet.gov/expapi/verbs/resumed` | |

Activity IRIs are `{public base}/activities/{id}`. The statement id is a UUIDv5 of the event key. The outbox stores one row per key. A Learning Record Store response of 409 for that id is treated as already stored.

Historical demonstration statements are `not_sent`. They are valid statements and they are excluded from the delivery-success denominator. A pending row is forwarded by the worker.

Header: `X-Experience-API-Version: 2.0.0`.
