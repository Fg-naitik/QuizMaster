# Software Requirements Specification (SRS)
## Online Quiz System (QuizMaster)

---

### 1. Introduction and Purpose

This Software Requirements Specification (SRS) describes the functional, non-functional, interface, and data requirements for **QuizMaster**, an independent online quiz and practice assessment platform.

QuizMaster allows learners to explore educational quizzes, take timed assessments, receive instant scores, and review detailed question explanations, while providing instructors and administrators with tools to author quizzes, manage question banks, and audit attempts.

---

### 2. Product Scope

QuizMaster is a full-stack web application built using Python, Flask, and SQLite. It provides:
- Public discovery and browsing of published assessments.
- User registration, authentication, and role-based access control for Admin, Teacher, and Student.
- Interactive, timed multiple-choice exam taking with automated expiration handling.
- Server-side objective evaluation and teacher evaluation for applicable written responses.
- Post-assessment review subject to the configured release and answer-visibility policy.
- Student attempt history and performance tracking.
- Administrative quiz lifecycle management (CRUD), question bank authoring, and CSV report export.
- System activity audit logging.

---

### 3. User Classes and Characteristics

1. **Unauthenticated Visitor (Guest):**
   - Can access the landing page, browse published quizzes in the catalog, and read Help/About documentation.
   - May start an examination without registration only through an enabled guest link and its configured access conditions.

2. **Learner (Student):**
   - Authenticated user who can start new quiz attempts or resume in-progress attempts.
   - Can view personal attempt history, scores, percentages, letter grades, and question explanations.
   - Cannot access administrative controls or inspect unpublished quizzes.

3. **Teacher:**
   - Authors and manages permitted quizzes and question banks, assigns examinations, reviews imports, monitors attempts, and evaluates written responses within authorized scope.

4. **Administrator:**
   - Authenticated user with elevated privileges.
   - Can create, edit, publish, unpublish, and delete quizzes.
   - Can author, edit, and delete questions within quizzes.
   - Can inspect student attempt submissions, export grade reports to CSV, and review audit logs.

---

### 4. Functional Requirements

| Identifier | Category | Requirement Description | Acceptance Criteria |
|---|---|---|---|
| **FR-01** | Account | User Registration | Validates unique username (3-30 chars) and unique email format; hashes password with PBKDF2-SHA256. |
| **FR-02** | Account | User Authentication | Authenticates via username or email; initiates secure session cookies; supports secure sign-out. |
| **FR-03** | Security | Role-Based Access Control | Strict server-side route guards (`@login_required`, `@admin_required`). Unauthorized access redirects or displays error. |
| **FR-04** | Catalog | Quiz Discovery | Displays published quizzes with search and filter capabilities. Unpublished quizzes remain hidden from learners. |
| **FR-05** | Admin | Quiz CRUD | Administrator can create, update, publish/unpublish, and delete quizzes. |
| **FR-06** | Admin | Question Management | Administrator can add, edit, and delete questions with 4 choices, a correct answer, and an explanation. |
| **FR-07** | Exam | Exam Session Initiation | Begins a new attempt or resumes an existing in-progress attempt. Correct answers are strictly concealed from student view. |
| **FR-08** | Exam | Timed Examination | Displays synchronized countdown timer based on server-stored start timestamp; auto-submits on expiration. |
| **FR-09** | Exam | Navigation & Unanswered Guard | Provides question jump palette indicating answered questions; alerts user if submitting with unanswered questions. |
| **FR-10** | Grading | Instant Auto-Grading | Evaluates selected answers with whitespace and case canonicalization; calculates score, percentage, and letter grade in a single atomic database transaction. |
| **FR-11** | Reliability| Duplicate Submission Lock | Database status check prevents re-evaluating or modifying an already completed or timed-out attempt. |
| **FR-12** | Results | Result Card & Explanations | Displays published results and permitted question review in accordance with the configured release and answer-visibility policy. |
| **FR-13** | Reporting | CSV Export | Generates downloadable CSV containing student attempt records for administrative analysis. |
| **FR-14** | Audit | Activity Logging | Records administrative events (quiz creation, edits, deletions) and authentication events with timestamps and IP addresses. |

---

### 5. Non-Functional Requirements

#### 5.1 Performance Requirements
- **Response Latency:** Server-side answer evaluation and attempt persistence should execute rapidly (under 300 ms target on standard hardware).
- **Concurrency:** The database uses SQLite in Write-Ahead Logging (WAL) mode to permit concurrent reads during write operations.

#### 5.2 Security Requirements
- **Password Storage:** All passwords must be salted and hashed using PBKDF2:SHA256 (via Werkzeug).
- **Session Security:** Session cookies must use `HttpOnly` and `SameSite=Lax` flags to mitigate client-side script tampering.
- **Answer Concealment:** Query projections for student exam templates must exclude the `correct_answer` column until an attempt is finalized.
- **Privacy:** Users may only view their own attempt results; attempts by other users are inaccessible.

#### 5.3 Reliability and Data Integrity
- **Atomicity:** Scoring, answer insertion, and attempt status transition must occur inside an ACID transaction (`BEGIN` ... `COMMIT` / `ROLLBACK`).
- **Referential Integrity:** Foreign keys are enforced (`PRAGMA foreign_keys = ON`) with cascading deletions for associated questions and attempts.

