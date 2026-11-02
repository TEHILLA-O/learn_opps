# Content interoperability

Deep Linking is the path into Moodle. A selected LearnOps activity becomes an external tool link that launches that activity id.

The native package is JSON:

```json
{
  "format": "learnops-activity",
  "format_version": 1,
  "activity": {
    "title": "Example",
    "type": "lesson",
    "learning_objectives": ["State the denominator"],
    "sections": [],
    "questions": []
  }
}
```

Import validation rejects a missing title, a missing objective, an empty question, or an unknown type. HTML blocks are reduced to text. Script contents are dropped and never executed.

H5P can be noted as a resource URL on an activity. LearnOps does not parse an H5P package and does not treat an H5P event as the grade or as completion. Completion still follows the LearnOps rule.

SCORM is not implemented. Uploading a package file would not make it so.

Moodle course metadata arrives through the LTI context claim and, when configured, NRPS. LearnOps does not query Moodle's database.
