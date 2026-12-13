# Requirements Traceability Matrix

| Requirement | Implementation | Regression evidence |
| --- | --- | --- |
| Admin filters and selected exports | `services/analytics_service.py`, `routes/admin.py`, Admin templates | `test_review34_enhancements.py::test_admin_filters_apply_to_analytics_reports_and_exports` |
| Valid date ranges | `normalize_admin_analytics_filters` | `test_admin_filter_validation_rejects_reversed_dates` |
| Teacher diagnostic metrics | `services/teacher_service.py`, teacher analytics template | `test_teacher_question_diagnostics_and_student_trends_use_real_rows` |
| Personal, published-only student trends | `get_student_performance_analytics`, performance template | `test_teacher_question_diagnostics_and_student_trends_use_real_rows` |
| Evidence-gated residual RPN | `risk_reassessments`, `reassess_risk`, quality routes/templates | `test_risk_reassessment_requires_action_and_verification_and_preserves_history` |
| Issue status history | `quality_issue_history`, `update_issue_status`, issue detail view | `test_issue_status_updates_are_retained_in_history` |
| Existing Smart Import repair | parser/review/save services and import tests | Existing import regression suite |
| CSRF and role isolation | shared app hook, decorators, scoped services | Existing security/delivery tests |
