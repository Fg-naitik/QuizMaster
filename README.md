# QuizMaster — Online Quiz System

> Discover quizzes, test your knowledge, and review your results.

QuizMaster is a full-stack web application designed for interactive online assessments and practice testing. It provides learners with timed quizzes, instant evaluation, and detailed answer reviews, while equipping administrators with intuitive tools to author curriculum, manage question banks, and export grade records.

It is a BBAT104 Fundamentals of TQM course project for the 2026-27 academic
session. The product has exactly three role-based portals: Admin, Teacher, and
Student. It is a self-hosted Flask application; this repository does not
provision cloud infrastructure or a hosted service.

---

## Features

### College Review 3 & 4 Evidence Pack

- **Filterable institutional reporting:** Admin academic analytics and the Reports Center share validated date, department, class, and subject filters; CSV, Excel, and PDF exports retain the selected scope.
- **Evidence-based internal reliability controls:** Admins can record risk reassessments only with corrective action and verification notes. Original RPNs and issue status history remain retained for review.
- **Deeper role-safe analytics:** Teacher diagnostics include completion time, unanswered response count, difficulty, and a sample-gated discrimination index. Students see only their published personal trend and topic cues.
- **Review documentation:** [docs/college_review](docs/college_review/README.md) records architecture, permissions, database relationships, traceability, test cases, and evidence boundaries.

The Excel workbook export runtime was unavailable during the final review run; this limitation is recorded in `TEST_REPORT.md` and the evidence pack rather than represented as a completed export.

### Three-Portal Architecture
- **Admin Portal (`/admin`):** The highest administrative authority; manages departments, degree courses, academic sessions, classes & sections, faculty onboarding, student enrollments, certificate branding, REST API keys, webhooks, audit logs, and internal Quality & Reliability operations.
- **Teacher Portal (`/teacher`):** Full faculty cockpit with assigned classes, student history tracking, Question Banks (CRUD, institution sharing, CSV import/export), all **8 question types** (MCQ, True/False, Short Answer, Matching, Descriptive/Essay, Fill-in-the-Blank, Multiple-Answer, File Upload), media & validated YouTube/Vimeo embeds, scheduling, randomization, attempt/IP/password guards, live exam monitoring, manual grading + partial credit adjustments, printable reports, CSV exports, peer collaboration, and private **Smart Question Import** from PDFs and images.
- **Student Portal (`/student`):** Class-assigned and campus-wide quiz discovery, synchronized countdown timers, bookmarking, Prev/Next navigation, draft auto-save with local fallback, tab-switch integrity monitoring, controlled result visibility, attempt history, and automatic printable Certificate generation + public verification (`/verify-certificate`).
- **Link & Embed Delivery (`/exam/link/<token>`, `/exam/embed/<token>`):** Shareable direct examination links with optional password gates and guest participation without exposing student PII or answer keys.

---

## Technology Stack

| Layer | Technology | Description |
|---|---|---|
| **Backend Framework** | Python 3 & Flask 3.1 | Modular blueprint architecture with custom role-based access decorators. |
| **Database** | SQLite3 (WAL mode) | Relational database with Write-Ahead Logging and foreign key constraints for fast concurrent reads and writes. |
| **Template Engine** | Jinja2 & Semantic HTML5 | Server-rendered templates with accessible components and responsive layouts. |
| **Styling & Interaction** | Modern CSS3 & Vanilla JavaScript | Custom design system with light/dark theme variables, mobile drawer, and exam timers. |
| **Authentication & Security** | Werkzeug Security & Flask Sessions | PBKDF2-SHA256 password hashing, `HttpOnly` session cookies, and single-attempt transactional locks. |
| **Automated Testing** | pytest | Comprehensive automated test suite covering authentication, quiz CRUD, grading, security, and performance. |
| **Document Import** | PyMuPDF, Pillow, pytesseract, optional OpenCV preprocessing | Local PDF text extraction and OCR-backed image/scanned-paper review; no examination material is sent to an external AI or OCR API. |

---

## Project Structure

