# Test Cases

| ID | Scenario | Expected result |
| --- | --- | --- |
| AUTH-01 | Authenticate Admin, Teacher, and Student accounts | Correct portal and session scope. |
| RBAC-01 | Student requests Admin Quality & Reliability route | Access denied without internal record exposure. |
| IMP-01 | Import PDF/image question source | Teacher-only source, review before draft save, no external provider. |
| GRD-01 | Submit a finalized attempt twice | First submission finalizes; repeated submission is blocked. |
| ANL-01 | Filter Admin analytics by date/class/subject | Only matching finalized, non-guest attempts are aggregated. |
| RPT-01 | Export selected Admin report filter | CSV/XLSX/PDF is based on the same filter set as the browser register. |
| TAN-01 | Teacher diagnostics with at least 10 answer rows | Difficulty, answer rate, unanswered count, and discrimination are calculated. |
| TAN-02 | Teacher diagnostics below sample threshold | Discrimination reports insufficient sample, not a guessed value. |
| STU-01 | Student performance route | Only own published attempts and topic results appear. |
| QLT-01 | Record residual RPN with no action or verification | Rejected with actionable validation. |
| QLT-02 | Record evidence-backed residual RPN | Original risk remains; history row and revised RPN persist. |
| QLT-03 | Update an observed issue status | Update is recorded in issue history. |
| UI-01 | Verify 390, 768, 1440 px and both themes | No horizontal body overflow, hidden action, or contrast regression. |
