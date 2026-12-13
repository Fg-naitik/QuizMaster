"""
Database layer for QuizMaster — Online Quiz System

Features:
- SQLite3 connection with WAL mode for low latency
- Foreign keys enforcement
- Migration-safe schema initialization
- Automated default seeding (admin, demo student, sample quizzes)
- Indexed tables for high-performance query execution
"""

import sqlite3
import os
import secrets
from datetime import datetime
from werkzeug.security import generate_password_hash
from config import DATABASE_PATH, SUBMISSION_LATENCY_TARGET_MS, GRADING_ACCURACY_TARGET_PCT


def get_db_connection(db_path=None):
    """
    Returns a configured SQLite connection.
    Enables WAL mode and foreign key enforcement for high performance and integrity.
    Respects Flask current_app.config['DATABASE_PATH'] when running inside an app context.
    """
    if db_path:
        target_path = db_path
    else:
        try:
            from flask import current_app, has_app_context
            if has_app_context() and current_app.config.get("DATABASE_PATH"):
                target_path = current_app.config["DATABASE_PATH"]
            else:
                target_path = DATABASE_PATH
        except Exception:
            target_path = DATABASE_PATH

    conn = sqlite3.connect(target_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def _safe_add_column(cursor, table, column_def):
    """Helper to safely add columns to existing tables during migrations."""
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column_def}")
    except sqlite3.OperationalError:
        # Column already exists
        pass


def _bootstrap_password(variable_name):
    """Hashes an operator-supplied bootstrap password without shipping one in source."""
    password = os.environ.get(variable_name)
    if not password:
        # Keep a fresh installation safe if an operator starts it before
        # configuring credentials. The random value is deliberately not
        # printed or persisted in plaintext, so it cannot be used as a
        # production default account.
        password = secrets.token_urlsafe(32)
    return generate_password_hash(password)


