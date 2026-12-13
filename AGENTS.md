# QuizMaster Development Guide

## Architecture and stack

- Python 3, Flask 3.1, Flask Blueprints, Jinja2, vanilla JavaScript, CSS, SQLite3, and pytest.
- `app.py` creates the application and registers exactly three user portals: Admin, Teacher, and Student.
- `routes/` owns validation, access checks, rendering, and redirects. Keep database and business rules in `services/`.
- `database.py` is the sole schema/migration entry point. Migrations must be idempotent and backward-compatible.

## Portal and authorization rules

- Admin is the highest authority in this installation. Do not add a Super Admin role, blueprint, authentication path, dashboard, or database role.
- Teacher access is limited to owned or explicitly shared quizzes. Students access only their own attempts and available examinations.
- Quality & Reliability is an Admin-only internal module. Teachers and students must never receive risk records, improvement records, internal issue details, answer keys, or another student's private results.
- `college_id` is retained only as an existing-record and institutional ownership boundary. Do not add institution provisioning, organization switching, subscriptions, billing, payments, or SaaS onboarding.
- Enforce authorization in both routes and services; hidden controls and JavaScript are not authorization.

## Database safety

- Do not reset, delete, or reseed `quiz.db` to fix a problem.
- Before a production schema change, create and verify a consistent SQLite backup (including WAL state), then validate the migration on a copied database.
- Use parameterized SQL, explicit transactions for multi-step writes, foreign keys, and existing ownership indexes. Tests use temporary databases.
- Never present synthetic fixtures or test-suite outcomes as observed operational measurements. Proposed risk templates must be labelled as proposed.

## Security and uploads

- Keep `SECRET_KEY` in the environment for deployment; no reusable fallback secret belongs in source.
- Browser state changes require CSRF protection. API endpoints use scoped API keys and must not expose unauthorized records.
- Question media may be public only where examination rendering requires it. Student uploads stay in `uploads/submissions` and download only through an authorized teacher route.
- Smart Import sources remain under `uploads/smart_imports`; only their importing teacher may view them. Never send source papers to external OCR/AI providers without explicit authorization.
- Validate extensions, size, ownership, safe embeds, schedules, passwords, IP rules, attempt limits, and server-side deadlines. Never log passwords, tokens, student answers, or private records.

## UI and terminology

- Preserve the QuizMaster palette, shared `base.html`, server-rendered design, and responsive behavior.
- Public UI must look like a professional examination platform—not an academic project. Use: Quality & Reliability, Risk Register, Risk Priority Score, Continuous Improvement, Requirements & Quality Mapping, Issue Distribution, and Issue Resolution.
- TQM terminology may appear only in technical documentation where necessary; it must not appear in Teacher or Student UI.
- Every visible control requires a working authorized route and actionable flash feedback.

## Verification

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe app.py
```

Run the full suite after each milestone, add a regression test for every repair, and record commands/results in `TEST_REPORT.md`.
