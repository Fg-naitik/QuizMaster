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
- User registration, authentication, and role-based access control (Learner and Administrator roles).
- Interactive, timed multiple-choice exam taking with automated expiration handling.
- Instant server-side evaluation with normalized answer verification.
- Post-assessment review with color-coded correctness and educational explanations.
- Student attempt history and performance tracking.
- Administrative quiz lifecycle management (CRUD), question bank authoring, and CSV report export.
- System activity audit logging.

---

### 3. User Classes and Characteristics

1. **Unauthenticated Visitor (Guest):**
   - Can access the landing page, browse published quizzes in the catalog, and read Help/About documentation.
   - Must register or sign in to start a quiz attempt.

2. **Learner (Student):**
   - Authenticated user who can start new quiz attempts or resume in-progress attempts.
   - Can view personal attempt history, scores, percentages, letter grades, and question explanations.
   - Cannot access administrative controls or inspect unpublished quizzes.

3. **Administrator:**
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
| **FR-12** | Results | Result Card & Explanations | Displays instant score card with question-by-question review, selected answers, correct answers, and explanations. |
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
- `users`: User profiles with roles (`student`, `admin`), email, and hashed credentials.
- `quizzes`: Quiz metadata, duration limit, and publication status.
- `questions`: Multiple-choice questions, options A–D, correct answer key, and educational explanation.
- `quiz_attempts`: Attempt records tracking user, quiz, score, percentage, duration taken, latency, and status (`in_progress`, `completed`, `timed_out`).
- `answers`: Individual student answer selections mapped to attempt and question records.
- `audit_logs`: System and administrative event logs.
