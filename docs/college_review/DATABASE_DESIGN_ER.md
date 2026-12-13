# Database Design and ER Summary

```text
users ──< quiz_attempts >── quizzes ──< questions ──< answers
  │                         │                 └── question_outcome_mappings >── course_outcomes
  ├──< student_enrollments >── classes >── courses >── departments
  └──< teacher_classes >────── classes

quizzes ──< quiz_assignments
quizzes ──< exam_feedback
quizzes ──< question_issues

quality_risks ──< risk_reassessments
defect_logs ──< quality_issue_history
```

## Integrity controls

- SQLite connections enable `foreign_keys`, WAL mode, and normal synchronous mode.
- User email/employee identifiers, assignments, certificates, smart imports, and other domain records have scoped unique/indexed constraints where appropriate.
- Attempt finalization is transaction-aware; legitimate resits and question-bank reuse are not globally blocked.
- The 12 December 2026 migration added indexes on both internal history child tables. It was tested on a consistent copied backup before applying to `quiz.db`; `PRAGMA integrity_check` returned `ok` and `PRAGMA foreign_key_check` returned no rows.
