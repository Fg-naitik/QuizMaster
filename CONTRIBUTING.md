# Contributing to QuizMaster

QuizMaster is an academic assessment platform with exactly three portals:
Admin, Teacher, and Student. Contributions should preserve that boundary and
the current Flask, Jinja2, vanilla JavaScript, CSS, SQLite, and pytest stack.

## Before opening a change

1. Create a focused branch and keep unrelated formatting or generated files
   out of the change.
2. Install dependencies with `python -m pip install -r requirements.txt`.
3. Run `python -m pytest -q` before requesting review.
4. Use synthetic test data only. Never commit databases, database backups,
   `.env` files, passwords, tokens, Smart Import source papers, student
   submissions, or personally identifiable student/teacher records.

## Implementation boundaries

- Keep request handling and authorization in `routes/`; put reusable business
  rules and database operations in `services/`.
- Make schema changes through idempotent, backwards-compatible migrations in
  `database.py`. Test a migration with a copy of a local database; never reset
  or reseed a real database to diagnose a change.
- Enforce role and ownership checks in both routes and services. Admin-only
  Quality & Reliability data must not be exposed to Teacher or Student users.
- Keep state-changing browser operations protected by the existing CSRF
  mechanism and preserve private upload locations.
- Add or update a regression test for every repaired defect and record actual
  verification results in `TEST_REPORT.md` when applicable.

## Review expectations

Use a descriptive conventional commit prefix (`feat`, `fix`, `test`, `docs`,
`chore`, `style`, `refactor`, or `perf`). Explain the user-visible impact,
authorization implications, data migration considerations, and tests run. A
reviewer should be able to reproduce the result without access to private data.
