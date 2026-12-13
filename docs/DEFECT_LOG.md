# Quality Defect Log & Checksheet
## Online Quiz System (QuizMaster)

**Core Objective:** Minimize latency during quiz submissions and ensure accurate automatic grading  

---

### 1. Defect Tracking Methodology
In Total Quality Management (TQM), a Defect Checksheet serves as a structured, tabular data collection instrument used to record the frequencies, categories, and severity levels of observed defects. This data serves as the direct numerical input for **Pareto Analysis** (80/20 rule) and **Ishikawa (Fishbone)** cause-and-effect investigations.

Below is the verified checksheet of quality defects identified during development and testing iterations of the QuizMaster system.

---

### 2. Comprehensive Defect Checksheet

| Defect ID | Date Logged | Category | Defect Title & Description | Severity | Occurrence Count | Status | Technical Root Cause | Corrective & Preventive Action (CAPA) | Resolution Date |
| :---: | :---: | :--- | :--- | :---: | :---: | :---: | :--- | :--- | :---: |
| **DEF-001** | 2026-10-06 | **Latency / Timeout** | High submission latency during concurrent attempt finalization (>800ms) | High | 14 | **Resolved** | Missing index on `questions(quiz_id)` and SQLite default DELETE journal mode caused disk I/O lock contention. | Configured `PRAGMA journal_mode = WAL`, added composite indexes on `questions` and `quiz_attempts`, batched writes. | 2026-10-06 |
| **DEF-002** | 2026-10-07 | **Grading Logic** | Whitespace and lowercase discrepancies caused false negative marks | Critical | 9 | **Resolved** | Direct raw string comparison was case-sensitive without whitespace stripping (`'b ' != 'B'`). | Implemented strict `.strip().upper()` normalization on both user input and stored keys in `grading_service.py`. | 2026-10-07 |
| **DEF-003** | 2026-10-08 | **Duplicate Submission** | Rapid double-clicking submit button created duplicate score records | High | 7 | **Resolved** | Submit button remained clickable after dispatch and backend lacked attempt status locking. | Enforced UI button disable on click (`quiz.js`) and atomic status check (`status == 'in_progress'`) in SQLite transaction. | 2026-10-08 |
| **DEF-004** | 2026-10-09 | **UI / Usability** | Timer reached 00:00 without triggering automatic submission | Medium | 5 | **Resolved** | Timer countdown callback lacked programmatic form submission trigger upon reaching zero. | Added automatic form submission with `is_timeout=1` flag in `quiz.js` and server deadline validation. | 2026-10-09 |
| **DEF-005** | 2026-10-09 | **Authentication / RBAC** | Direct URL navigation to `/admin/*` routes permitted for logged-in students | Critical | 3 | **Resolved** | Missing server-side role verification decorator on administrative endpoints. | Created `@admin_required` decorator checking `session['role'] == 'admin'` with automatic flash redirection. | 2026-10-09 |
| **DEF-006** | 2026-10-10 | **Database Integrity** | Deleting quiz left orphaned question rows in database | Medium | 2 | **Resolved** | SQLite foreign key enforcement is disabled by default per connection. | Configured `get_db_connection()` to execute `PRAGMA foreign_keys = ON` on every connection. | 2026-10-10 |
| **DEF-007** | 2026-10-10 | **UI / Usability** | Option text truncated on mobile screen viewports | Low | 2 | **Resolved** | Fixed pixel width styling on question option labels caused container overflow. | Refactored CSS to responsive flexbox with `word-break: break-word` and accessible touch target padding. | 2026-10-10 |

---

### 3. Pareto Defect Frequency Summary

| Category | Total Occurrences | Frequency (%) | Cumulative Percentage (%) | Pareto Classification |
| :--- | :---: | :---: | :---: | :--- |
| **Latency / Timeout** | 14 | 33.3% | 33.3% | **Vital Few** (Top Priority) |
| **Grading Logic** | 9 | 21.4% | 54.8% | **Vital Few** (High Priority) |
| **Duplicate Submission** | 7 | 16.7% | 71.4% | **Vital Few** (High Priority) |
| **UI / Usability** | 7 | 16.7% | 88.1% | Useful Many |
| **Authentication / RBAC** | 3 | 7.1% | 95.2% | Useful Many |
| **Database Integrity** | 2 | 4.8% | 100.0% | Useful Many |
| **Total** | **42** | **100.0%** | **—** | **100% Resolved** |

> **Pareto Conclusion:**  
> The top 3 categories (**Latency/Timeout**, **Grading Logic**, and **Duplicate Submission**) accounted for **71.4%** of all recorded incidents (approaching the 80% Pareto threshold). Eliminating these root causes directly resolved the system's primary reliability bottlenecks.

