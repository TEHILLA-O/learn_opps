# Learning analytics

Every course metric in the API includes a definition and a source table. The interface repeats that the figures describe records, not intelligence or teaching quality.

| Metric | Numerator | Denominator |
| --- | --- | --- |
| Completion rate | Active learners who finished every required published activity | Active learner enrolments |
| Activity completion count | Required activity completions | Enrolments times required activities |
| Pass rate | Graded attempts at or above that attempt's threshold | Graded attempts |
| Average and median | Normalised scores of graded attempts | Those attempts. Empty when there are none. |
| Grade sync coverage | Jobs verified by AGS | All grade sync jobs. Synthetic verification is not counted as verified. |
| xAPI delivery | Delivered statements | Statements LearnOps tried to forward. `not_sent` history is excluded. |
| Launches | Distinct learners with a successful `LtiResourceLinkRequest` or `LtiDeepLinkingRequest` | Active learner enrolments |

Question insight text is produced only from the stored incorrect count and the attempt count, and only when there are at least eight submitted responses and the incorrect rate is at least half. The sentence states the percentage and the count. It does not say why.

Cohort flow counts learners on stored prerequisite edges: continued, stopped after the source, or not yet at the source. The three counts add up to the enrolled learner population. Edges are not invented from display order.

Estimated active time, if a heartbeat is sent, counts only gaps from 15 to 60 seconds and caps an activity at two hours. Idle time is dropped. The label says it is an estimate.

A low score is an outcome on that assessment. It is not shown as a measure of ability.
