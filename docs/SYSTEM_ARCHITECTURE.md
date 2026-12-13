# System Architecture & Technical Specification
## Online Quiz System (QuizMaster)

---

### 1. Architectural Overview

QuizMaster follows a classic three-tier web application architecture:
1. **Client Presentation Tier:** HTML5, CSS3, and modern Vanilla JavaScript rendered server-side via Jinja2 templates.
2. **Application & Routing Tier:** Python 3 with Flask web framework, organized into modular blueprints with role-based access control.
3. **Business Logic & Service Tier:** Encapsulated services for grading, attempt management, quiz lifecycle, and CSV export.
4. **Data Persistence Tier:** SQLite3 database operating in Write-Ahead Logging (WAL) mode with indexed tables and foreign key enforcement.

---

### 2. High-Level Architecture Diagram

```mermaid
graph TD
    subgraph ClientTier ["Client Layer (Web Browser)"]
        GuestUser["Guest Visitor"]
        StudentUser["Authenticated Learner"]
        AdminUser["Authenticated Administrator"]
    end

    subgraph PresentationTier ["Flask Application & Routing (app.py)"]
        AuthRoutes["Authentication Routes (routes/auth.py)"]
        StudentRoutes["Student & Quiz Routes (routes/student.py)"]
        AdminRoutes["Admin Routes (routes/admin.py)"]
        HelpRoutes["Help & About Routes (routes/help.py)"]
    end

    subgraph ServiceTier ["Business Logic & Services"]
        GradingService["Grading Service (services/grading_service.py)<br/>• Atomic Transaction<br/>• Normalization<br/>• Race Condition Lock"]
        QuizService["Quiz Service (services/quiz_service.py)<br/>• Quiz/Question CRUD<br/>• Answer Key Concealment<br/>• Audit Trails"]
        ReportingService["Reporting Service (services/reporting_service.py)<br/>• CSV Export<br/>• Performance Telemetry"]
    end

    subgraph DataTier ["Persistence Tier (SQLite3 WAL Mode)"]
        DB[("SQLite Database (quiz.db)")]
        UsersTable[("users")]
        QuizzesTable[("quizzes")]
        QuestionsTable[("questions")]
        AttemptsTable[("quiz_attempts")]
        AnswersTable[("answers")]
        AuditTable[("audit_logs")]
    end

    GuestUser -->|Browse Quizzes, Register, Sign In| PresentationTier
    StudentUser -->|Take Exams, View Results, History| PresentationTier
    AdminUser -->|Manage Quizzes, Questions, Audit| PresentationTier

    PresentationTier --> AuthRoutes
    PresentationTier --> StudentRoutes
    PresentationTier --> AdminRoutes
    PresentationTier --> HelpRoutes

    StudentRoutes --> QuizService
    StudentRoutes --> GradingService
    AdminRoutes --> QuizService
    AdminRoutes --> ReportingService

    GradingService -->|Atomic Write| DB
    QuizService -->|Indexed Queries| DB
    ReportingService -->|Query & Export| DB

    DB --- UsersTable
    DB --- QuizzesTable
    DB --- QuestionsTable
    DB --- AttemptsTable
    DB --- AnswersTable
    DB --- AuditTable
```

---

### 3. Database Schema & Entity Relationships

