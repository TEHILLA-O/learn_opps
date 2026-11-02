# Progress calculations

Required course progress is:

`completed required published activities / required published activities`

Optional activities are reported beside that ratio and are not in either side of it.

| Activity rule | Completed when |
| --- | --- |
| `sections` | Every required section has a checkpoint |
| `checkpoint_submitted` | A graded attempt exists |
| `assessment_submitted` | A graded attempt exists, whether or not it passed |
| `min_score` | The best normalised score meets the configured ratio |

Completion and mastery are separate. A submitted summative attempt can be complete and still not mastered. `needs_attention` is used when a minimum score was required and the attempt is below it.

Prerequisites are rows in `activity_prerequisites`. The server rejects a start or a section checkpoint while one is unmet. The atlas draws only those rows, plus objective alignments as a separate list. Order on the page is not a path.

States: not started, in progress, completed, needs attention, locked, unavailable.
