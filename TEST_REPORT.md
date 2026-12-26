# QuizMaster Test Report

## Environment

- Runner: `venv\Scripts\python.exe`
- Test database: one temporary SQLite database per pytest case
- Production `quiz.db`: backed up before migration; never used as a test target

## Architecture-correction migration

```powershell
# SQLite backup created before schema/role migration
quiz.db.pre_three_portal_20261211_154200.bak

# Migration validation against a copied database
PRAGMA integrity_check  # ok
quality_risks           # 13 proposed templates
legacy super/college admin roles # 0

# Production migration verification
PRAGMA integrity_check  # ok
quality_risks           # 13 proposed templates
legacy super/college admin roles # 0
```

The migration retained legacy user records while normalizing their withdrawn role values to `admin`.

## Targeted verification

```powershell
.\venv\Scripts\python.exe -m compileall -q app.py database.py routes services
.\venv\Scripts\python.exe -m pytest -q tests\test_quality_reliability.py tests\test_teacher_portal.py tests\test_security.py tests\test_delivery_security_certificates.py
# 19 passed in 46.40s

.\venv\Scripts\python.exe -m pytest -q tests\test_performance.py tests\test_smart_import.py
# 15 passed in 28.50s

.\venv\Scripts\python.exe -m pytest -q tests\test_quality_reliability.py tests\test_delivery_security_certificates.py
# 8 passed in 20.38s
```

## Full isolated regression

```powershell
.\venv\Scripts\python.exe -m pytest -q
# 64 passed in 141.31s (0:02:21)
```

Coverage includes the three-portal architecture, role migration, Admin-only Quality & Reliability authorization, issue persistence, Risk Priority Score calculation, continuous-improvement persistence, teacher ownership, student privacy, grading, Smart Import, CSRF, reports, certificates, and existing assessment controls.

## Feature-completion migration and verification — 11 December 2026

### Migration safety

```powershell
# Fresh consistent SQLite backup before the new schema
quiz.db.pre_audit_feature_completion_20261211_162000.bak

# Copied-database migration validation
PRAGMA integrity_check  # ok
course_outcomes, exam_feedback, quality_requirements,
quality_stakeholders, question_issues, question_outcome_mappings,
user_notifications      # present

# Production migration validation
PRAGMA integrity_check  # ok
```

The production migration added tables for private notifications, examination feedback, student question issues, course outcomes and mappings, stakeholders, and requirements mapping. It did not alter or seed user-facing production records.

### Focused regression

```powershell
.\venv\Scripts\python.exe -m pytest tests\test_academic_analytics.py tests\test_quality_reliability.py tests\test_teacher_portal.py -q
# 10 passed in 26.85s

.\venv\Scripts\python.exe -m pytest tests\test_engagement_reports_and_mapping.py -q
# 2 passed in 9.13s
```

The new workflow test covers Student feedback and question reporting, Teacher response/resolution, private notifications, topic mastery, course-outcome mapping, Admin stakeholder/requirements records, Admin CSV/XLSX/PDF reports, role-scoped search, and the service-worker route.

### Demo-seed validation

`scripts\seed_demo_database.py` was executed against a new temporary database using non-logged generated passwords. It produced an integrity-valid database with 8 users, 3 published examinations, 12 attempts, and feedback/outcome/quality records:

```text
PRAGMA integrity_check  # ok
users=8 published_quizzes=3 attempts=12 exam_feedback=1
```

### Full isolated regression

```powershell
.\venv\Scripts\python.exe -m compileall -q app.py database.py routes services scripts
.\venv\Scripts\python.exe -m pytest -q
# 68 passed in 265.14s (0:04:25)
```

### Live-server health check

The application was started with:

```powershell
.\venv\Scripts\python.exe app.py
```

At `http://127.0.0.1:5000`, read-only checks returned:

```text
Landing=200 Worker=200 Scope=/ Manifest=200
```

Browser automation could not attach: `Browsers: Error: The browser access host is unavailable`. Consequently no browser screenshots, console assertions, manual clicks, or download assertions are claimed in this report. The server log showed no application errors during the final health checks.

## Navigation and sidebar redesign — 11 December 2026

The shared Jinja shell now uses a minimal header plus a role-aware, collapsible sidebar. `templates/components/sidebar.html` is shared by the Admin, Teacher, and Student portals; it renders only existing, authorized routes. The header search uses the existing `/portal/search` service and the notification/profile controls use existing authorized routes.

