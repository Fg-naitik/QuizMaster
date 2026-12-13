# Software Requirements Specification — College Review Edition

## Scope

QuizMaster is a server-rendered online assessment platform built with Flask, Jinja2, vanilla JavaScript, CSS, and SQLite. It has exactly three portals: Admin, Teacher, and Student. It does not include a Super Admin role, institutional provisioning, subscriptions, payments, or AI services.

## Core requirements

| ID | Requirement | Acceptance evidence |
| --- | --- | --- |
| FR-01 | Authenticate users and enforce role ownership at route and service layers. | `routes/auth.py`, decorators, RBAC tests. |
| FR-02 | Teachers author, schedule, import, assign, evaluate, and report on authorized examinations. | Teacher routes/services and Smart Import tests. |
| FR-03 | Students access only available examinations and their own answers, feedback, and results. | Student route guards and delivery tests. |
| FR-04 | Assessment submission, grading, and attempt finalization are transaction-safe and duplicate resistant. | Grading service and integrity tests. |
| FR-05 | Admins view institution-scoped analytics and exports with date, department, class, and subject filters. | `analytics_service.py`, Admin report tests. |
| FR-06 | Admin-only Quality & Reliability retains observed issues, risk reassessments, and improvement records. | `quality_service.py`, quality tests. |
| FR-07 | Feedback and reported questions remain visible only to their student, authorized teacher, or Admin as appropriate. | Engagement service and portal tests. |
| FR-08 | The UI remains responsive, keyboard-operable, theme-aware, and uses the shared application shell. | `base.html`, `main.js`, UI checks. |

## Quality requirements

- Browser state-changing forms require CSRF protection.
- Exports and analytics use persisted, scoped records; unavailable measures remain unavailable.
- Import source files remain private to their importing teacher and are processed locally.
- Marks validation is enforced by both the review UI and server-side business rules.
- Migrations are idempotent, preserve data, use foreign keys, and are validated on a copied database before production use.
