# Teacher workbook review: preliminary findings

Review date: 26 December 2026. This is an incomplete assessment, not the
requested final 70-requirement traceability matrix. The source is the supplied
`QuizMaster_TQM_Teacher_Template.xlsx`; its original remains unchanged.

## Source structure and priority

The workbook contains `Stakeholder VOC FMEA`, `HOQ Core Modules`, `Module
Priorities`, and `Functional Benchmark` sheets. The stakeholder sheet contains
VOC and requirement identifiers, original failure-mode ratings, proposed target
ratings, and verification methods. The priority sheet ranks Examination Delivery
first, Smart Import second, Grading third, and Scheduling & Assignment fourth.
Revised RPN values are proposed targets and are not verified operational results.

## Preliminary gap: zero passing threshold

- Related requirements: `VOC-019` / `QM-FR-019` (objective score),
  `VOC-063` / `QM-FR-063` (manual result), and `VOC-066` / `QM-FR-066`
  (certificate eligibility). The workbook's original RPN values for these rows
  are 180, 160, and 160 respectively; no revised value is supported by this
  finding alone.
- The Teacher create and edit forms allow a 0% passing threshold. The edit
  template displays 40 when the stored value is zero. `grading_service.py`,
  `teacher_service.py`, and `certificate_service.py` use `value or 40.0`,
  replacing an actual zero with 40.
- Reproduction on an isolated temporary database: set a quiz's passing threshold
  to 0, complete an objectively graded attempt with 0%, and inspect the stored
  outcome. Actual: `passed=0`, with no certificate. Expected under the permitted
  threshold: the passing comparison uses 0, not 40. The source path for manual
  grading and the edit template were inspected but not independently reproduced.
- Status: **corrected and regression-tested for the zero-threshold scenario**.
  Automatic and manual grading, certificate eligibility, and edit-field display
  now retain zero. Regression tests check zero and 40% thresholds, pending manual
  grading, and certificate behavior. Existing attempts and certificates were
  not modified; see `PDCA_ZERO_THRESHOLD.md` for the evidence and limitations.

## Coverage boundary

The baseline full suite passed (see `TEST_REPORT.md`). A passing suite does not
establish all workbook acceptance criteria. Individual classification and
evidence mapping of all 70 VOCs, full FMEA control verification, SRS revision,
PDCA completion, workbook update, and GitHub publication remain outstanding.