```powershell
.\venv\Scripts\python.exe -m pytest tests\test_navigation_sidebar.py -q
# 4 passed in 14.89s

.\venv\Scripts\python.exe -m compileall -q app.py routes services scripts
.\venv\Scripts\python.exe -m pytest -q
# 72 passed in 1602.21s (0:26:42)
```

The new navigation test verifies all three role-specific shells, checks that Teachers and Students do not receive internal Quality & Reliability links, and requests every rendered sidebar destination under its authorized role to catch dead links.

Live read-only health check after the server reloaded:

```text
Landing=200 Script=200
```

Browser verification and screenshots remain blocked by the browser-access host. No visual-browser claims are made in place of the automated navigation and live HTTP evidence.

## Navbar correction â€” 11 December 2026

This targeted correction restored the public hamburger navigation drawer and retained the theme, Sign In, and Register controls in the horizontal header. The public drawer contains only public navigation destinations. Admin, Teacher, and Student headers retain their hamburger, global search, theme toggle, notification bell, and profile menu; none of those controls are duplicated in a sidebar. At the smallest responsive breakpoint, Sign In and Register remain visible with compact styling instead of being hidden.

```powershell
.\venv\Scripts\python.exe -m pytest tests\test_navigation_sidebar.py -q
# 6 passed in 15.87s

.\venv\Scripts\python.exe -m pytest -q
# 74 passed in 182.92s (0:03:02)
```

Live localhost rendering verified the public page, login route, registration route, and all three authenticated dashboard shells. An isolated local Chrome renderer verified the desktop header layout and a 390 px mobile viewport. At 390 px, the document width was 375 px, the public header retained visible hamburger, theme, Sign In, and Register controls, and the authenticated headers retained hamburger, search access, theme, notification, and profile controls without horizontal overflow. The theme control changed the `data-theme` value from `light` to `dark` and back; the hamburger changed the drawer's expanded state from `false` to `true` and back.

Captured verification screenshots are stored locally:

- `tmp/public-navbar-verified-desktop.png`
- `tmp/public-navbar-mobile-verified.png`
- `tmp/admin-dashboard-navbar-verified.png`
- `tmp/teacher-dashboard-navbar-verified.png`
- `tmp/student-dashboard-navbar-verified.png`

The interactive browser-access host was unavailable, so the local headless Chrome renderer was used as the fallback for the required real-browser screenshots and responsive checks.

## Demonstration-data reset and verification â€” 12 December 2026

The user explicitly authorized removal of prior teacher, student, and academic demonstration records from the active `quiz.db`, while preserving both existing Admin credentials, application settings, schema, and internal Quality & Reliability data. Before the reset, `quiz.pre_demo_seed_final_20261212_000746.bak` was created using SQLite's backup API and verified with `PRAGMA integrity_check = ok` (39 tables, SHA-256 `140426aef5d1e9113d7e394a04559f4e3cfda775dca9de2a9aed742dab0a503f`).

`scripts/seed_demo_data.py` was first executed against a copied validation database. The full active-database execution then completed with these verified totals:

```text
3 Admins (2 preserved + 1 demonstration account)
12 Teachers, 150 Students
4 Departments, 4 Courses, 12 Classes
18 Question Banks, 612 Bank Questions
40 Examinations, 600 Examination Questions
1,200 Attempts, 18,000 Answers, 1,053 Certificates
250 Feedback Records, 30 Question Issues
36 Course Outcomes, 600 Outcome Mappings
```

Post-seed validation returned `PRAGMA integrity_check = ok` and zero `PRAGMA foreign_key_check` violations. The two original Admin credential rows matched the pre-seed backup. Fingerprints for `quality_risks` (13 records), `quality_metrics` (7), `defect_logs` (7), `continuous_improvements` (0), `quality_stakeholders` (0), and `quality_requirements` (0) exactly matched the backup.

Local HTTP authentication verified the generated Admin, Teacher, and Student accounts against their dashboard, analytics, reports, question-bank, performance, history, and Quality & Reliability routes. An isolated local Chrome renderer confirmed that the populated Admin Analytics, Teacher Analytics, Student Performance, and Quality & Reliability screens render live calculation results. The browser access host was unavailable, so this local renderer was used for the visual fallback.

No supplied Stakeholder/FMEA/HOQ workbook was present; no replacement quality records were invented or imported.

