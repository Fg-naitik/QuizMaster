# System Architecture

```text
Browser (Jinja + CSS + vanilla JS)
        │
Flask blueprints: auth | admin | teacher | student | delivery | portal | quality
        │
Services: quiz | grading | import | analytics | engagement | quality | export
        │
database.py (schema, migrations, SQLite connection policy)
        │
SQLite / WAL / foreign keys
```

Routes own request parsing, access checks, rendering, and redirects. Services own authorization-aware business rules and database writes. `database.py` is the sole schema/migration entry point.

## Data and privacy flow

- Student answer data is evaluated and stored in `answers` and `quiz_attempts`; it is not exposed across students.
- Teacher services scope records to a creator or explicitly shared quiz.
- Admin analytics aggregate institution-scoped attempts without displaying answer keys.
- Quality & Reliability is mounted below `/admin/quality`; it is never linked or accessible for Teachers or Students.
- Smart Import stores sources below `uploads/smart_imports` and uses local extraction/OCR only.

## Recent migration

`risk_reassessments` is an append-only child of `quality_risks`; `quality_issue_history` is an append-only child of `defect_logs`. The register summary may show residual ratings, but the history stores the corrective action, supporting evidence, verification notes, reviewer, and timestamp that justify it.
