# QuizMaster Professional Enhancement Plan

## Architectural baseline

QuizMaster has exactly three portals: **Admin**, **Teacher**, and **Student**. Admin is the installation's highest authority. There is no Super Admin portal or role, and institutional SaaS features—organization provisioning, subscriptions, billing, payments, and multi-organization administration—are explicitly out of scope.

Existing `college_id` data remains as a backward-compatible ownership boundary while the application operates as one institutional platform. It is not a license to add tenant-management workflows.

## Delivery milestones

| Milestone | Scope | Status | Acceptance evidence |
| --- | --- | --- | --- |
| 1. Architecture correction | Remove Super Admin endpoints, roles, UI, plan management, and provisioning; preserve legacy records through an idempotent role migration. | Complete | Admin/Teacher/Student are the only portals; `/super-admin/*` is unregistered and returns 404. |
| 2. Admin Quality & Reliability | Provide Admin-only measured indicators, Issue Resolution, Risk Register with calculated Risk Priority Scores, and Continuous Improvement records. | Complete (initial) | All records are service-backed and role-protected; risk templates are explicitly proposed rather than incidents. |
| 3. Academic analytics foundation | Reusable Admin institutional analytics, Teacher examination/question/topic analytics, and Student personal performance. | Complete | `analytics_service.py` uses authorized finalized attempts; Admin and Student route tests cover actual values. |
| 4. Reporting center | Role-scoped previews and CSV/XLSX/PDF/print exports with safe spreadsheet cells. | Complete | Admin and Teacher export paths are authorized; Admin date, department, class, and subject filters propagate into the selected export. |
| 5. Feedback and issue workflow | Examination feedback, student question issue reporting, teacher investigation, private notifications. | Complete | Student ownership, teacher authorization, response/resolution, and notification delivery are regression-tested. |
| 6. Academic outcomes | Teacher-created course outcomes, question mappings, and attainment thresholds. | Complete | Mapping only permits teacher-owned or shared questions and renders measured attainment. |
| 7. Internal quality expansion | Stakeholder register, Requirements & Quality Mapping, and operational Issue Distribution. | Complete | Admin-only routes use persisted records; risk reassessment and issue history are append-only and regression-tested. |
| 8. Professional experience | Role-aware search, command palette, notifications, theme consistency, safe PWA foundation. | Complete (browser/accessibility QA pending) | Search is role-scoped; service worker caches static assets only. |
| 9. Reliability and final QA | Full regression, route/template smoke checks, migrated-copy validation, manual responsive/accessibility review. | Partially complete | Migration copy and full isolated regression pass; browser host still prevents authenticated manual UI verification. |

## Non-negotiable safeguards

- Preserve existing accounts, attempts, quizzes, and uploaded records; never reset `quiz.db`.
- Back up and integrity-check the production database before schema changes, then validate migrations against a copy.
- Keep quality management internal to Admin. Teachers may resolve teaching/question issues assigned to them, but cannot access risk, stakeholder, or requirements-quality records.
- Do not claim availability, grading accuracy, or other system health measures when data is unavailable.
# College Review 3 & 4 Final Enhancement Plan — Completed Items

## Phase record (12 December 2026)

1. **Audit and backup — complete.** Audited code, schema, records, existing plans, and public navigation; created a consistent SQLite backup before the only schema change.
2. **Analytics and reporting — complete.** Implemented shared Admin filters and richer actual-data aggregates; added teacher diagnostic and student progress calculations.
3. **Quality and reliability — complete.** Implemented evidence-gated risk reassessment, issue history, register filtering, and export.
4. **Integrity and feedback — verified.** Existing duplicate protection, feedback, question issue, CSRF, and role-scoping flows are covered by the full regression suite.
5. **Documentation — complete except workbook export artifact.** Added `docs/college_review`; proposed versus observed evidence is explicit.
6. **Verification — automated complete; browser/provider limited.** Final full suite: 82 passed. Browser provider and artifact-tool XLSX export limitations are recorded, not hidden.