```powershell
.\venv\Scripts\python.exe -m pytest tests\test_demo_seed_script.py -q
# 2 passed in 1.14s

.\venv\Scripts\python.exe -m pytest -q
# 76 passed in 183.54s (0:03:03)
```

## Final closeout verification — 12 December 2026

```powershell
.\venv\Scripts\python.exe -m pytest -q
# 76 passed in 172.60s (0:02:52)
```

This read-only closeout confirmed the current three-portal implementation and all preceding navigation, Smart Import, assessment, Quality & Reliability, and demonstration-data regression coverage remain green. No production database, roles, routes, or user records were modified during this pass.
# College Review 3 & 4 verification — 12 December 2026

## Commands and actual results

```powershell
.\venv\Scripts\python.exe -m pytest -q tests\test_review34_enhancements.py tests\test_quality_reliability.py
# 8 passed in 13.32s

.\venv\Scripts\python.exe -m pytest -q
# 81 passed in 179.50s (0:02:59)
```

## Database migration verification

- Created `quiz.db.pre_review34_risk_history_20261212_001.sqlite` with SQLite's backup API; backup integrity check: `ok`.
- Ran `init_database` against `tmp/review34_migration_validation.sqlite`; integrity check: `ok`, foreign-key check: 0 rows, new tables present.
- Ran the same idempotent migration against `quiz.db`; integrity check: `ok`, foreign-key check: 0 rows.

## Browser and responsive verification

- The interactive browser provider reported `Browsers: Error: The browser access host is unavailable`; no existing Chrome tab was controlled.
- An isolated local test server rendered the unauthenticated Login UI with headless local Chrome at 390×844, 768×1024, and 1440×1000. Screenshots: `tmp/browser_qa_screenshots/login-390.png`, `login-768.png`, and `login-1440.png`.
- The authenticated Admin, Teacher, and Student click-through workflow, dark-theme inspection, browser download inspection, keyboard interaction, and console/network capture could not be run without that provider. Automated route/service tests did run.

## Spreadsheet deliverable verification

- The required artifact-tool workflow was used. It rendered `docs/college_review/workbooks/stakeholder-requirement-analysis-preview.png`, but XLSX export failed twice with `fetch failed`, including for a minimal formula workbook. No alternate spreadsheet library was used. The requested `.xlsx` files are therefore not claimed as delivered.

## Final rerun after detail-route regression

```powershell
.\venv\Scripts\python.exe -m pytest -q
# 82 passed in 179.07s (0:02:59)
```

## Git publication verification — 14 December 2026

```powershell
.\venv\Scripts\python.exe -m pytest -q
# 82 passed in 227.25s (0:03:47)
```

The suite ran against its isolated temporary databases. No production database, local credentials, uploads, or Git remote were used.

## GitHub publication preflight - 18 December 2026

```powershell
.\venv\Scripts\python.exe -m pytest -q
# 82 passed in 175.22s (0:02:55)
```

This release-preparation rerun used pytest's isolated temporary databases. No
production database, uploads, local credentials, Git remote, or GitHub account
was used. The repository now includes a GitHub Actions workflow for the same
command, but it has not executed because no remote repository has been created
or configured.

## Teacher workbook review baseline - 26 December 2026

```powershell
.\venv\Scripts\python.exe -m pytest -q
# 82 passed in 181.96s (0:03:01)
```

The suite used disposable test databases. A separate disposable-database check
reproduced a grading defect: with the allowed passing threshold set to 0% and
an objectively graded score of 0%, the recorded `passed` value was 0 and no
certificate was issued. The preliminary analysis is recorded in
`docs/college_review/TEACHER_WORKBOOK_REVIEW_IN_PROGRESS.md`. No correction or
post-fix regression result is claimed.

## Zero-threshold grading correction - 26 December 2026

```powershell
.\venv\Scripts\python.exe -m pytest -q tests\test_grading.py::test_passing_threshold_and_certificate_for_zero_score tests\test_teacher_portal.py::test_zero_passing_threshold_survives_edit_and_manual_grading
# Before correction: 2 failed, 1 passed in 7.62s
# After correction: 3 passed in 6.99s

.\venv\Scripts\python.exe -m pytest -q
# 85 passed in 195.14s (0:03:15)
```

Tests used temporary databases. The correction does not modify existing
attempts or certificates. The PDCA record and scope are documented in
`docs/college_review/PDCA_ZERO_THRESHOLD.md`.

