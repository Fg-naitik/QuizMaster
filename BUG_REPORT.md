# QuizMaster Bug Report

| ID | Severity | Root cause | Fix | Verification |
| --- | --- | --- | --- | --- |
| REC-001 | High | Multiple-answer HTML controls submit a list, while question normalization called `.strip()` on that list. The question was rejected, leaving only seven created formats. | Normalize list values safely before the multiple-answer branch retains its selected options. | `test_all_eight_question_types_and_partial_credit_grading` passes. |
| REC-002 | Low | MCQ validation text differed from the documented/tested message. | Restored the precise actionable message including the option separator. | `test_question_validation_invalid_correct_answer` passes. |
| REC-003 | Medium | The general no-re-sit rule ran before a configured maximum-attempt rule, hiding the more specific outcome. | Evaluate `max_attempts` before the re-sit restriction. | `test_exam_config_limits_randomization_and_result_hiding` passes. |
| REC-004 | Critical | Late submissions could be finalized as completed if a stale client form posted without `is_timeout=1`; the deadline was not independently checked while grading. | Derive timeout state from persisted `started_at` and quiz duration during transactional grading. | `test_server_marks_late_submission_as_timed_out` passes. |
| REC-005 | High | Student file responses were written to Flask's public static folder and the download endpoint did not prove the requesting teacher could grade the owning quiz. | Store new responses privately, block direct legacy static URLs, and require creator/collaborator grading access before file download. | `test_submission_download_requires_teacher_grading_access` passes. |
| REC-006 | Medium | Webhook secrets existed in schema but were not used; no grading/certificate event dispatch was connected. | Generate a one-time secret for HTTPS webhook registration; sign post-commit payloads with timestamped HMAC-SHA256 and persist delivery status. | `test_webhook_delivery_is_hmac_signed` passes. |

No database reset, record deletion, or destructive repair was used.

| ID | Severity | Root cause | Fix | Verification |
| --- | --- | --- | --- | --- |
| REC-007 | High | Admin Analytics and Reports Center had no shared date, department, class, or subject filter contract; exports therefore could not demonstrate selected scope. | Added validated shared filters and propagated them into analytics queries and all report exports. | `test_admin_filters_apply_to_analytics_reports_and_exports` passes. |
| REC-008 | Medium | The Risk Register displayed residual columns but provided no action/verification workflow or retained reassessment evidence. | Added append-only reassessment history, action/verification validation, Admin detail UI, filtered export, and idempotent migration. | `test_risk_reassessment_requires_action_and_verification_and_preserves_history` passes. |
| REC-009 | Medium | Issue status changes overwrote the current record without a reviewable history. | Added append-only issue history and Admin issue-detail view. | `test_issue_status_updates_are_retained_in_history` passes. |
