# API and Route Documentation

QuizMaster is primarily server-rendered. Browser mutations are CSRF-protected; API endpoints use scoped API keys and must enforce record ownership.

| Route family | Consumer | Notes |
| --- | --- | --- |
| `/admin/analytics` | Admin | Date, department, class, and subject filters. Aggregated finalized non-guest data only. |
| `/admin/reports` and `/admin/reports/export/{csv,xlsx,pdf}` | Admin | Selected filters are propagated into each export. |
| `/teacher/results` and exports | Teacher | Owned/explicitly shared examination scope. |
| `/teacher/analytics` | Teacher | Class analytics, diagnostics, timing, and sample-gated discrimination. |
| `/student/performance` | Student | Own published results only. |
| `/admin/quality/*` | Admin | Internal issue, risk, improvement, stakeholder, and requirements records. |
| `/portal/search` | Authenticated users | Returns only permitted results. |

All error responses use normal Flask error handling and do not disclose answer keys or private source documents.