```text
Online_quiz system/
├── app.py                     # Flask application factory and route entrypoints
├── config.py                  # Application settings, session security, and targets
├── database.py                # SQLite connection pool, schema definitions, and seeding
├── requirements.txt           # Python package dependencies
├── routes/
│   ├── admin.py               # Administrator operations, analytics, reports, and quiz CRUD
│   ├── auth.py                # Authentication, registration, RBAC decorators
│   ├── help.py                # Help center and about page routes
│   ├── quality.py             # Admin-only Quality & Reliability workflows
│   ├── teacher.py             # Teacher authoring, evaluation, import, and reports
│   └── student.py             # Student portal, quiz catalog, exam taking, and results
├── services/
│   ├── grading_service.py     # Deterministic evaluation and duplicate submission locks
│   ├── quiz_service.py        # Quiz/question CRUD, exam sessions, and audit logging
│   └── reporting_service.py   # Performance telemetry and CSV exports
├── static/
│   ├── css/
│   │   └── style.css          # Design system, light/dark theme tokens, responsive UI
│   └── js/
│       ├── help.js            # Help center instant search and category filter logic
│       ├── main.js            # Mobile drawer toggle, theme switcher, alert handling
│       └── quiz.js            # Exam countdown timer, jump palette, submit modals
├── templates/
│   ├── about.html             # Product overview and architecture details
│   ├── base.html              # Shared product shell, navigation bar, and footer
│   ├── help.html              # Categorized Help & FAQ center with live search
│   ├── index.html             # Public landing page with featured quiz discovery
│   ├── admin/                 # Administrator dashboards and management screens
│   ├── auth/                  # Sign-in and registration forms
│   ├── errors/                # Error handling templates (403, 404, 500)
│   └── student/               # Learner dashboard, catalog, exam interface, results
├── tests/                     # Automated pytest suite
└── docs/
    ├── SRS.md                 # Software Requirements Specification
    ├── SYSTEM_ARCHITECTURE.md # Architecture, database schema, and workflows
    └── USER_MANUAL.md         # Numbered operational manual for users and admins
```

---

## Getting Started

### Prerequisites
- **Operating System:** Windows 10/11, macOS, or Linux
- **Python Environment:** Python 3.10 or higher (tested on Python 3.14)
- **Package Manager:** `pip`

### 1. Clone & Enter Workspace
```bash
git clone <repository-url>
cd "Online_quiz system"
```

### 2. (Optional) Create a Virtual Environment
```bash
# Windows
py -3 -m venv venv
.\venv\Scripts\activate

# macOS / Linux
python3 -m venv venv
source venv/bin/activate
```

### 3. Install Dependencies
```powershell
# Windows PowerShell
.\venv\Scripts\python.exe -m pip install -r requirements.txt

# macOS / Linux
python3 -m pip install -r requirements.txt
```

### 4. Configure the Environment

Review [`.env.example`](.env.example) for every supported environment variable.
It is a safe placeholder reference only: QuizMaster does not automatically load
a `.env` file, so set values in the actual shell or deployment environment. Do
not commit a real `.env` file, credentials, database file, uploads, or personal
records.

At minimum, set a unique session key and bootstrap passwords before a first
local initialization:

```powershell
$env:SECRET_KEY = "replace-with-a-long-random-session-key"
$env:ADMIN_PASSWORD = "replace-with-a-strong-admin-password"
$env:STUDENT_PASSWORD = "replace-with-a-safe-demo-student-password"
$env:TEACHER_PASSWORD = "replace-with-a-safe-demo-teacher-password"
```

### 5. Initialize Database
Set unique bootstrap credentials before first initialization. Existing accounts are never overwritten by initialization.

```powershell
.\venv\Scripts\python.exe database.py
```

### 6. Run the Automated Test Suite
Tests redirect module bootstrap initialization and every test case to disposable temporary SQLite databases; they do not reset or target `quiz.db`.

```powershell
.\venv\Scripts\python.exe -m pytest -q
```
The latest observed command and result are recorded in
[`TEST_REPORT.md`](TEST_REPORT.md); do not treat an older duration as a current
performance guarantee.

### Smart Question Import and local OCR

Teachers can open **Smart Import** from the Teacher Portal, Question Bank, new-quiz screen, or an examination's **Manage Questions** page. The wizard accepts PDFs, JPG/JPEG, PNG, and WEBP files; validates their actual content; lets the teacher choose PDF pages; then queues detected questions for an editable review. Questions are not copied into a quiz or bank until the teacher explicitly chooses a destination and confirms the import.

Digital PDFs use PyMuPDF directly. Scanned PDFs and images require a local Tesseract installation in addition to the Python packages in `requirements.txt`. On Windows, install a current Tesseract build (for example the maintained UB Mannheim distribution), ensure the installation directory containing `tesseract.exe` is on `PATH`, then open a new PowerShell window and verify:

```powershell
tesseract --version
tesseract --list-langs
```

`eng` is required for English imports. Install the `hin` trained-data package before choosing English + Hindi (`eng+hin`) in the wizard. If Tesseract or a requested language is not available, QuizMaster gives a clear error and does not import questions. OpenCV preprocessing is used when present; OCR still works without it.

Configuration values can be set in the environment before the server starts:

```powershell
$env:SMART_IMPORT_MAX_FILE_SIZE = 10485760   # per file, bytes
$env:SMART_IMPORT_MAX_PAGES = 20
$env:SMART_IMPORT_MAX_IMAGES = 5
$env:SMART_IMPORT_MAX_IMAGE_PIXELS = 24000000
$env:SMART_IMPORT_TIMEOUT_SECONDS = 30
# This is a request-wide Flask limit. Raise it deliberately if a batch's total
# size must exceed 10 MB; the per-file Smart Import limit remains enforced.
$env:MAX_CONTENT_LENGTH = 52428800
```

