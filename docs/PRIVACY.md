# Privacy

The demonstration people are fictional. Do not load real student records into this local stack.

LearnOps stores the platform subject, a pseudonym, a display name when the launch sends one, roles, attempts, progress, and integration errors. It does not use email as an identifier and the Moodle tool is configured not to send email addresses. It does not collect a browser fingerprint.

xAPI actors use an account name, not a mailbox.

Learners can read their own attempts. Staff can read attempts and aggregates for courses they belong to. Operations summaries are limited to administrators. Aggregate question text from short answers is only listed when a course has at least five graded responses.

Retention is not automated in this version. Attempts, the outbox, and audit rows are kept so a grade or a report can be explained. A deployment needs an institutional retention schedule before it holds real records. UK GDPR duties depend on the institution's role and lawful basis; shipping this software does not meet them by itself.

Credentials for the LRS and the bootstrap token are environment variables. They are not returned by the API. Diagnostic pages do not print private keys or access tokens.

Analytics are decision support. The product does not rank learners by ability and does not emit a risk score.