def init_database(db_path=None):
    """
    Initializes database tables, indexes, and initial reference data.
    Preserves existing records while ensuring new columns and tables exist.
    """
    target_path = db_path or DATABASE_PATH
    os.makedirs(os.path.dirname(os.path.abspath(target_path)), exist_ok=True)
    conn = get_db_connection(target_path)
    cursor = conn.cursor()

    # =========================================================================
    # 0. Institutional configuration and academic hierarchy.
    # ``colleges`` remains for backward-compatible ownership scoping only; the
    # application does not provision institutions, plans, or billing records.
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS colleges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            code TEXT NOT NULL UNIQUE,
            domain TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            plan_id INTEGER,
            contact_email TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    _safe_add_column(cursor, "colleges", "plan_id INTEGER")
    _safe_add_column(cursor, "colleges", "certificate_title TEXT DEFAULT 'Certificate of Achievement'")
    _safe_add_column(cursor, "colleges", "certificate_subtitle TEXT DEFAULT 'Awarded for Excellence in Academic Assessment'")
    _safe_add_column(cursor, "colleges", "certificate_signatory TEXT DEFAULT 'Director of Academic Affairs'")
    _safe_add_column(cursor, "colleges", "brand_color TEXT DEFAULT '#4f46e5'")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS departments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            code TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS courses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            department_id INTEGER,
            name TEXT NOT NULL,
            code TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE SET NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS academic_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            is_current INTEGER NOT NULL DEFAULT 1,
            start_date TEXT,
            end_date TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS classes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            course_id INTEGER,
            session_id INTEGER,
            name TEXT NOT NULL,
            section TEXT NOT NULL DEFAULT 'A',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE SET NULL,
            FOREIGN KEY (session_id) REFERENCES academic_sessions(id) ON DELETE SET NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS teacher_classes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            teacher_id INTEGER NOT NULL,
            class_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (teacher_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_enrollments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            class_id INTEGER NOT NULL,
            roll_number TEXT,
            enrolled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS question_banks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            created_by INTEGER NOT NULL,
            title TEXT NOT NULL,
            subject TEXT,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
        )
    """)
    _safe_add_column(cursor, "question_banks", "category TEXT DEFAULT 'General'")
    _safe_add_column(cursor, "question_banks", "is_shared INTEGER NOT NULL DEFAULT 0")
    _safe_add_column(cursor, "question_banks", "updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS question_bank_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bank_id INTEGER NOT NULL,
            college_id INTEGER NOT NULL,
            created_by INTEGER NOT NULL,
            question TEXT NOT NULL,
            question_type TEXT NOT NULL DEFAULT 'mcq',
            option_a TEXT DEFAULT '',
            option_b TEXT DEFAULT '',
            option_c TEXT DEFAULT '',
            option_d TEXT DEFAULT '',
            correct_answer TEXT DEFAULT '',
            accepted_answers TEXT,
            matching_pairs_json TEXT,
            explanation TEXT DEFAULT '',
            rubric TEXT DEFAULT '',
            marks REAL DEFAULT 1.0,
            negative_marks REAL DEFAULT 0.0,
            partial_credit INTEGER DEFAULT 1,
            case_sensitive INTEGER DEFAULT 0,
            topic TEXT DEFAULT '',
            category TEXT DEFAULT '',
            difficulty TEXT DEFAULT 'medium',
            media_path TEXT,
            media_type TEXT,
            embed_url TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (bank_id) REFERENCES question_banks(id) ON DELETE CASCADE,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS announcements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            author_id INTEGER NOT NULL,
            class_id INTEGER,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            is_urgent INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (author_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
        )
    """)

    # =========================================================================
    # 1. USERS TABLE
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'student',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    _safe_add_column(cursor, "users", "college_id INTEGER DEFAULT 1")
    _safe_add_column(cursor, "users", "full_name TEXT")
    _safe_add_column(cursor, "users", "department_id INTEGER")
    _safe_add_column(cursor, "users", "status TEXT NOT NULL DEFAULT 'active'")
    _safe_add_column(cursor, "users", "employee_id TEXT")

    # =========================================================================
    # 2. QUIZZES TABLE
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quizzes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            duration INTEGER NOT NULL DEFAULT 10,
            is_published INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    _safe_add_column(cursor, "quizzes", "is_published INTEGER NOT NULL DEFAULT 1")
    _safe_add_column(cursor, "quizzes", "updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
    _safe_add_column(cursor, "quizzes", "college_id INTEGER DEFAULT 1")
    _safe_add_column(cursor, "quizzes", "created_by INTEGER DEFAULT 1")
    _safe_add_column(cursor, "quizzes", "class_id INTEGER")
    _safe_add_column(cursor, "quizzes", "subject TEXT DEFAULT 'General'")
    _safe_add_column(cursor, "quizzes", "start_time TIMESTAMP")
    _safe_add_column(cursor, "quizzes", "end_time TIMESTAMP")
    _safe_add_column(cursor, "quizzes", "passing_marks REAL DEFAULT 40.0")
    _safe_add_column(cursor, "quizzes", "total_marks REAL DEFAULT 100.0")
    _safe_add_column(cursor, "quizzes", "negative_marking REAL DEFAULT 0.0")
    _safe_add_column(cursor, "quizzes", "shuffle_questions INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quizzes", "results_published INTEGER DEFAULT 1")
    _safe_add_column(cursor, "quizzes", "instructions TEXT")
    _safe_add_column(cursor, "quizzes", "randomize_answers INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quizzes", "question_count_limit INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quizzes", "max_attempts INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quizzes", "show_correct_answers INTEGER DEFAULT 1")
    _safe_add_column(cursor, "quizzes", "allow_bookmark INTEGER DEFAULT 1")
    _safe_add_column(cursor, "quizzes", "allow_resit INTEGER DEFAULT 1")
    _safe_add_column(cursor, "quizzes", "resit_only_if_failed INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quizzes", "access_mode TEXT DEFAULT 'registered'")
    _safe_add_column(cursor, "quizzes", "access_token TEXT")
    _safe_add_column(cursor, "quizzes", "access_password TEXT")
    _safe_add_column(cursor, "quizzes", "allow_guest INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quizzes", "allow_embed INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quizzes", "allowed_ips TEXT")
    _safe_add_column(cursor, "quizzes", "is_shared INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quizzes", "tab_switch_warning INTEGER DEFAULT 1")

    # =========================================================================
    # 3. QUESTIONS TABLE
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quiz_id INTEGER NOT NULL,
            question TEXT NOT NULL,
            option_a TEXT NOT NULL,
            option_b TEXT NOT NULL,
            option_c TEXT NOT NULL,
            option_d TEXT NOT NULL,
            correct_answer TEXT NOT NULL,
            explanation TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
        )
    """)
    _safe_add_column(cursor, "questions", "explanation TEXT")
    _safe_add_column(cursor, "questions", "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
    _safe_add_column(cursor, "questions", "question_type TEXT NOT NULL DEFAULT 'mcq'")
    _safe_add_column(cursor, "questions", "marks REAL DEFAULT 1.0")
    _safe_add_column(cursor, "questions", "negative_marks REAL DEFAULT 0.0")
    _safe_add_column(cursor, "questions", "topic TEXT")
    _safe_add_column(cursor, "questions", "difficulty TEXT DEFAULT 'medium'")
    _safe_add_column(cursor, "questions", "bank_id INTEGER")
    _safe_add_column(cursor, "questions", "source_bank_item_id INTEGER")
    _safe_add_column(cursor, "questions", "rubric TEXT")
    _safe_add_column(cursor, "questions", "accepted_answers TEXT")
    _safe_add_column(cursor, "questions", "matching_pairs_json TEXT")
    _safe_add_column(cursor, "questions", "media_path TEXT")
    _safe_add_column(cursor, "questions", "media_type TEXT")
    _safe_add_column(cursor, "questions", "embed_url TEXT")
    _safe_add_column(cursor, "questions", "partial_credit INTEGER DEFAULT 1")
    _safe_add_column(cursor, "questions", "case_sensitive INTEGER DEFAULT 0")

    # =========================================================================
    # 4. QUIZ ATTEMPTS TABLE
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quiz_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            quiz_id INTEGER NOT NULL,
            score INTEGER NOT NULL DEFAULT 0,
            total_questions INTEGER NOT NULL DEFAULT 0,
            percentage REAL NOT NULL DEFAULT 0.0,
            status TEXT NOT NULL DEFAULT 'in_progress',
            started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            submitted_at TIMESTAMP,
            duration_taken_seconds INTEGER DEFAULT 0,
            submission_latency_ms REAL DEFAULT 0.0,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
        )
    """)
    _safe_add_column(cursor, "quiz_attempts", "percentage REAL NOT NULL DEFAULT 0.0")
    _safe_add_column(cursor, "quiz_attempts", "status TEXT NOT NULL DEFAULT 'in_progress'")
    _safe_add_column(cursor, "quiz_attempts", "started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
    _safe_add_column(cursor, "quiz_attempts", "duration_taken_seconds INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quiz_attempts", "submission_latency_ms REAL DEFAULT 0.0")
    _safe_add_column(cursor, "quiz_attempts", "college_id INTEGER DEFAULT 1")
    _safe_add_column(cursor, "quiz_attempts", "needs_manual_evaluation INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quiz_attempts", "evaluated_by INTEGER")
    _safe_add_column(cursor, "quiz_attempts", "evaluated_at TIMESTAMP")
    _safe_add_column(cursor, "quiz_attempts", "teacher_feedback TEXT")
    _safe_add_column(cursor, "quiz_attempts", "question_order_json TEXT")
    _safe_add_column(cursor, "quiz_attempts", "option_order_json TEXT")
    _safe_add_column(cursor, "quiz_attempts", "bookmarks_json TEXT")
    _safe_add_column(cursor, "quiz_attempts", "draft_answers_json TEXT")
    _safe_add_column(cursor, "quiz_attempts", "max_marks REAL DEFAULT 0.0")
    _safe_add_column(cursor, "quiz_attempts", "is_guest INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quiz_attempts", "guest_name TEXT")
    _safe_add_column(cursor, "quiz_attempts", "guest_email TEXT")
    _safe_add_column(cursor, "quiz_attempts", "ip_address TEXT")
    _safe_add_column(cursor, "quiz_attempts", "tab_switch_count INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quiz_attempts", "passed INTEGER DEFAULT 0")
    _safe_add_column(cursor, "quiz_attempts", "guest_token TEXT")

    # =========================================================================
    # 5. ANSWERS TABLE
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS answers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            attempt_id INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            selected_answer TEXT,
            is_correct INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE CASCADE,
            FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
        )
    """)
    _safe_add_column(cursor, "answers", "descriptive_answer TEXT")
    _safe_add_column(cursor, "answers", "awarded_marks REAL DEFAULT 0.0")
    _safe_add_column(cursor, "answers", "feedback TEXT")
    _safe_add_column(cursor, "answers", "response_json TEXT")
    _safe_add_column(cursor, "answers", "uploaded_file_path TEXT")
    _safe_add_column(cursor, "answers", "uploaded_file_name TEXT")
    _safe_add_column(cursor, "answers", "max_marks REAL DEFAULT 1.0")

    # =========================================================================
    # 6. AUDIT LOGS TABLE
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            action TEXT NOT NULL,
            entity_type TEXT,
            entity_id INTEGER,
            details TEXT,
            ip_address TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # =========================================================================
    # 7. DEFECT LOGS TABLE (TQM Quality Checksheet)
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS defect_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            defect_code TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            severity TEXT NOT NULL,
            occurrence_count INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'Open',
            root_cause TEXT,
            corrective_action TEXT,
            preventive_action TEXT,
            assigned_to TEXT,
            record_origin TEXT NOT NULL DEFAULT 'observed',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at TIMESTAMP
        )
    """)
    _safe_add_column(cursor, "defect_logs", "preventive_action TEXT")
    _safe_add_column(cursor, "defect_logs", "assigned_to TEXT")
    _safe_add_column(cursor, "defect_logs", "record_origin TEXT NOT NULL DEFAULT 'observed'")

    # =========================================================================
    # 8. QUALITY METRICS TABLE
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quality_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            metric_name TEXT NOT NULL,
            metric_value REAL NOT NULL,
            target_value REAL NOT NULL,
            unit TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PASS',
            measured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            notes TEXT
        )
    """)

    # Admin-only operational quality records. These are deliberately separate
    # from examination data and carry no student answers or answer keys.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quality_risks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            risk_code TEXT NOT NULL UNIQUE,
            module TEXT NOT NULL,
            process TEXT NOT NULL,
            potential_failure TEXT NOT NULL,
            potential_effect TEXT,
            potential_cause TEXT,
            existing_controls TEXT,
            severity INTEGER NOT NULL CHECK(severity BETWEEN 1 AND 10),
            occurrence INTEGER NOT NULL CHECK(occurrence BETWEEN 1 AND 10),
            detection INTEGER NOT NULL CHECK(detection BETWEEN 1 AND 10),
            responsible_person TEXT,
            recommended_action TEXT,
            target_date TEXT,
            status TEXT NOT NULL DEFAULT 'Proposed',
            review_date TEXT,
            residual_severity INTEGER CHECK(residual_severity BETWEEN 1 AND 10),
            residual_occurrence INTEGER CHECK(residual_occurrence BETWEEN 1 AND 10),
            residual_detection INTEGER CHECK(residual_detection BETWEEN 1 AND 10),
            record_origin TEXT NOT NULL DEFAULT 'observed',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Reassessments are append-only evidence of a risk review.  The current
    # residual values on ``quality_risks`` are a convenient register summary;
    # this history is the authoritative record of why they changed.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS risk_reassessments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            risk_id INTEGER NOT NULL,
            severity INTEGER NOT NULL CHECK(severity BETWEEN 1 AND 10),
            occurrence INTEGER NOT NULL CHECK(occurrence BETWEEN 1 AND 10),
            detection INTEGER NOT NULL CHECK(detection BETWEEN 1 AND 10),
            corrective_action TEXT NOT NULL,
            evidence_notes TEXT,
            verification_notes TEXT NOT NULL,
            reviewed_by TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (risk_id) REFERENCES quality_risks(id) ON DELETE CASCADE
        )
    """)

    # Issue history keeps operational status transitions reviewable without
    # exposing the internal record to Teachers or Students.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quality_issue_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            issue_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            action_note TEXT,
            changed_by TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (issue_id) REFERENCES defect_logs(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS continuous_improvements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            identified_problem TEXT NOT NULL,
            related_module TEXT,
            baseline_measurement TEXT,
            objective TEXT,
            planned_action TEXT,
            responsible_person TEXT,
            stage TEXT NOT NULL DEFAULT 'Plan' CHECK(stage IN ('Plan', 'Do', 'Check', 'Act')),
            implementation_status TEXT NOT NULL DEFAULT 'Open',
            verification_method TEXT,
            measured_outcome TEXT,
            follow_up_action TEXT,
            review_date TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # =========================================================================
    # 9. ASSIGNMENTS, COLLABORATION, CERTIFICATES, SECURITY & INTEGRATIONS
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quiz_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            quiz_id INTEGER NOT NULL,
            class_id INTEGER,
            student_id INTEGER,
            assigned_by INTEGER NOT NULL,
            due_date TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
            FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (assigned_by) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quiz_collaborators (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            quiz_id INTEGER NOT NULL,
            teacher_id INTEGER NOT NULL,
            permission TEXT NOT NULL DEFAULT 'edit',
            added_by INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(quiz_id, teacher_id),
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
            FOREIGN KEY (teacher_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (added_by) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS certificates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            certificate_code TEXT NOT NULL UNIQUE,
            college_id INTEGER NOT NULL,
            quiz_id INTEGER NOT NULL,
            attempt_id INTEGER NOT NULL UNIQUE,
            user_id INTEGER NOT NULL,
            recipient_name TEXT NOT NULL,
            quiz_title TEXT NOT NULL,
            score REAL NOT NULL,
            max_marks REAL NOT NULL,
            percentage REAL NOT NULL,
            issued_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            revoked INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
            FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS exam_integrity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            attempt_id INTEGER NOT NULL,
            quiz_id INTEGER NOT NULL,
            user_id INTEGER,
            event_type TEXT NOT NULL,
            details TEXT,
            ip_address TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE CASCADE,
            FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS api_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            token_prefix TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_used_at TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS webhooks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            created_by INTEGER NOT NULL,
            name TEXT NOT NULL,
            target_url TEXT NOT NULL,
            event_type TEXT NOT NULL DEFAULT 'attempt.submitted',
            secret TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            last_status TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notification_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            recipient_email TEXT NOT NULL,
            subject TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE
        )
    """)

    # =========================================================================
    # 11. PORTAL ENGAGEMENT, FEEDBACK, OUTCOMES & INTERNAL QUALITY MAPPING
    # =========================================================================
    # These records support the existing three portals only.  They are scoped
    # to the active institution and deliberately contain no answer keys.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'general',
            link_url TEXT,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS exam_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            attempt_id INTEGER NOT NULL UNIQUE,
            quiz_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
            comments TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'New',
            staff_response TEXT,
            responded_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE CASCADE,
            FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (responded_by) REFERENCES users(id) ON DELETE SET NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS question_issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            quiz_id INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            details TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Open',
            resolution TEXT,
            resolved_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
            FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (resolved_by) REFERENCES users(id) ON DELETE SET NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS course_outcomes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            created_by INTEGER NOT NULL,
            subject TEXT NOT NULL,
            outcome_code TEXT NOT NULL,
            description TEXT NOT NULL,
            target_percentage REAL NOT NULL DEFAULT 60.0 CHECK(target_percentage BETWEEN 0 AND 100),
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (college_id, outcome_code),
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS question_outcome_mappings (
            question_id INTEGER NOT NULL,
            outcome_id INTEGER NOT NULL,
            PRIMARY KEY (question_id, outcome_id),
            FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE,
            FOREIGN KEY (outcome_id) REFERENCES course_outcomes(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quality_stakeholders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            stakeholder_group TEXT NOT NULL,
            needs TEXT NOT NULL,
            influence TEXT NOT NULL DEFAULT 'Medium',
            engagement_plan TEXT,
            status TEXT NOT NULL DEFAULT 'Active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS quality_requirements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            stakeholder_id INTEGER,
            requirement_code TEXT NOT NULL,
            requirement_text TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 3 CHECK(priority BETWEEN 1 AND 5),
            technical_response TEXT,
            status TEXT NOT NULL DEFAULT 'Planned',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (college_id, requirement_code),
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (stakeholder_id) REFERENCES quality_stakeholders(id) ON DELETE SET NULL
        )
    """)

    # =========================================================================
    # 12. SMART QUESTION IMPORT (private source files + teacher review queue)
    # =========================================================================
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS smart_imports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            college_id INTEGER NOT NULL,
            teacher_id INTEGER NOT NULL,
            original_filename TEXT NOT NULL,
            source_type TEXT NOT NULL,
            source_files_json TEXT,
            extraction_config_json TEXT,
            status TEXT NOT NULL DEFAULT 'processing',
            detected_count INTEGER NOT NULL DEFAULT 0,
            imported_count INTEGER NOT NULL DEFAULT 0,
            destination_type TEXT,
            destination_id INTEGER,
            error_summary TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE CASCADE,
            FOREIGN KEY (teacher_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS smart_import_questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            import_id INTEGER NOT NULL,
            position INTEGER NOT NULL,
            source_ref TEXT,
            raw_text TEXT,
            question_text TEXT NOT NULL,
            question_type TEXT NOT NULL DEFAULT 'short_answer',
            option_a TEXT DEFAULT '',
            option_b TEXT DEFAULT '',
            option_c TEXT DEFAULT '',
            option_d TEXT DEFAULT '',
            correct_answer TEXT DEFAULT '',
            accepted_answers TEXT,
            matching_pairs_json TEXT,
            explanation TEXT DEFAULT '',
            rubric TEXT DEFAULT '',
            marks REAL DEFAULT 1.0,
            negative_marks REAL DEFAULT 0.0,
            partial_credit INTEGER DEFAULT 1,
            case_sensitive INTEGER DEFAULT 0,
            topic TEXT DEFAULT '',
            category TEXT DEFAULT '',
            difficulty TEXT DEFAULT 'medium',
            selected INTEGER NOT NULL DEFAULT 1,
            warnings_json TEXT,
            duplicate_status TEXT DEFAULT '',
            ocr_confidence REAL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (import_id) REFERENCES smart_imports(id) ON DELETE CASCADE
        )
    """)

    # Demonstration seeding needs an auditable, reusable marker without
    # altering real academic records or introducing tenant/billing concepts.
    # The seeder stores only run metadata here; generated rows remain clearly
    # marked with its reserved demonstration identifiers.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS demo_seed_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_key TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('running', 'completed', 'failed', 'removed')),
            summary_json TEXT,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP
        )
    """)

    # =========================================================================
    # HIGH-PERFORMANCE INDEXES (Multi-Tenant & Latency Optimized)
    # =========================================================================
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_questions_quiz ON questions(quiz_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_attempts_user ON quiz_attempts(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_attempts_quiz ON quiz_attempts(quiz_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_attempts_status ON quiz_attempts(status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_answers_attempt ON answers(attempt_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_logs(action)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_defects_category ON defect_logs(category)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_college ON users(college_id)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_employee_id_unique ON users(employee_id) WHERE employee_id IS NOT NULL")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quizzes_college ON quizzes(college_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quizzes_class ON quizzes(class_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_classes_college ON classes(college_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_teacher_classes_teacher ON teacher_classes(teacher_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_student_enrollments_student ON student_enrollments(student_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_announcements_college ON announcements(college_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_qbank_items_bank ON question_bank_items(bank_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quiz_assignments_quiz ON quiz_assignments(quiz_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quiz_assignments_class ON quiz_assignments(class_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quiz_assignments_student ON quiz_assignments(student_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_certificates_code ON certificates(certificate_code)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_certificates_user ON certificates(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_integrity_attempt ON exam_integrity_logs(attempt_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quizzes_access_token ON quizzes(access_token)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_smart_imports_teacher ON smart_imports(teacher_id, college_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_smart_import_questions_import ON smart_import_questions(import_id, position)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_notifications_user ON user_notifications(user_id, is_read, created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_exam_feedback_quiz ON exam_feedback(quiz_id, created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_question_issues_quiz ON question_issues(quiz_id, status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_course_outcomes_creator ON course_outcomes(created_by, college_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quality_stakeholders_college ON quality_stakeholders(college_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quality_requirements_college ON quality_requirements(college_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_risk_reassessments_risk ON risk_reassessments(risk_id, created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_quality_issue_history_issue ON quality_issue_history(issue_id, created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_demo_seed_runs_status ON demo_seed_runs(status, created_at)")

    # =========================================================================
    # SEED DEFAULT INSTITUTION & THREE PORTAL ROLES
    # =========================================================================
    # Default institution record. It supports ownership scoping and branding,
    # not multi-institution administration.
    cursor.execute("""
        INSERT OR IGNORE INTO colleges (id, name, code, domain, status, contact_email)
        VALUES (1, 'Apex Institute of Technology', 'AIT', 'apex.edu', 'active', 'contact@apex.edu')
    """)

    # Bootstrap users for the three portals. Passwords are supplied through
    # environment variables; this project never ships a usable default.
    # IDs 1-3 remain stable for existing records and isolated test fixtures.
    admin_pw = _bootstrap_password("ADMIN_PASSWORD")
    student_pw = _bootstrap_password("STUDENT_PASSWORD")
    teacher_pw = _bootstrap_password("TEACHER_PASSWORD")
    # Administrator (id=1)
    admin_username = os.environ.get("ADMIN_USERNAME", "admin")
    admin_email = os.environ.get("ADMIN_EMAIL", "admin@quizmaster.local")
    cursor.execute("""
        INSERT OR IGNORE INTO users (id, username, email, password, role, college_id, full_name)
        VALUES (1, ?, ?, ?, ?, 1, ?)
    """, (admin_username, admin_email, admin_pw, "admin", "Campus Administrator"))

    # Student (id=2)
    student_username = os.environ.get("STUDENT_USERNAME", "student")
    student_email = os.environ.get("STUDENT_EMAIL", "student@quizmaster.local")
    cursor.execute("""
        INSERT OR IGNORE INTO users (id, username, email, password, role, college_id, full_name)
        VALUES (2, ?, ?, ?, ?, 1, ?)
    """, (student_username, student_email, student_pw, "student", "Alex Student"))

    # Teacher (id=3)
    teacher_username = os.environ.get("TEACHER_USERNAME", "teacher")
    teacher_email = os.environ.get("TEACHER_EMAIL", "teacher@quizmaster.local")
    cursor.execute("""
        INSERT OR IGNORE INTO users (id, username, email, password, role, college_id, full_name)
        VALUES (3, ?, ?, ?, ?, 1, ?)
    """, (teacher_username, teacher_email, teacher_pw, "teacher", "Dr. Elena Vance"))

    # Default Department, Course, Academic Session, and Classes
    cursor.execute("""
        INSERT OR IGNORE INTO departments (id, college_id, name, code)
        VALUES (1, 1, 'Computer Science & Engineering', 'CSE')
    """)

    cursor.execute("""
        INSERT OR IGNORE INTO courses (id, college_id, department_id, name, code)
        VALUES (1, 1, 1, 'B.Tech Computer Science', 'BT-CSE')
    """)

    cursor.execute("""
        INSERT OR IGNORE INTO academic_sessions (id, college_id, name, is_current)
        VALUES (1, 1, 'Academic Session 2026–27', 1)
    """)

    cursor.execute("""
        INSERT OR IGNORE INTO classes (id, college_id, course_id, session_id, name, section)
        VALUES (1, 1, 1, 1, 'CSE Year 3', 'A')
    """)

    cursor.execute("""
        INSERT OR IGNORE INTO classes (id, college_id, course_id, session_id, name, section)
        VALUES (2, 1, 1, 1, 'CSE Year 3', 'B')
    """)

    # Get teacher user ID and student user ID
    teacher_row = cursor.execute("SELECT id FROM users WHERE username = ?", (teacher_username,)).fetchone()
    student_row = cursor.execute("SELECT id FROM users WHERE username = ?", (student_username,)).fetchone()

    if teacher_row:
        t_id = teacher_row["id"]
        # Assign teacher to classes
        cursor.execute("""
            INSERT OR IGNORE INTO teacher_classes (id, college_id, teacher_id, class_id, subject)
            VALUES (1, 1, ?, 1, 'Web Architecture')
        """, (t_id,))
        cursor.execute("""
            INSERT OR IGNORE INTO teacher_classes (id, college_id, teacher_id, class_id, subject)
            VALUES (2, 1, ?, 2, 'Database Systems')
        """, (t_id,))

        # Teacher Question Bank
        cursor.execute("""
            INSERT OR IGNORE INTO question_banks (id, college_id, created_by, title, subject, description)
            VALUES (1, 1, ?, 'Core Computer Science Bank', 'Web Architecture', 'Curated question pool for semester exams')
        """, (t_id,))

        # Teacher Announcement
        cursor.execute("""
            INSERT OR IGNORE INTO announcements (id, college_id, author_id, class_id, title, content, is_urgent)
            VALUES (1, 1, ?, 1, 'Upcoming Midterm Assessment Scheduled', 'Please review the Web Architecture syllabus. Practice quizzes are available in your portal.', 1)
        """, (t_id,))

    if student_row:
        s_id = student_row["id"]
        # Enroll student in Class 1
        cursor.execute("""
            INSERT OR IGNORE INTO student_enrollments (id, college_id, student_id, class_id, roll_number)
            VALUES (1, 1, ?, 1, 'CS2026-001')
        """, (s_id,))

    # Reconcile the withdrawn SaaS roles without deleting user records. Legacy
    # platform and college administrators retain their accounts as Admin users.
    cursor.execute("UPDATE users SET role = 'admin' WHERE role IN ('super_admin', 'college_admin')")
    cursor.execute("UPDATE users SET college_id = 1 WHERE college_id IS NULL")
    cursor.execute("UPDATE quizzes SET college_id = 1 WHERE college_id IS NULL")
    cursor.execute("UPDATE quizzes SET class_id = 1 WHERE class_id IS NULL AND id = 1")
    cursor.execute("UPDATE quiz_attempts SET college_id = 1 WHERE college_id IS NULL")

    # The previous build used synthetic issue rows for demonstration charts.
    # Preserve them for traceability, but never treat them as observed events.
    cursor.execute("""
        UPDATE defect_logs SET record_origin = 'legacy_template'
        WHERE defect_code IN ('DEF-001', 'DEF-002', 'DEF-003', 'DEF-004', 'DEF-005', 'DEF-006', 'DEF-007')
    """)

    # Proposed templates are not incidents. They give an administrator a
    # practical starting point and must be assessed before being activated.
    cursor.executemany("""
        INSERT OR IGNORE INTO quality_risks (
            risk_code, module, process, potential_failure, potential_effect,
            potential_cause, existing_controls, severity, occurrence, detection,
            status, record_origin
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Proposed', 'proposed_template')
    """, [
        ('RISK-001', 'Authentication', 'Sign-in', 'Unauthorized account access', 'Account and assessment data exposure', 'Weak credentials or missing role checks', 'Password hashing and route authorization', 10, 3, 4),
        ('RISK-002', 'Question Management', 'Authoring', 'Incorrect or incomplete question', 'Invalid assessment or grading dispute', 'Insufficient review before publication', 'Teacher review and question validation', 8, 4, 5),
        ('RISK-003', 'Examination Scheduling', 'Availability window', 'Incorrect examination schedule', 'Students cannot take an assigned examination', 'Incorrect date or timezone entry', 'Server-side schedule validation', 7, 3, 4),
        ('RISK-004', 'Examination Timer', 'Time enforcement', 'Client timer differs from server deadline', 'Late or inconsistent submission handling', 'Reliance on client-side timing', 'Server-side deadline verification', 9, 3, 3),
        ('RISK-005', 'Answer Autosave', 'Response persistence', 'Saved response is lost', 'Student response data loss', 'Network interruption or write failure', 'Transactional save and retry feedback', 9, 4, 5),
        ('RISK-006', 'Submission', 'Finalization', 'Duplicate or failed submission', 'Duplicate records or incomplete assessment', 'Repeated request or interrupted connection', 'Attempt-state transaction controls', 10, 3, 3),
        ('RISK-007', 'Automatic Grading', 'Objective scoring', 'Incorrect score calculation', 'Incorrect published result', 'Question configuration or grading defect', 'Server-side validation and audit trail', 10, 2, 4),
        ('RISK-008', 'Manual Grading', 'Evaluation', 'Inconsistent marks awarded', 'Unfair result or appeal', 'Missing rubric or review', 'Teacher evaluation workflow', 8, 3, 6),
        ('RISK-009', 'Result Publication', 'Release', 'Result released too early', 'Answer and score confidentiality breach', 'Incorrect publication setting', 'Explicit publication control', 9, 3, 4),
        ('RISK-010', 'Database Operations', 'Persistence', 'Data integrity failure', 'Assessment data unavailable or inconsistent', 'Interrupted write or schema failure', 'Foreign keys, WAL, and backups', 10, 2, 5),
        ('RISK-011', 'Question Import', 'Source extraction', 'Imported question is inaccurate', 'Invalid assessment content', 'OCR or parser uncertainty', 'Teacher review before commit', 8, 4, 6),
        ('RISK-012', 'Reporting', 'Export', 'Unauthorized report data exposure', 'Privacy breach', 'Insufficient export authorization', 'Role and ownership checks', 10, 2, 4),
        ('RISK-013', 'Authorization', 'Role enforcement', 'Restricted route access', 'Administrative data exposure or tampering', 'Missing server-side authorization', 'Service and route authorization checks', 10, 2, 3)
    ])

    # =========================================================================
    # SEED SAMPLE QUIZZES AND QUESTIONS IF EMPTY
    # =========================================================================
    quiz_count = cursor.execute("SELECT COUNT(*) AS count FROM quizzes").fetchone()["count"]
    if quiz_count == 0:
        # Seed Quiz 1: Quality Engineering & Systems Management
        cursor.execute("""
            INSERT INTO quizzes (title, description, duration, is_published)
            VALUES (?, ?, ?, ?)
        """, (
            "Quality Engineering & Systems Management",
            "Explore continual improvement frameworks, Pareto analysis, cause-and-effect modeling, and system reliability concepts.",
            15,
            1
        ))
        quiz_id_1 = cursor.lastrowid

        tqm_questions = [
            (
                quiz_id_1,
                "Which Quality Guru introduced the 14 Points for Management and the PDCA Cycle?",
                "Joseph M. Juran",
                "W. Edwards Deming",
                "Philip B. Crosby",
                "Kaoru Ishikawa",
                "B",
                "W. Edwards Deming popularized the Deming Cycle (Plan-Do-Check-Act) and the 14 management points for transforming business effectiveness."
            ),
            (
                quiz_id_1,
                "In Pareto Analysis, what approximate percentage of effects typically comes from 20% of causes?",
                "50%",
                "70%",
                "80%",
                "95%",
                "C",
                "The Pareto Principle (80/20 rule) states that approximately 80% of consequences come from 20% of the causes."
            ),
            (
                quiz_id_1,
                "What is the formula used to calculate the Risk Priority Number (RPN) in FMEA?",
                "Severity + Occurrence + Detection",
                "Severity x Occurrence x Detection",
                "(Severity x Occurrence) / Detection",
                "Severity x (Occurrence + Detection)",
                "B",
                "RPN is the product of Severity (S), Occurrence (O), and Detection (D): RPN = S x O x D."
            ),
            (
                quiz_id_1,
                "In an Ishikawa (Cause-and-Effect / Fishbone) diagram for software, which category is standard?",
                "Plan, Do, Check, Act",
                "People, Process, Code/Software, Infrastructure",
                "Hardware, Software, Firmware, Middleware",
                "Strength, Weakness, Opportunity, Threat",
                "B",
                "Software cause-and-effect categories typically group causes under People, Process, Code/Software, and Infrastructure/Environment."
            ),
            (
                quiz_id_1,
                "What does Kaizen stand for in Japanese management philosophy?",
                "Breakthrough Innovation",
                "Continuous Improvement involving everyone",
                "Zero Defects standard",
                "Statistical Quality Control",
                "B",
                "Kaizen translates to 'change for better' or continuous, incremental improvement involving all employees."
            )
        ]

        cursor.executemany("""
            INSERT INTO questions (quiz_id, question, option_a, option_b, option_c, option_d, correct_answer, explanation)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, tqm_questions)

        # Seed Quiz 2: Python & Web Architecture Foundations
        cursor.execute("""
            INSERT INTO quizzes (title, description, duration, is_published)
            VALUES (?, ?, ?, ?)
        """, (
            "Python 3 & Web System Architecture",
            "Core principles of Flask web framework, SQLite transactions, HTTP protocols, and security.",
            10,
            1
        ))
        quiz_id_2 = cursor.lastrowid

        python_questions = [
            (
                quiz_id_2,
                "Why should password hashes (such as Werkzeug generate_password_hash) be used instead of plaintext?",
                "To reduce database storage requirements",
                "To prevent credential exposure in the event of a database compromise",
                "To speed up database lookup speeds",
                "To satisfy HTTP session constraints",
                "B",
                "Cryptographic hashing with unique salts protects user passwords even if the database storage is accessed by an attacker."
            ),
            (
                quiz_id_2,
                "Which SQLite feature ensures that a quiz submission either completely saves or completely rolls back?",
                "ACID Database Transactions (BEGIN / COMMIT / ROLLBACK)",
                "Row Factory mapping",
                "Auto-increment primary keys",
                "PRAGMA user_version",
                "A",
                "ACID transactions guarantee atomicity, consistency, isolation, and durability during multi-table writes."
            ),
            (
                quiz_id_2,
                "What is the primary technical method to minimize quiz submission latency in a web application?",
                "Sending 10 parallel HTTP requests from the browser",
                "Batch grading server-side with indexed lookups and single-transaction persistence",
                "Storing answers only in browser local storage",
                "Disabling database foreign keys permanently",
                "B",
                "Server-side batch scoring with database indexes and single-pass transaction persistence minimizes roundtrips and locks."
            ),
            (
                quiz_id_2,
                "Which HTTP method is required by web architecture standards for state-changing or destructive actions?",
                "GET",
                "HEAD",
                "POST / DELETE",
                "OPTIONS",
                "C",
                "State-changing actions must use POST (or DELETE) to avoid CSRF, browser pre-fetching, and cache pollution."
            )
        ]

        cursor.executemany("""
            INSERT INTO questions (quiz_id, question, option_a, option_b, option_c, option_d, correct_answer, explanation)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, python_questions)

    # =========================================================================
    # Deprecated legacy fixture block. New installations never create synthetic
    # issue incidents or quality measurements; dashboards use recorded data.
    # =========================================================================
    defect_count = cursor.execute("SELECT COUNT(*) AS count FROM defect_logs").fetchone()["count"]
    if False and defect_count == 0:  # retained only to preserve source-history context
        sample_defects = [
            (
                "DEF-001",
                "Latency / Timeout",
                "High submission latency during concurrent attempt finalize",
                "Submissions took over 800ms before SQLite index and WAL mode were introduced.",
                "High",
                14,
                "Resolved",
                "Missing index on questions(quiz_id) and default DELETE journal mode created disk I/O lock contention.",
                "Enabled SQLite WAL mode, added composite indexes on questions and quiz_attempts, batched score persistence.",
                "2026-10-06 11:30:00"
            ),
            (
                "DEF-002",
                "Grading Logic",
                "Whitespace or case discrepancy in answer verification",
                "User answer 'b' failed equality check against stored 'B'.",
                "Critical",
                9,
                "Resolved",
                "String comparison was case-sensitive without uppercase stripping.",
                "Normalized both selected_answer and correct_answer with .strip().upper() before comparison in grading_service.",
                "2026-10-07 14:15:00"
            ),
            (
                "DEF-003",
                "Duplicate Submission",
                "Double-clicking submit button created duplicate score entries",
                "Students clicking submit rapidly triggered parallel POST requests.",
                "High",
                7,
                "Resolved",
                "Absence of attempt status lock allowed duplicate evaluations.",
                "Enforced immediate status check ('in_progress') in transaction, transitioned status to 'completed', and added frontend submit-button disabling.",
                "2026-10-08 16:45:00"
            ),
            (
                "DEF-004",
                "UI / Usability",
                "Timer did not auto-submit when countdown reached zero",
                "Browser timer reached 00:00 but modal required manual click.",
                "Medium",
                5,
                "Resolved",
                "Timer countdown callback lacked programmatic form submission trigger.",
                "Implemented automatic form submission with timeout flag when timer hits 00:00, backed by server-side deadline verification.",
                "2026-10-09 10:20:00"
            ),
            (
                "DEF-005",
                "Authentication / RBAC",
                "Direct URL access to /admin routes permitted for logged-in students",
                "Students navigating directly to /admin/quizzes were not redirected.",
                "Critical",
                3,
                "Resolved",
                "Missing role verification decorator on administrative endpoints.",
                "Created @admin_required decorator enforcing session['role'] == 'admin' with flash warning and student dashboard redirection.",
                "2026-10-09 18:00:00"
            ),
            (
                "DEF-006",
                "Database Integrity",
                "Deleting quiz left orphaned question rows in SQLite",
                "Foreign key cascade was disabled in default SQLite connection settings.",
                "Medium",
                2,
                "Resolved",
                "SQLite requires explicit PRAGMA foreign_keys = ON per connection.",
                "Configured get_db_connection to automatically execute PRAGMA foreign_keys = ON on every connection.",
                "2026-10-10 09:30:00"
            ),
            (
                "DEF-007",
                "UI / Usability",
                "Option text truncation on mobile screen viewports",
                "Long option descriptions overflowed question card containers.",
                "Low",
                2,
                "Resolved",
                "Fixed width styling on question option labels.",
                "Refactored CSS to responsive flex-col and word-break layout with accessible touch target padding.",
                "2026-10-10 13:40:00"
            )
        ]

        cursor.executemany("""
            INSERT INTO defect_logs (
                defect_code, category, title, description, severity,
                occurrence_count, status, root_cause, corrective_action, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, sample_defects)

    # =========================================================================
    # Deprecated legacy measurement fixture block.
    # =========================================================================
    metric_count = cursor.execute("SELECT COUNT(*) AS count FROM quality_metrics").fetchone()["count"]
    if False and metric_count == 0:  # no fabricated operational metrics
        cursor.execute("""
            INSERT INTO quality_metrics (metric_name, metric_value, target_value, unit, status, notes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, ("Submission Latency (Server-Side)", 42.5, SUBMISSION_LATENCY_TARGET_MS, "ms", "PASS", "Measured on local SQLite WAL benchmark"))
        cursor.execute("""
            INSERT INTO quality_metrics (metric_name, metric_value, target_value, unit, status, notes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, ("Automatic Grading Accuracy", 100.0, GRADING_ACCURACY_TARGET_PCT, "%", "PASS", "Verified via automated test suite"))
        cursor.execute("""
            INSERT INTO quality_metrics (metric_name, metric_value, target_value, unit, status, notes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, ("Duplicate Submission Prevention Rate", 100.0, 100.0, "%", "PASS", "Enforced through atomic attempt status transitions"))

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_database()
    print("Database initialization and verification completed successfully!")