#### 5.4 Usability and Accessibility
- **Responsive Layout:** Compatible with desktop, tablet, and mobile viewports.
- **Theme Support:** User-selectable Light and Dark modes with persistent storage in browser local storage.
- **Micro-Interactions:** Password reveal toggle on authentication forms and double-click prevention on submission buttons.

---

### 6. Data Requirements

The application stores data in the following relational schema:
- `users`: User profiles with roles (`student`, `teacher`, `admin`), email, and hashed credentials.
- `quizzes`: Quiz metadata, duration limit, and publication status.
- `questions`: Multiple-choice questions, options A–D, correct answer key, and educational explanation.
- `quiz_attempts`: Attempt records tracking user, quiz, score, percentage, duration taken, latency, and status (`in_progress`, `completed`, `timed_out`).
- `answers`: Individual student answer selections mapped to attempt and question records.
- `audit_logs`: System and administrative event logs.

## 7. Current functional module scope

The teacher workbook groups requirements under these 14 modules. Its `QM-FR-*`
and `QM-NFR-*` identifiers are proposed detailed requirements; their presence
in the workbook does not by itself establish implementation or verification.
The older identifiers above are retained for traceability. See the college
review evidence and test report for the actual status and limitations.

| Module | Scope and principal implementation | Related older requirements |
| --- | --- | --- |
| M01 Admin & Academic Management | Admin academic hierarchy, users, enrollments and teacher assignments: `routes/admin.py`, `services/tenant_service.py`. | FR-05, FR-06 |
| M02 Account & Portal Access | Registration, login, roles and session protections: `routes/auth.py`, `app.py`. | FR-01, FR-02, FR-03 |
| M03 Quiz Creation & Publishing | Teacher and Admin authoring and publication: `routes/teacher.py`, `services/teacher_service.py`, `services/quiz_service.py`. | FR-05, FR-06 |
| M04 Question Bank | Reusable questions, type validation and reuse: `services/question_bank_service.py`, `services/question_types.py`. | FR-06 |
| M05 Smart Import | Local PDF/image extraction, editable review and authorized destination commit: `services/smart_import_service.py`, `routes/teacher.py`. | Extends FR-06 |
| M06 Scheduling & Assignment | Timing, attempt limits and assignment: `services/teacher_service.py`, `services/quiz_service.py`. | FR-07, FR-08 |
| M07 Examination Delivery | Eligible attempt start, timer, answers, submission and guest-link delivery: `routes/student.py`, `routes/delivery.py`, `services/quiz_service.py`. | FR-04, FR-07, FR-08, FR-09, FR-11 |
| M08 Examination Monitoring | Authorized teacher attempt and participation views: `routes/teacher.py`, `services/teacher_service.py`. | Extends FR-14 |
| M09 Grading | Objective and manual evaluation: `services/grading_service.py`, `services/teacher_service.py`. | FR-10, FR-11 |
| M10 Results & Feedback | Scoped results, release policies and feedback: `routes/student.py`, `services/engagement_service.py`. | FR-12 |
| M11 Certification | Eligibility, issuance and public code verification: `services/certificate_service.py`, `routes/delivery.py`. | New scope |
| M12 Analytics | Scoped Admin, Teacher and Student analytics: `services/analytics_service.py`, `services/teacher_service.py`. | Extends FR-13 |
| M13 Reporting & Export | Scoped reports and CSV, Excel and PDF exports: `services/reporting_service.py`, `services/export_service.py`, `routes/admin.py`. | FR-13 |
| M14 Quality & Reliability | Admin-only internal risk, issue, improvement and traceability records: `routes/quality.py`, `services/quality_service.py`. | Extends FR-14 |

## 8. Business processes and acceptance boundaries

Teachers prepare questions, optionally review local imports, configure and
assign exams, then evaluate pending written answers. Students start eligible
exams, save or submit responses, and access results when the release policy
permits. Admins manage academic records and internal reliability information.
Unauthorized users must not receive another student's results, exam keys during
an active attempt, private import papers, or internal quality records.

For a complete manual grading workflow, pending responses must not be treated
as final; objective and manual pass calculations must use the stored passing
threshold, including zero. Certificate issuance must check eligibility and
published results. Smart Import must require teacher review before committing.
The regression suite checks selected examples of these requirements; it is not
proof of every scenario or operational performance target.

In addition to the entities above, the schema includes academic hierarchy and
enrollment tables, question-bank and import records, certificates, feedback,
and Admin-only quality and history tables. See
`college_review/DATABASE_DESIGN_ER.md` and `database.py` for details.

## 9. Known limitations and verification

- Scanned PDF and image import requires a local OCR runtime and teacher review;
  complex tables, diagrams and handwriting may need correction.
- Prior browser testing was limited by unavailable interactive browser access.
- A 0% passing threshold was corrected for future grading. Existing attempts
  and certificates were not rewritten; historical records need separate review.
- The workbook's revised RPNs are proposed, not measured outcomes. Individual
  VOC status and verification remain under review in
  `college_review/TEACHER_WORKBOOK_REVIEW_IN_PROGRESS.md`.
- Test runs and dates are recorded in `../TEST_REPORT.md`; a local test result
  should not be represented as an operational measurement.
