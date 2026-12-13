# QuizMaster College Review 3 & 4 Evidence Pack

This directory is the college-review companion to the production application. It is deliberately separate from Teacher and Student screens: Quality & Reliability terminology and academic quality-analysis material are not public portal content.

## Evidence boundary

- The audit was run on 12 December 2026 against the local `quiz.db` after integrity and foreign-key checks passed.
- The database contains a reproducible demonstration dataset. Demonstration activity is not presented as live operational measurement.
- `quality_risks` contained 13 records, all marked `proposed_template`; `defect_logs` contained 7 legacy templates and no observed issue records. Proposed ratings are never labelled as incidents.
- The repository did not establish an externally assigned quality objective. The CTQ, FMEA, and House of Quality material is therefore labelled as proposed academic analysis pending supervisor confirmation.

## Contents

| Document | Purpose |
| --- | --- |
| [SRS](SRS.md) | Current three-portal product requirements and acceptance criteria. |
| [System architecture](SYSTEM_ARCHITECTURE.md) | Flask, services, data flow, and authorization boundaries. |
| [Database design and ER](DATABASE_DESIGN_ER.md) | Schema groups, relationships, indexes, and migrations. |
| [Role and permission matrix](ROLE_PERMISSION_MATRIX.md) | Admin, Teacher, and Student authority boundaries. |
| [Module inventory](MODULE_INVENTORY.md) | Delivered, integrated modules and entry points. |
| [API documentation](API_DOCUMENTATION.md) | Scoped REST/API behavior and browser routes. |
| [Stakeholder, Voice, and CTQ](STAKEHOLDER_VOICE_CTQ.md) | Proposed academic requirements analysis. |
| [FMEA and House of Quality](FMEA_AND_HOQ.md) | Formula definitions and evidence treatment. |
| [SIPOC, Fishbone, and Pareto](SIPOC_FISHBONE_PARETO.md) | Process and root-cause analysis boundaries. |
| [Test cases](TEST_CASES.md) | Repeatable verification coverage. |
| [Traceability matrix](REQUIREMENTS_TRACEABILITY.md) | Requirements-to-code-and-test mapping. |
| [Final verification](FINAL_VERIFICATION_REPORT.md) | Migration, test, browser, and deliverable results. |

`workbooks/` is reserved for the required Excel deliverables and their rendered previews. The available spreadsheet runtime failed during XLSX export; see the final verification report for the exact blocker and completed formula specifications.