Source papers are stored below the private `uploads/smart_imports` area, never under `static`. They are removed when an import is completed, cancelled, or fails. Pending review sources remain available only to the importing teacher. OCR confidence is shown only when Tesseract provides real confidence data; handwriting, complex tables, diagrams, and equations require teacher verification.

### 7. Start the Development Server
```powershell
.\venv\Scripts\python.exe app.py
```

Open your browser and navigate to:
```text
http://127.0.0.1:5000/
```

---

## Safe Demonstration Accounts

Create a separate, realistic demo database with operator-selected credentials. The seeder refuses to overwrite an existing file and refuses the production `quiz.db` filename:

```powershell
.\venv\Scripts\python.exe scripts\seed_demo_database.py `
  --database demo_quiz.db `
  --admin-password "choose-a-demo-admin-password" `
  --teacher-password "choose-a-demo-teacher-password" `
  --student-password "choose-a-demo-student-password"

.\scripts\start_demo.ps1
```

Use the `admin`, `teacher`, and `student` usernames with the passwords supplied at seed time. The isolated demo contains academic records, question banks, published examinations, attempts/responses, feedback, outcome mappings, and internal Admin-only quality records.

Do not use a shared production database for demonstrations. Passwords are hashed and are not displayed by the application after initialization.

### Active local review demonstration

For an explicitly authorized reset of the active local `quiz.db`, use `scripts/seed_demo_data.py`. It requires a verified backup, a deliberate confirmation phrase, an optional dry run, and writes generated credentials only to the Git-ignored `demo_credentials.local.txt` file. See [DEMO_DATA_GUIDE.md](DEMO_DATA_GUIDE.md) and [REVIEW_DEMONSTRATION_GUIDE.md](REVIEW_DEMONSTRATION_GUIDE.md) for the current dataset, removal procedure, and review workflow.

---

## Verification & Testing

The repository includes a comprehensive automated test suite in the `tests/` directory:

| Test Module | Coverage Area | Key Verification |
|---|---|---|
| `test_auth.py` | Authentication & RBAC | Registration, duplicate checks, password hashing, session control |
| `test_quizzes.py` | Quiz CRUD Operations | Quiz creation, publishing, update, cascading question relations |
| `test_grading.py` | Grading Engine | Deterministic score calculation, whitespace/case canonicalization |
| `test_security.py` | Access Guards | Role redirection, exam answer concealment, private attempt isolation |
| `test_performance.py` | Performance Telemetry | Benchmark latency profile, execution metrics, atomic transactions |
| `test_teacher_portal.py` | Teacher Portal & Grading | Teacher RBAC, field fixes, ownership isolation, manual evaluation |
| `test_question_banks_and_types.py` | Banks & 8 Formats | Bank CSV import/export, all 8 formats, partial credit, upload security |
| `test_delivery_security_certificates.py` | Multi-Tenant & Security | College isolation, link/guest mode, certificates, REST API, CSRF |
| `test_smart_import.py` | Smart Question Import | Digital/scanned PDF and image import paths, parsing, answer-key and marks detection, review/commit, cleanup, duplicate-safe validation, authorization, and tenant isolation |
| `test_review34_enhancements.py` | Review evidence controls | Append-only risk/issue history, scoped reports, and role-safe quality data |
| `test_academic_analytics.py` | Academic analytics | Filter validation and role-scoped reporting |

---

## Documentation Links

- [Documentation index](docs/README.md) - Available application and academic deliverables, plus documented evidence gaps.
- [College Review 3 & 4 evidence pack](docs/college_review/README.md) - Traceability, roles, TQM review material, test cases, and verification boundaries.
- [Test report](TEST_REPORT.md) - Actual local verification commands and outcomes.

- [User Manual](docs/USER_MANUAL.md) — Step-by-step numbered guide for learners and administrators.
- [Software Requirements Specification](docs/SRS.md) — Product requirements, functional scope, and acceptance criteria.
- [System Architecture Specification](docs/SYSTEM_ARCHITECTURE.md) — Modular architecture, database schemas, and workflows.

---

## Known Limitations

- QuizMaster is not deployed or hosted by this repository. Local operators are
  responsible for secrets, backups, access control, and dependency updates.
- Image and scanned-PDF imports require a locally installed Tesseract runtime;
  complex layouts, tables, equations, and handwriting still require teacher
  review before saving.
- The tracked review evidence includes a workbook preview, not completed
  editable Excel workbooks; the export-runtime limitation is recorded in the
  verification documentation.
- No authenticated product screenshot set is tracked. Any public screenshots
  should use synthetic data and exclude answer keys and user records.

---

## Project records and license

Recovery and verification records are available in `AGENTS.md`, `IMPLEMENTATION_PLAN.md`, `PROGRESS.md`, `BUG_REPORT.md`, and `TEST_REPORT.md`.

No license file has been selected for this workspace yet. Choose and add a license before publishing if you intend to grant reuse rights.
