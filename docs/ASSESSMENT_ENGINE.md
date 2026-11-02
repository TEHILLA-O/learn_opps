# Assessment engine

Question types: single choice, multiple choice, true or false, short response, and numerical with an inclusive tolerance.

Short responses are trimmed, case-folded, and stripped of trailing punctuation. A comma may be used as a decimal separator for a single number.

Multiple-choice partial credit, when configured, awards `(marks / number of correct options)` for each correct selection. Negative marking, only when configured, subtracts the same unit for a wrong selection and never goes below zero. Without partial credit the selection must match exactly.

The pass threshold is a ratio of raw marks to the maximum. The boundary is inclusive. Zero is stored as zero.

The student payload omits correct answers, accepted text, numeric targets, and feedback. Feedback and, when configured, the correct option are returned after a graded submission.

Attempt limits and deadlines are enforced on the server. A second submit of a graded attempt returns the stored result and does not create another grade. Answer keys for an in-progress attempt are not in the JSON.

Publishing freezes a version. An attempt keeps `activity_version_id`. A later draft does not change that attempt.