```mermaid
erDiagram
    users ||--o{ quiz_attempts : "takes"
    users ||--o{ audit_logs : "triggers"
    quizzes ||--o{ questions : "contains"
    quizzes ||--o{ quiz_attempts : "evaluated_by"
    quiz_attempts ||--o{ answers : "records"
    questions ||--o{ answers : "selected_for"

    users {
        int id PK
        string username UK
        string email UK
        string password
        string role
        timestamp created_at
    }

    quizzes {
        int id PK
        string title
        string description
        int duration
        int is_published
        timestamp created_at
        timestamp updated_at
    }

    questions {
        int id PK
        int quiz_id FK
        string question
        string option_a
        string option_b
        string option_c
        string option_d
        string correct_answer
        string explanation
        timestamp created_at
    }

    quiz_attempts {
        int id PK
        int user_id FK
        int quiz_id FK
        int score
        int total_questions
        real percentage
        string status
        timestamp started_at
        timestamp submitted_at
        int duration_taken_seconds
        real submission_latency_ms
    }

    answers {
        int id PK
        int attempt_id FK
        int question_id FK
        string selected_answer
        int is_correct
    }

    audit_logs {
        int id PK
        int user_id FK
        string username
        string action
        string entity_type
        int entity_id
        string details
        string ip_address
        timestamp created_at
    }
```

---

### 4. Key Workflows & Sequence Diagrams

#### 4.1 Assessment Taking & Auto-Grading Flow

```mermaid
sequenceDiagram
    autonumber
    actor Learner as Learner (Browser)
    participant StudentRoute as routes/student.py
    participant QuizService as services/quiz_service.py
    participant GradingService as services/grading_service.py
    participant DB as SQLite (quiz.db)

    Learner->>StudentRoute: POST /quizzes/{id}/start
    StudentRoute->>QuizService: start_quiz_attempt(user_id, quiz_id)
    QuizService->>DB: INSERT INTO quiz_attempts (status='in_progress')
    DB-->>QuizService: attempt_id
    QuizService-->>StudentRoute: (attempt_id, is_new, quiz)
    StudentRoute-->>Learner: Redirect /attempts/{attempt_id}/take

    Learner->>StudentRoute: GET /attempts/{attempt_id}/take
    StudentRoute->>QuizService: get_questions_for_student(quiz_id)
    Note over QuizService,DB: Correct answer keys & explanations omitted
    QuizService-->>StudentRoute: Question list
    StudentRoute-->>Learner: Render exam view with timer & jump palette

    Learner->>StudentRoute: POST /attempts/{attempt_id}/submit (selected answers)
    StudentRoute->>GradingService: grade_attempt(attempt_id, answers, user_id)
    activate GradingService
    GradingService->>DB: BEGIN IMMEDIATE TRANSACTION
    GradingService->>DB: SELECT status FROM quiz_attempts WHERE id=?
    Note over GradingService: Enforce attempt lock: reject if already completed
    GradingService->>DB: SELECT id, correct_answer FROM questions WHERE quiz_id=?
    Note over GradingService: Canonicalize comparison (.strip().upper())
    GradingService->>DB: INSERT INTO answers (batch records)
    GradingService->>DB: UPDATE quiz_attempts SET score, percentage, status='completed'
    GradingService->>DB: COMMIT TRANSACTION
    deactivate GradingService
    GradingService-->>StudentRoute: Result summary
    StudentRoute-->>Learner: Render result card with full review & explanations
```

---

### 5. Security & Reliability Architecture

1. **Password Security:**
   - Password inputs are securely hashed using PBKDF2:SHA256 with per-user salt via Werkzeug.
   - Plaintext passwords are never stored or logged.

2. **Session Hardening:**
   - Client session cookies are signed with server-side `SECRET_KEY`.
   - `SESSION_COOKIE_HTTPONLY = True` mitigates XSS cookie theft.
   - `SESSION_COOKIE_SAMESITE = 'Lax'` prevents cross-site request forgery in standard navigation.

3. **Database Concurrency & Integrity:**
   - `PRAGMA journal_mode = WAL` enables Write-Ahead Logging so readers never block writers and writers never block readers.
   - `PRAGMA foreign_keys = ON` enforces relational integrity on all SQLite connections.
   - Database operations use parameterized queries (`?`) to prevent SQL injection.

4. **Exam Integrity (Poka-Yoke):**
   - Correct answers are stripped from the dataset when rendering questions for learners.
   - Attempt status transitions to `completed` inside an atomic transaction, preventing double submission race conditions.
