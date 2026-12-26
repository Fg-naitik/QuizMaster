# PDCA: zero passing threshold

## Plan

- Related requirements: VOC-019 (objective grading), VOC-063 (manual grading)
  and VOC-066 (certificate eligibility).
- Failure: a teacher can set a 0% pass threshold, but the application treated
  zero as a missing value and used 40% when calculating pass status. The edit
  form also displayed 40 for a saved zero.
- Root cause: truth-value fallback (`value or 40`) conflated numeric zero with
  missing data. The affected database queries already use SQL `COALESCE` for
  actual nulls.
- Acceptance target: a completed attempt at 0% passes at a 0% threshold but
  fails at 40%; pending manual evaluation does not issue a certificate; the
  saved threshold displays unchanged.

## Do

Use the database-provided threshold in automatic grading, manual grading, and
certificate eligibility. The edit control now falls back only for null. No
existing attempt or certificate record was changed.

## Check

On isolated pytest databases, the new focused cases initially produced two
failures and one pass; after correction all three passed. They check the stored
pass status and certificate for 0% and 40% thresholds, plus edit rendering and
manual grading before and after evaluation. The full suite then passed: 85 tests
in 195.14 seconds. See `TEST_REPORT.md` for commands and context.

The workbook's initial RPN values for VOC-019, VOC-063, and VOC-066 are 180,
160, and 160 respectively. Their revised ratings remain **pending verification**:
these deterministic tests do not measure operational occurrence or detection.

## Act

Retain the boundary regression tests. Review any historical 0%-threshold
attempts separately before any remediation, since this change does not rewrite
past decisions. Broader workbook requirements and operational evidence remain
subject to the ongoing review.
