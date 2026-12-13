"""Reset and seed QuizMaster's active local demonstration database safely.

This utility is deliberately opt-in for a destructive reset.  It preserves
administrator credentials and the internal Quality & Reliability records while
replacing only academic demonstration data with a reproducible fictional set.
Passwords are generated locally, hashed with Werkzeug, and written only to a
Git-ignored local credentials file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import secrets
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from werkzeug.security import generate_password_hash

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from database import get_db_connection, init_database
from services.grading_service import grade_attempt
from services.question_types import normalize_question_payload


DEMO_PREFIX = "[DEMO]"
RUN_KEY = "review-demo-2026-v1"
CONFIRMATION = "RESET_ACADEMIC_DEMO_DATA"
REMOVAL_CONFIRMATION = "REMOVE_DEMO_DATA"
QUALITY_TABLES = (
    "quality_risks",
    "quality_metrics",
    "defect_logs",
    "continuous_improvements",
    "quality_stakeholders",
    "quality_requirements",
)

DEPARTMENTS = (
    ("Computer Science and Engineering - AI & ML", "DEMO-CSE-AIML", "B.Tech AI & Machine Learning", "DEMO-BTECH-AIML"),
    ("Computer Science and Engineering", "DEMO-CSE", "B.Tech Computer Science and Engineering", "DEMO-BTECH-CSE"),
    ("Information Technology", "DEMO-IT", "B.Tech Information Technology", "DEMO-BTECH-IT"),
    ("Electronics and Communication Engineering", "DEMO-ECE", "B.Tech Electronics and Communication Engineering", "DEMO-BTECH-ECE"),
)

TEACHERS = (
    ("Dr. Nandita Rao", "Artificial Intelligence"),
    ("Prof. Arjun Menon", "Machine Learning"),
    ("Dr. Kavya Iyer", "Data Structures"),
    ("Prof. Rohan Desai", "Operating Systems"),
    ("Dr. Meera Kulkarni", "Database Systems"),
    ("Prof. Vikram Shah", "Computer Networks"),
    ("Dr. Priya Nair", "Software Engineering"),
    ("Prof. Aditya Bose", "Cloud Computing"),
    ("Dr. Leela Krishnan", "Cybersecurity"),
    ("Prof. Suresh Iqbal", "Digital Electronics"),
    ("Dr. Anika Thomas", "Computer Organization"),
    ("Prof. Dev Malhotra", "Engineering Mathematics"),
)

# Each fact is original instructional content: (concept, concise definition).
SUBJECTS = (
    ("OS", "Operating Systems", "DEMO-CSE", ("Processes", "Memory management", "Scheduling"), (
        ("Process", "a program that is currently being executed by the operating system"),
        ("Virtual memory", "a technique that extends apparent memory by using secondary storage"),
        ("Round-robin scheduling", "a scheduling method that gives each ready task a fixed time slice"),
        ("Semaphore", "a synchronization primitive used to coordinate concurrent access"),
    )),
    ("ML", "Machine Learning", "DEMO-CSE-AIML", ("Model evaluation", "Features", "Generalization"), (
        ("Supervised learning", "learning a mapping from labelled examples to target values"),
        ("Overfitting", "fitting training examples so closely that new-data performance declines"),
        ("Feature vector", "an ordered collection of measurable input attributes for one observation"),
        ("Cross-validation", "evaluating a model across multiple train-and-validation partitions"),
    )),
    ("DL", "Deep Learning", "DEMO-CSE-AIML", ("Neural networks", "Regularization", "Convolutions"), (
        ("Backpropagation", "computing gradients by propagating prediction error through network layers"),
        ("Activation function", "a non-linear transformation applied to a neural-network unit"),
        ("Convolutional layer", "a layer that applies shared local filters to structured input"),
        ("Dropout", "a regularization method that temporarily omits selected units during training"),
    )),
    ("AI", "Artificial Intelligence", "DEMO-CSE-AIML", ("Search", "Agents", "Knowledge representation"), (
        ("Heuristic", "a problem-specific estimate used to guide search toward promising states"),
        ("Intelligent agent", "a system that perceives an environment and acts toward defined goals"),
        ("State space", "the set of possible configurations reachable in a problem"),
        ("Inference", "deriving new conclusions from represented knowledge and rules"),
    )),
    ("DSA", "Data Structures and Algorithms", "DEMO-CSE", ("Linear structures", "Trees", "Graph algorithms"), (
        ("Stack", "a linear structure that removes the most recently inserted item first"),
        ("Queue", "a linear structure that removes the earliest inserted item first"),
        ("Hash table", "a structure that maps keys to locations using a hash function"),
        ("Breadth-first search", "a graph traversal that explores all neighbouring vertices before deeper ones"),
    )),
    ("DBMS", "Database Management Systems", "DEMO-CSE", ("Relational design", "Transactions", "Query processing"), (
        ("Normalization", "organizing relations to reduce unnecessary duplication and update anomalies"),
        ("Primary key", "an attribute or attribute set that uniquely identifies each relation row"),
        ("Transaction", "a logical sequence of database operations treated as one unit of work"),
        ("Index", "an auxiliary access structure that speeds selected data retrieval operations"),
    )),
    ("CN", "Computer Networks", "DEMO-CSE", ("Protocols", "Transport", "Addressing"), (
        ("IP address", "a network-layer identifier used to route packets between hosts"),
        ("Router", "a network device that forwards packets between separate networks"),
        ("Transmission Control Protocol", "a reliable transport protocol that delivers an ordered byte stream"),
        ("Domain Name System", "a distributed service that maps human-readable names to network addresses"),
    )),
    ("TOC", "Theory of Computation", "DEMO-CSE", ("Automata", "Formal languages", "Computability"), (
        ("Finite automaton", "a computational model with finite states and transition rules"),
        ("Context-free grammar", "a grammar whose productions replace a single non-terminal symbol"),
        ("Turing machine", "an abstract machine with a tape, head, state control, and transition rules"),
        ("Regular language", "a language recognized by a finite automaton"),
    )),
    ("PY", "Python Programming", "DEMO-IT", ("Collections", "Functions", "Error handling"), (
        ("List", "an ordered mutable collection of Python values"),
        ("Dictionary", "a mapping that associates unique keys with values"),
        ("Function", "a named reusable block of code that can accept parameters"),
        ("Exception", "a runtime event that interrupts normal program flow"),
    )),
    ("DS", "Data Science", "DEMO-IT", ("Data preparation", "Statistics", "Visual communication"), (
        ("Data cleaning", "detecting and correcting incomplete, inconsistent, or invalid data"),
        ("Median", "the middle ordered value that is resistant to extreme observations"),
        ("Regression", "modelling the relationship between a target variable and predictors"),
        ("Feature engineering", "creating informative model inputs from raw data"),
    )),
    ("WEB", "Web Development", "DEMO-IT", ("Web standards", "Client-side behavior", "Responsive design"), (
        ("Hypertext Transfer Protocol", "an application protocol for request-response communication on the web"),
        ("HTML", "a markup language for structuring web document content"),
        ("CSS", "a style language for controlling a document's visual presentation"),
        ("Responsive design", "adapting a web interface to available screen size and input context"),
    )),
    ("CYB", "Cybersecurity", "DEMO-IT", ("Protection", "Identity", "Threat awareness"), (
        ("Encryption", "transforming readable information into protected ciphertext using a key"),
        ("Hashing", "calculating a fixed-length digest designed to be one-way"),
        ("Authentication", "verifying that a claimed identity is genuine"),
        ("Least privilege", "granting only the permissions needed for a specific responsibility"),
    )),
    ("SE", "Software Engineering", "DEMO-CSE", ("Requirements", "Verification", "Collaboration"), (
        ("Requirement", "a documented capability or constraint that a system must satisfy"),
        ("Unit test", "an automated check of a small isolated unit of behavior"),
        ("Code review", "peer examination of a proposed change before integration"),
        ("Version control", "recording and coordinating changes to shared source artifacts"),
    )),
    ("CC", "Cloud Computing", "DEMO-IT", ("Service models", "Scalability", "Infrastructure"), (
        ("Infrastructure as a Service", "on-demand virtualized compute, storage, and network resources"),
        ("Virtual machine", "a software-defined computer isolated from other workloads"),
        ("Load balancer", "a component that distributes requests across available resources"),
        ("Object storage", "storage that manages data as addressable objects with metadata"),
    )),
    ("DE", "Digital Electronics", "DEMO-ECE", ("Logic", "Sequential circuits", "Number systems"), (
        ("Logic gate", "a circuit that performs a Boolean operation on one or more signals"),
        ("Flip-flop", "a bistable circuit element that stores one binary state"),
        ("Multiplexer", "a circuit that selects one input signal for a shared output"),
        ("Boolean algebra", "an algebraic system for reasoning about binary variables and logic"),
    )),
    ("COA", "Computer Organization and Architecture", "DEMO-ECE", ("Processor design", "Memory hierarchy", "Instruction execution"), (
        ("Arithmetic logic unit", "the processor component that performs arithmetic and logical operations"),
        ("Register", "a small high-speed storage location inside a processor"),
        ("Cache", "small fast memory that retains frequently needed data near the processor"),
        ("Instruction cycle", "the repeated fetch, decode, execute, and store sequence of a processor"),
    )),
    ("MP", "Microprocessors", "DEMO-ECE", ("Interfaces", "Instruction execution", "Interrupts"), (
        ("Microprocessor", "a programmable integrated circuit that executes stored instructions"),
        ("Interrupt", "a signal that temporarily diverts processor control to a service routine"),
        ("Address bus", "the set of lines used to identify a memory or input-output location"),
        ("General-purpose input/output", "configurable pins used for digital input and output"),
    )),
    ("MATH", "Engineering Mathematics", "DEMO-ECE", ("Calculus", "Linear algebra", "Probability"), (
        ("Derivative", "the instantaneous rate of change of a function with respect to a variable"),
        ("Integral", "an accumulation that can represent area, total change, or a continuous sum"),
        ("Matrix", "a rectangular arrangement of numbers used in linear transformations and systems"),
        ("Eigenvalue", "a scalar that scales an eigenvector under a linear transformation"),
    )),
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def _sql_time(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


def _count_rows(conn: sqlite3.Connection) -> dict[str, int]:
    tables = [row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {table: int(conn.execute(f'SELECT COUNT(*) AS count FROM "{table}"').fetchone()["count"]) for table in tables}


def _quality_fingerprint(conn: sqlite3.Connection) -> dict[str, str]:
    fingerprints: dict[str, str] = {}
    for table in QUALITY_TABLES:
        rows = [tuple(row) for row in conn.execute(f'SELECT * FROM "{table}" ORDER BY id')]
        fingerprints[table] = hashlib.sha256(repr(rows).encode("utf-8")).hexdigest()
    return fingerprints


def _validate_backup(path: Path) -> None:
    if not path.exists():
        raise ValueError(f"Verified backup is required and was not found: {path}")
    with sqlite3.connect(path) as conn:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if str(integrity).lower() != "ok":
        raise ValueError(f"Backup integrity check failed: {integrity}")


def _restore_backup(backup_path: Path, database_path: Path) -> None:
    """Restore by SQLite's backup API; do not delete the active database file."""
    with sqlite3.connect(backup_path, timeout=30) as source, sqlite3.connect(database_path, timeout=30) as target:
        source.backup(target)
        target.commit()


def _question_payload(subject: dict, index: int, rng: random.Random) -> dict:
    facts = subject["facts"]
    term, definition = facts[index % len(facts)]
    topic = subject["topics"][index % len(subject["topics"])]
    all_terms = [item[0] for item in facts]
    distractors = [candidate for candidate in all_terms if candidate != term]

    if index < 24:
        options = [term] + distractors[:3]
        rng.shuffle(options)
        correct = "ABCD"[options.index(term)]
        prompt = (
            f"In {subject['name']}, which concept is best described as {definition}? "
            f"(Application set {index + 1})"
        )
        return normalize_question_payload(
            question_text=prompt, question_type="mcq", marks=1,
            option_a=options[0], option_b=options[1], option_c=options[2], option_d=options[3],
            correct_answer=correct, explanation=f"{term}: {definition}.", topic=topic,
            difficulty=("easy", "medium", "hard")[index % 3],
        )
    if index in (24, 25):
        is_true = index == 24
        alternate = facts[(index + 1) % len(facts)][1]
        stated_definition = definition if is_true else alternate
        return normalize_question_payload(
            question_text=f"True or false: In {subject['name']}, {term} means {stated_definition}.",
            question_type="true_false", marks=1, correct_answer="A" if is_true else "B",
            explanation=f"{term}: {definition}.", topic=topic, difficulty="easy",
        )
    if index in (26, 27):
        return normalize_question_payload(
            question_text=f"Name the {subject['name']} concept defined as {definition}.",
            question_type="short_answer", marks=1, correct_answer=term, accepted_answers=term,
            explanation=f"The expected concept is {term}.", topic=topic, difficulty="medium",
        )
    if index in (28, 29):
        return normalize_question_payload(
            question_text=f"Complete the statement: In {subject['name']}, ______ is {definition}.",
            question_type="fill_blank", marks=1, correct_answer=term, accepted_answers=term,
            explanation=f"The missing concept is {term}.", topic=topic, difficulty="medium",
        )
    if index == 30:
        pairs = [{"left": left, "right": right} for left, right in facts[:3]]
        return normalize_question_payload(
            question_text=f"Match each {subject['name']} concept with its definition.",
            question_type="matching", marks=2, matching_pairs_raw=json.dumps(pairs),
            explanation="Match every concept to its corresponding definition.", topic=topic, difficulty="hard",
        )
    if index == 31:
        choices = [facts[0][0], facts[1][0], "Randomized deployment", facts[2][0]]
        return normalize_question_payload(
            question_text=f"Select all valid concepts from {subject['name']}.", question_type="multiple_answer",
            marks=2, option_a=choices[0], option_b=choices[1], option_c=choices[2], option_d=choices[3],
            correct_answer="A,B,D", accepted_answers="A,B,D", topic=topic, difficulty="medium",
            explanation="The three named subject concepts are valid; the distractor is not a core concept.",
        )
    if index == 32:
        return normalize_question_payload(
            question_text=f"Explain how {term} can be applied in a practical {subject['name']} scenario.",
            question_type="descriptive", marks=4,
            rubric=f"Award marks for an accurate definition of {term}, a relevant scenario, and clear reasoning.",
            topic=topic, difficulty="hard", explanation="This item is intentionally routed for manual evaluation.",
        )
    return normalize_question_payload(
        question_text=f"Upload a concise worked note that illustrates {term} in {subject['name']}.",
        question_type="file_upload", marks=4,
        rubric=f"Evaluate technical accuracy, use of {term}, and clarity of the submitted explanation.",
        topic=topic, difficulty="hard", explanation="This item is intentionally routed for manual evaluation.",
    )


def _insert_bank_item(cursor: sqlite3.Cursor, bank_id: int, college_id: int, teacher_id: int, payload: dict) -> int:
    cursor.execute(
        """INSERT INTO question_bank_items
           (bank_id, college_id, created_by, question, question_type, option_a, option_b, option_c, option_d,
            correct_answer, accepted_answers, matching_pairs_json, explanation, rubric, marks, negative_marks,
            partial_credit, case_sensitive, topic, category, difficulty)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (bank_id, college_id, teacher_id, payload["question"], payload["question_type"], payload["option_a"],
         payload["option_b"], payload["option_c"], payload["option_d"], payload["correct_answer"],
         payload["accepted_answers"], payload["matching_pairs_json"], payload["explanation"], payload["rubric"],
         payload["marks"], payload["negative_marks"], payload["partial_credit"], payload["case_sensitive"],
         payload["topic"], "Demonstration curriculum", payload["difficulty"]),
    )
    return int(cursor.lastrowid)


def _insert_exam_question(cursor: sqlite3.Cursor, quiz_id: int, bank_id: int, bank_item_id: int, payload: dict) -> int:
    cursor.execute(
        """INSERT INTO questions
           (quiz_id, question, option_a, option_b, option_c, option_d, correct_answer, explanation,
            question_type, marks, negative_marks, topic, difficulty, bank_id, source_bank_item_id, rubric,
            accepted_answers, matching_pairs_json, partial_credit, case_sensitive)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (quiz_id, payload["question"], payload["option_a"], payload["option_b"], payload["option_c"],
         payload["option_d"], payload["correct_answer"], payload["explanation"], payload["question_type"],
         payload["marks"], payload["negative_marks"], payload["topic"], payload["difficulty"], bank_id,
         bank_item_id, payload["rubric"], payload["accepted_answers"], payload["matching_pairs_json"],
         payload["partial_credit"], payload["case_sensitive"]),
    )
    return int(cursor.lastrowid)


def _reset_academic_records(cursor: sqlite3.Cursor) -> dict[str, int]:
    """Delete only the user-authorized academic graph, preserving Admin + quality data."""
    old_people = [row["id"] for row in cursor.execute("SELECT id FROM users WHERE role IN ('teacher', 'assistant_teacher', 'student')")]
    old_emails = [row["email"] for row in cursor.execute("SELECT email FROM users WHERE role IN ('teacher', 'assistant_teacher', 'student')")]
    deleted: dict[str, int] = {}

    def remove(table: str, statement: str = "", params: tuple = ()) -> None:
        result = cursor.execute(statement or f"DELETE FROM {table}", params)
        deleted[table] = deleted.get(table, 0) + max(0, result.rowcount)

    # Explicit child-first deletion documents the foreign-key safety boundary.
    for table in (
        "smart_import_questions", "smart_imports", "question_outcome_mappings", "question_issues",
        "exam_feedback", "certificates", "exam_integrity_logs", "answers", "quiz_attempts",
        "quiz_assignments", "quiz_collaborators", "questions", "quizzes", "question_bank_items",
        "question_banks", "announcements", "teacher_classes", "student_enrollments", "course_outcomes",
    ):
        remove(table)
    if old_people:
        placeholders = ",".join("?" for _ in old_people)
        remove("audit_logs", f"DELETE FROM audit_logs WHERE user_id IN ({placeholders}) OR entity_type IN ('quizzes', 'questions', 'quiz_attempts', 'answers', 'question_banks', 'question_bank_items', 'classes', 'courses', 'departments', 'course_outcomes')", tuple(old_people))
        cursor.execute(f"DELETE FROM users WHERE id IN ({placeholders})", old_people)
        deleted["users"] = max(0, cursor.rowcount)
    if old_emails:
        placeholders = ",".join("?" for _ in old_emails)
        remove("notification_logs", f"DELETE FROM notification_logs WHERE recipient_email IN ({placeholders})", tuple(old_emails))
    remove("user_notifications", "DELETE FROM user_notifications WHERE user_id NOT IN (SELECT id FROM users WHERE role = 'admin')")
    remove("classes")
    remove("courses")
    remove("departments")
    remove("demo_seed_runs")
    return deleted


def _student_names() -> list[str]:
    first = ("Aarav", "Aanya", "Arjun", "Diya", "Ishaan", "Isha", "Kabir", "Kavya", "Manav", "Mira", "Neel", "Nisha", "Rhea", "Ritvik", "Sana")
    last = ("Bose", "Chandra", "Das", "Gupta", "Iyer", "Kapoor", "Mehta", "Nair", "Rao", "Shah")
    return [f"{given} {family}" for given in first for family in last]


def _create_credentials() -> dict[str, str]:
    return {
        "demo_review_admin": secrets.token_urlsafe(16),
        "demo_teacher_01": secrets.token_urlsafe(16),
        "demo_student_high": secrets.token_urlsafe(16),
        "demo_student_average": secrets.token_urlsafe(16),
        "demo_student_upcoming": secrets.token_urlsafe(16),
    }


def _write_credentials(path: Path, credentials: dict[str, str]) -> None:
    path = path.resolve()
    if path.exists():
        raise ValueError(f"Refusing to overwrite existing credentials file: {path}")
    lines = [
        "QuizMaster local demonstration credentials",
        "Generated locally by scripts/seed_demo_data.py. Do not commit or share this file.",
        "Existing administrator accounts and passwords were preserved and are intentionally not listed here.",
        "",
    ]
    for username, password in credentials.items():
        lines.append(f"{username} = {password}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def _create_structure(database_path: Path, credentials: dict[str, str], rng: random.Random) -> dict:
    conn = get_db_connection(str(database_path))
    try:
        cursor = conn.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        college = cursor.execute("SELECT id FROM colleges ORDER BY id LIMIT 1").fetchone()
        if not college:
            raise ValueError("No existing college configuration is available.")
        college_id = int(college["id"])
        admin_count = cursor.execute("SELECT COUNT(*) AS count FROM users WHERE role = 'admin'").fetchone()["count"]
        if admin_count < 2:
            raise ValueError("Reset stopped: the required existing Admin accounts are not present.")
        session = cursor.execute("SELECT id FROM academic_sessions WHERE college_id = ? AND is_current = 1 ORDER BY id LIMIT 1", (college_id,)).fetchone()
        if not session:
            cursor.execute("INSERT INTO academic_sessions (college_id, name, is_current, start_date, end_date) VALUES (?, '2026-2027 Demonstration Session', 1, '2026-07-01', '2027-06-30')", (college_id,))
            session_id = int(cursor.lastrowid)
        else:
            session_id = int(session["id"])

        cursor.execute("INSERT INTO demo_seed_runs (run_key, label, status, notes) VALUES (?, ?, 'running', ?)", (
            RUN_KEY, "Review 3 and 4 fictional academic demonstration", "All academic identities and records are fictional demonstration data.",
        ))

        departments: dict[str, dict] = {}
        for name, code, course_name, course_code in DEPARTMENTS:
            cursor.execute("INSERT INTO departments (college_id, name, code) VALUES (?, ?, ?)", (college_id, name, code))
            department_id = int(cursor.lastrowid)
            cursor.execute("INSERT INTO courses (college_id, department_id, name, code) VALUES (?, ?, ?, ?)", (college_id, department_id, course_name, course_code))
            course_id = int(cursor.lastrowid)
            departments[code] = {"id": department_id, "course_id": course_id, "classes": []}
            for semester, section in ((3, "A"), (5, "B"), (7, "A")):
                cursor.execute(
                    "INSERT INTO classes (college_id, course_id, session_id, name, section) VALUES (?, ?, ?, ?, ?)",
                    (college_id, course_id, session_id, f"DEMO {code.replace('DEMO-', '')} Semester {semester}", section),
                )
                departments[code]["classes"].append(int(cursor.lastrowid))

        created_at = _sql_time(_utc_now() - timedelta(days=180))
        cursor.execute(
            """INSERT INTO users (username, email, password, role, college_id, full_name, status, employee_id, created_at)
               VALUES (?, ?, ?, 'admin', ?, ?, 'active', ?, ?)""",
            ("demo_review_admin", "review.admin@demo.quizmaster.example.com", generate_password_hash(credentials["demo_review_admin"]),
             college_id, "Review Demonstration Administrator", "DEMO-ADM-001", created_at),
        )
        demo_admin_id = int(cursor.lastrowid)

        teacher_ids: list[int] = []
        for number, (name, speciality) in enumerate(TEACHERS, start=1):
            username = f"demo_teacher_{number:02d}"
            password = credentials.get(username, secrets.token_urlsafe(20))
            department_code = SUBJECTS[(number - 1) % len(SUBJECTS)][2]
            cursor.execute(
                """INSERT INTO users (username, email, password, role, college_id, full_name, department_id, status, employee_id, created_at)
                   VALUES (?, ?, ?, 'teacher', ?, ?, ?, 'active', ?, ?)""",
                (username, f"faculty{number:02d}@demo.quizmaster.example.com", generate_password_hash(password), college_id,
                 name, departments[department_code]["id"], f"DEMO-FAC-{number:03d}", _sql_time(_utc_now() - timedelta(days=150 - number))),
            )
            teacher_ids.append(int(cursor.lastrowid))

        student_ids: list[int] = []
        student_class: dict[int, int] = {}
        special_students = (
            ("demo_student_high", "Aanya Mehta", "demo_student_high"),
            ("demo_student_average", "Arjun Nair", "demo_student_average"),
            ("demo_student_upcoming", "Isha Kapoor", "demo_student_upcoming"),
        )
        names = _student_names()
        all_classes = [class_id for item in departments.values() for class_id in item["classes"]]
        for number in range(150):
            if number < len(special_students):
                username, full_name, credential_key = special_students[number]
                password = credentials[credential_key]
            else:
                username = f"demo_student_{number + 1:03d}"
                full_name = names[number]
                password = secrets.token_urlsafe(20)
            class_id = all_classes[number % len(all_classes)]
            department_code = next(code for code, item in departments.items() if class_id in item["classes"])
            cursor.execute(
                """INSERT INTO users (username, email, password, role, college_id, full_name, department_id, status, created_at)
                   VALUES (?, ?, ?, 'student', ?, ?, ?, 'active', ?)""",
                (username, f"student{number + 1:03d}@demo.quizmaster.example.com", generate_password_hash(password), college_id,
                 full_name, departments[department_code]["id"], _sql_time(_utc_now() - timedelta(days=120 - (number % 90)))),
            )
            student_id = int(cursor.lastrowid)
            student_ids.append(student_id)
            student_class[student_id] = class_id
            cursor.execute(
                "INSERT INTO student_enrollments (college_id, student_id, class_id, roll_number, enrolled_at) VALUES (?, ?, ?, ?, ?)",
                (college_id, student_id, class_id, f"DEMO-{department_code.replace('DEMO-', '')}-{number + 1:03d}", _sql_time(_utc_now() - timedelta(days=110 - (number % 70)))),
            )

        subject_rows: list[dict] = []
        for index, (code, name, department_code, topics, facts) in enumerate(SUBJECTS):
            teacher_id = teacher_ids[index % len(teacher_ids)]
            subject = {"code": code, "name": name, "department_code": department_code, "topics": topics, "facts": facts, "teacher_id": teacher_id}
            for class_id in departments[department_code]["classes"]:
                cursor.execute("INSERT INTO teacher_classes (college_id, teacher_id, class_id, subject) VALUES (?, ?, ?, ?)", (college_id, teacher_id, class_id, name))
            cursor.execute(
                "INSERT INTO question_banks (college_id, created_by, title, subject, description, category, is_shared) VALUES (?, ?, ?, ?, ?, 'Demonstration curriculum', 1)",
                (college_id, teacher_id, f"{DEMO_PREFIX} {name} Question Bank", name,
                 f"Fictional, reviewed instructional questions for the {name} demonstration module."),
            )
            subject["bank_id"] = int(cursor.lastrowid)
            subject["bank_items"] = []
            for question_index in range(34):
                payload = _question_payload(subject, question_index, rng)
                bank_item_id = _insert_bank_item(cursor, subject["bank_id"], college_id, teacher_id, payload)
                subject["bank_items"].append((bank_item_id, payload))
            subject["outcomes"] = []
            for outcome_number in (1, 2):
                outcome_code = f"DEMO-{code}-CO{outcome_number}"
                cursor.execute(
                    """INSERT INTO course_outcomes (college_id, created_by, subject, outcome_code, description, target_percentage)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (college_id, teacher_id, name, outcome_code,
                     f"Demonstrate applied understanding of {topics[outcome_number - 1].lower()} in {name}.", 65.0 + outcome_number * 5),
                )
                subject["outcomes"].append(int(cursor.lastrowid))
            subject_rows.append(subject)

        exams: list[dict] = []
        now = _utc_now()
        status_plan = (["completed"] * 20) + (["upcoming"] * 8) + (["ongoing"] * 4) + (["draft"] * 8)
        for index, lifecycle in enumerate(status_plan):
            subject = subject_rows[index % len(subject_rows)]
            classes = departments[subject["department_code"]]["classes"]
            primary_class = classes[index % len(classes)]
            if lifecycle == "completed":
                start = now - timedelta(days=12 + index * 8, hours=index % 6)
                end = start + timedelta(minutes=50)
                published, results_published = 1, 1
                title = f"{DEMO_PREFIX} {subject['name']} Assessment {index + 1:02d}"
            elif lifecycle == "upcoming":
                start = now + timedelta(days=2 + (index - 20) * 4, hours=10)
                end = start + timedelta(minutes=60)
                published, results_published = 1, 0
                title = f"{DEMO_PREFIX} {subject['name']} Scheduled Assessment {index + 1:02d}"
            elif lifecycle == "ongoing":
                start = now - timedelta(minutes=25 + index)
                end = now + timedelta(minutes=65 + index)
                published, results_published = 1, 0
                title = f"{DEMO_PREFIX} {subject['name']} Live Assessment {index + 1:02d}"
            else:
                start = end = None
                published, results_published = 0, 0
                kind = "Withdrawn planning record" if index >= 38 else "Draft assessment"
                title = f"{DEMO_PREFIX} {kind}: {subject['name']} {index + 1:02d}"
            cursor.execute(
                """INSERT INTO quizzes
                   (title, description, duration, is_published, college_id, created_by, class_id, subject,
                    start_time, end_time, passing_marks, total_marks, shuffle_questions, results_published,
                    instructions, randomize_answers, question_count_limit, max_attempts, show_correct_answers,
                    allow_bookmark, allow_resit, access_mode, tab_switch_warning, created_at, updated_at)
                   VALUES (?, ?, 50, ?, ?, ?, ?, ?, ?, ?, 40, 15, 1, ?, ?, 1, 15, 2, 0, 1, 1, 'registered', 1, ?, ?)""",
                (title,
                 f"Fictional demonstration examination for {subject['name']}. Read every question before submitting.",
                 published, college_id, subject["teacher_id"], primary_class, subject["name"],
                 _sql_time(start) if start else None, _sql_time(end) if end else None, results_published,
                 "This is fictional review data. Complete the assessment independently and submit before the deadline.",
                 _sql_time(start or now), _sql_time(start or now)),
            )
            quiz_id = int(cursor.lastrowid)
            question_ids: list[int] = []
            objective_pool = subject["bank_items"][:24]
            start_index = (index * 5) % len(objective_pool)
            selected = [objective_pool[(start_index + offset) % len(objective_pool)] for offset in range(15)]
            for question_number, (bank_item_id, payload) in enumerate(selected):
                question_id = _insert_exam_question(cursor, quiz_id, subject["bank_id"], bank_item_id, payload)
                question_ids.append(question_id)
                cursor.execute("INSERT INTO question_outcome_mappings (question_id, outcome_id) VALUES (?, ?)", (question_id, subject["outcomes"][question_number % 2]))
            assignment_classes = list(classes)
            if lifecycle == "upcoming" and index == 20:
                upcoming_class = student_class[student_ids[2]]
                if upcoming_class not in assignment_classes:
                    assignment_classes.append(upcoming_class)
            for class_id in assignment_classes:
                cursor.execute("INSERT INTO quiz_assignments (college_id, quiz_id, class_id, assigned_by, due_date) VALUES (?, ?, ?, ?, ?)",
                               (college_id, quiz_id, class_id, subject["teacher_id"], _sql_time(end) if end else None))
            if index % 4 == 0:
                collaborator = teacher_ids[(index + 1) % len(teacher_ids)]
                cursor.execute("INSERT INTO quiz_collaborators (college_id, quiz_id, teacher_id, permission, added_by) VALUES (?, ?, ?, 'grade', ?)",
                               (college_id, quiz_id, collaborator, subject["teacher_id"]))
            exams.append({"id": quiz_id, "subject": subject, "lifecycle": lifecycle, "questions": question_ids,
                          "class_ids": assignment_classes, "teacher_id": subject["teacher_id"]})

        for department in departments.values():
            for class_id in department["classes"]:
                teacher_id = teacher_ids[class_id % len(teacher_ids)]
                cursor.execute(
                    "INSERT INTO announcements (college_id, author_id, class_id, title, content, is_urgent) VALUES (?, ?, ?, ?, ?, 0)",
                    (college_id, teacher_id, class_id, f"{DEMO_PREFIX} Assessment preparation",
                     "Fictional demonstration announcement: review the published schedule and course outcomes before attempting an assessment."),
                )
        conn.commit()
        return {"college_id": college_id, "demo_admin_id": demo_admin_id, "teacher_ids": teacher_ids,
                "student_ids": student_ids, "student_class": student_class, "subjects": subject_rows, "exams": exams}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _answers_for_attempt(database_path: Path, question_ids: list[int], accuracy: float, rng: random.Random) -> dict[int, str]:
    conn = get_db_connection(str(database_path))
    try:
        rows = conn.execute("SELECT id, correct_answer FROM questions WHERE id IN ({}) ORDER BY id".format(
            ",".join("?" for _ in question_ids)), question_ids).fetchall()
    finally:
        conn.close()
    answers: dict[int, str] = {}
    for row in rows:
        if rng.random() < 0.06:
            continue
        correct = (row["correct_answer"] or "A").strip().upper()
        answers[int(row["id"])] = correct if rng.random() < accuracy else next(option for option in "ABCD" if option != correct)
    return answers


def _seed_attempts(database_path: Path, structure: dict, rng: random.Random, total_attempts: int = 1200) -> list[dict]:
    completed = [exam for exam in structure["exams"] if exam["lifecycle"] == "completed"]
    if total_attempts % len(completed):
        raise ValueError("Attempt total must divide evenly across completed examinations.")
    per_exam = total_attempts // len(completed)
    records: list[dict] = []
    high_id, average_id = structure["student_ids"][:2]
    now = _utc_now()
    for exam_index, exam in enumerate(completed):
        eligible = [student_id for student_id in structure["student_ids"] if structure["student_class"][student_id] in exam["class_ids"]]
        if len(eligible) * 2 < per_exam:
            raise ValueError(f"Not enough eligible attempts for quiz {exam['id']} under its two-attempt limit.")
        rng.shuffle(eligible)
        for attempt_number in range(per_exam):
            student_id = eligible[attempt_number % len(eligible)]
            if student_id == high_id:
                accuracy = 0.93
            elif student_id == average_id:
                accuracy = 0.66
            else:
                accuracy = rng.choice((0.38, 0.48, 0.57, 0.64, 0.72, 0.81, 0.9))
            conn = get_db_connection(str(database_path))
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """INSERT INTO quiz_attempts
                       (user_id, quiz_id, status, started_at, total_questions, max_marks, college_id, question_order_json)
                       VALUES (?, ?, 'in_progress', CURRENT_TIMESTAMP, ?, 15, ?, ?)""",
                    (student_id, exam["id"], len(exam["questions"]), structure["college_id"], json.dumps(exam["questions"])),
                )
                attempt_id = int(cursor.lastrowid)
                conn.commit()
            finally:
                conn.close()
            grade_attempt(attempt_id, _answers_for_attempt(database_path, exam["questions"], accuracy, rng), user_id=student_id, db_path=str(database_path))
            submitted = now - timedelta(days=8 + exam_index * 8 + (attempt_number % 6), minutes=20 + (attempt_number * 7) % 120)
            started = submitted - timedelta(minutes=25 + (attempt_number % 20))
            conn = get_db_connection(str(database_path))
            try:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM quality_metrics WHERE metric_name = 'Live Submission Latency' AND notes LIKE ?", (f"Attempt #{attempt_id} (%",))
                final_status = "timed_out" if attempt_number % 19 == 0 else "completed"
                cursor.execute(
                    """UPDATE quiz_attempts
                       SET started_at = ?, submitted_at = ?, duration_taken_seconds = ?, status = ?, tab_switch_count = ?
                       WHERE id = ?""",
                    (_sql_time(started), _sql_time(submitted), int((submitted - started).total_seconds()), final_status,
                     1 if attempt_number % 11 == 0 else 0, attempt_id),
                )
                cursor.execute("UPDATE certificates SET issued_at = ? WHERE attempt_id = ?", (_sql_time(submitted), attempt_id))
                if attempt_number % 11 == 0:
                    cursor.execute("INSERT INTO exam_integrity_logs (attempt_id, quiz_id, user_id, event_type, details, ip_address, created_at) VALUES (?, ?, ?, 'tab_switch', ?, '198.51.100.10', ?)",
                                   (attempt_id, exam["id"], student_id, "Simulated demonstration integrity event for review analytics.", _sql_time(started + timedelta(minutes=8))))
                conn.commit()
            finally:
                conn.close()
            records.append({"id": attempt_id, "student_id": student_id, "quiz_id": exam["id"], "teacher_id": exam["teacher_id"], "question_ids": exam["questions"]})
    return records


def _seed_engagement(database_path: Path, structure: dict, attempts: list[dict], rng: random.Random) -> None:
    comments = (
        "The instructions were clear and the time allocation was appropriate for this fictional demonstration assessment.",
        "The topic coverage was useful; one scenario could include a little more context for new learners.",
        "Navigation was straightforward and the review screen helped confirm my responses before submission.",
        "The assessment balanced foundational concepts with applied questions at a suitable pace.",
        "The interface remained easy to use during the timed examination and result review.",
    )
    issues = (
        "[DEMO] Please review whether the wording makes the intended concept sufficiently clear.",
        "[DEMO] The scenario could state one additional assumption for first-time learners.",
        "[DEMO] Confirm that the terminology used here matches the current module notes.",
    )
    conn = get_db_connection(str(database_path))
    try:
        cursor = conn.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        for record in rng.sample(attempts, 250):
            status = rng.choice(("New", "Reviewed", "Responded", "Closed"))
            response = None
            responder = None
            if status in ("Responded", "Closed"):
                responder = record["teacher_id"]
                response = "[DEMO] The teaching team reviewed this fictional feedback and recorded a follow-up note."
            cursor.execute(
                """INSERT INTO exam_feedback
                   (college_id, attempt_id, quiz_id, student_id, rating, comments, status, staff_response, responded_by)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (structure["college_id"], record["id"], record["quiz_id"], record["student_id"],
                 rng.choices((2, 3, 4, 5), weights=(1, 3, 8, 7))[0], rng.choice(comments), status, response, responder),
            )
        for record in rng.sample(attempts, 30):
            status = rng.choice(("Open", "Under review", "Resolved", "Closed"))
            resolution = None
            resolved_by = None
            if status in ("Resolved", "Closed"):
                resolved_by = record["teacher_id"]
                resolution = "[DEMO] The item was reviewed and will be clarified in the next scheduled delivery."
            cursor.execute(
                """INSERT INTO question_issues
                   (college_id, quiz_id, question_id, student_id, details, status, resolution, resolved_by)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (structure["college_id"], record["quiz_id"], rng.choice(record["question_ids"]), record["student_id"],
                 rng.choice(issues), status, resolution, resolved_by),
            )
        for student_id in structure["student_ids"]:
            cursor.execute("INSERT INTO user_notifications (college_id, user_id, title, message, category, link_url) VALUES (?, ?, ?, ?, 'general', '/student/performance')",
                           (structure["college_id"], student_id, "Demonstration performance available", "Your fictional examination history and subject performance are ready to review."))
        for teacher_id in structure["teacher_ids"]:
            cursor.execute("INSERT INTO user_notifications (college_id, user_id, title, message, category, link_url) VALUES (?, ?, ?, ?, 'general', '/teacher/analytics')",
                           (structure["college_id"], teacher_id, "Demonstration analytics ready", "Fictional examination and question-level analytics are available for review."))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _validate_seed(database_path: Path, quality_before: dict[str, str]) -> dict[str, int]:
    conn = get_db_connection(str(database_path))
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_keys = conn.execute("PRAGMA foreign_key_check").fetchall()
        if str(integrity).lower() != "ok" or foreign_keys:
            raise ValueError(f"Database validation failed: integrity={integrity}, foreign_key_violations={len(foreign_keys)}")
        quality_after = _quality_fingerprint(conn)
        if quality_after != quality_before:
            changed = [table for table in QUALITY_TABLES if quality_after.get(table) != quality_before.get(table)]
            raise ValueError(f"Protected Quality & Reliability records changed unexpectedly: {', '.join(changed)}")
        counts = _count_rows(conn)
        expected = {"departments": 4, "classes": 12, "users": 165, "quizzes": 40, "questions": 600,
                    "question_banks": 18, "question_bank_items": 612, "quiz_attempts": 1200, "exam_feedback": 250,
                    "question_issues": 30}
        for table, minimum in expected.items():
            if counts.get(table, 0) < minimum:
                raise ValueError(f"Seed validation failed for {table}: expected at least {minimum}, found {counts.get(table, 0)}")
        return counts
    finally:
        conn.close()


def remove_demo_data(database_path: Path) -> dict[str, int]:
    """Safely remove only records marked by this demonstration seeder.

    This intentionally leaves pre-existing administrators, application settings,
    academic sessions, and every Quality & Reliability record intact.
    """
    database_path = database_path.resolve()
    if database_path.name.lower() != "quiz.db":
        raise ValueError("Demo removal is intentionally restricted to a quiz.db target.")
    conn = get_db_connection(str(database_path))
    try:
        cursor = conn.cursor()
        run = cursor.execute("SELECT id FROM demo_seed_runs WHERE run_key = ? AND status = 'completed'", (RUN_KEY,)).fetchone()
        if not run:
            raise ValueError("No completed QuizMaster demonstration run is registered for safe removal.")
        quality_before = _quality_fingerprint(conn)
        cursor.execute("BEGIN IMMEDIATE")
        demo_users = [row["id"] for row in cursor.execute("SELECT id FROM users WHERE username LIKE 'demo\\_%' ESCAPE '\\'")]
        demo_quizzes = [row["id"] for row in cursor.execute("SELECT id FROM quizzes WHERE title LIKE ?", (f"{DEMO_PREFIX}%",))]
        demo_banks = [row["id"] for row in cursor.execute("SELECT id FROM question_banks WHERE title LIKE ?", (f"{DEMO_PREFIX}%",))]
        summary: dict[str, int] = {}

        def remove(table: str, sql: str, params: tuple = ()) -> None:
            result = cursor.execute(sql, params)
            summary[table] = summary.get(table, 0) + max(0, result.rowcount)

        if demo_quizzes:
            marks = ",".join("?" for _ in demo_quizzes)
            remove("question_issues", f"DELETE FROM question_issues WHERE quiz_id IN ({marks})", tuple(demo_quizzes))
            remove("exam_feedback", f"DELETE FROM exam_feedback WHERE quiz_id IN ({marks})", tuple(demo_quizzes))
            remove("certificates", f"DELETE FROM certificates WHERE quiz_id IN ({marks})", tuple(demo_quizzes))
            remove("exam_integrity_logs", f"DELETE FROM exam_integrity_logs WHERE quiz_id IN ({marks})", tuple(demo_quizzes))
            remove("quiz_assignments", f"DELETE FROM quiz_assignments WHERE quiz_id IN ({marks})", tuple(demo_quizzes))
            remove("quiz_collaborators", f"DELETE FROM quiz_collaborators WHERE quiz_id IN ({marks})", tuple(demo_quizzes))
            remove("answers", f"DELETE FROM answers WHERE attempt_id IN (SELECT id FROM quiz_attempts WHERE quiz_id IN ({marks}))", tuple(demo_quizzes))
            remove("quiz_attempts", f"DELETE FROM quiz_attempts WHERE quiz_id IN ({marks})", tuple(demo_quizzes))
            remove("question_outcome_mappings", f"DELETE FROM question_outcome_mappings WHERE question_id IN (SELECT id FROM questions WHERE quiz_id IN ({marks}))", tuple(demo_quizzes))
            remove("questions", f"DELETE FROM questions WHERE quiz_id IN ({marks})", tuple(demo_quizzes))
            remove("quizzes", f"DELETE FROM quizzes WHERE id IN ({marks})", tuple(demo_quizzes))
        if demo_banks:
            marks = ",".join("?" for _ in demo_banks)
            remove("question_bank_items", f"DELETE FROM question_bank_items WHERE bank_id IN ({marks})", tuple(demo_banks))
            remove("question_banks", f"DELETE FROM question_banks WHERE id IN ({marks})", tuple(demo_banks))
        if demo_users:
            marks = ",".join("?" for _ in demo_users)
            remove("announcements", f"DELETE FROM announcements WHERE author_id IN ({marks})", tuple(demo_users))
            remove("teacher_classes", f"DELETE FROM teacher_classes WHERE teacher_id IN ({marks})", tuple(demo_users))
            remove("student_enrollments", f"DELETE FROM student_enrollments WHERE student_id IN ({marks})", tuple(demo_users))
            remove("user_notifications", f"DELETE FROM user_notifications WHERE user_id IN ({marks})", tuple(demo_users))
            remove("audit_logs", f"DELETE FROM audit_logs WHERE user_id IN ({marks})", tuple(demo_users))
            remove("users", f"DELETE FROM users WHERE id IN ({marks})", tuple(demo_users))
        remove("course_outcomes", "DELETE FROM course_outcomes WHERE outcome_code LIKE 'DEMO-%'")
        remove("announcements", "DELETE FROM announcements WHERE title LIKE ?", (f"{DEMO_PREFIX}%",))
        remove("classes", "DELETE FROM classes WHERE name LIKE 'DEMO %'")
        remove("courses", "DELETE FROM courses WHERE code LIKE 'DEMO-%'")
        remove("departments", "DELETE FROM departments WHERE code LIKE 'DEMO-%'")
        cursor.execute("UPDATE demo_seed_runs SET status = 'removed', completed_at = CURRENT_TIMESTAMP WHERE run_key = ?", (RUN_KEY,))
        if _quality_fingerprint(conn) != quality_before:
            raise ValueError("Protected Quality & Reliability records changed during demo removal.")
        foreign = conn.execute("PRAGMA foreign_key_check").fetchall()
        if foreign:
            raise ValueError(f"Demo removal left {len(foreign)} foreign-key violations.")
        conn.commit()
        return summary
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def seed(database_path: Path, backup_path: Path, credentials_path: Path, dry_run: bool = False) -> dict:
    database_path = database_path.resolve()
    backup_path = backup_path.resolve()
    credentials_path = credentials_path.resolve()
    if database_path.name.lower() != "quiz.db":
        raise ValueError("This reset utility is intentionally restricted to the active quiz.db target.")
    _validate_backup(backup_path)
    if dry_run:
        conn = get_db_connection(str(database_path))
        try:
            admins = conn.execute("SELECT COUNT(*) AS count FROM users WHERE role = 'admin'").fetchone()["count"]
            return {"mode": "dry-run", "database": str(database_path), "backup": str(backup_path), "admins_preserved": admins,
                    "planned": {"teachers": 12, "students": 150, "departments": 4, "classes": 12, "subjects": 18,
                                "quizzes": 40, "exam_questions": 600, "bank_questions": 612, "attempts": 1200, "feedback": 250}}
        finally:
            conn.close()

    init_database(str(database_path))
    initial_conn = get_db_connection(str(database_path))
    try:
        quality_before = _quality_fingerprint(initial_conn)
    finally:
        initial_conn.close()
    try:
        reset_conn = get_db_connection(str(database_path))
        try:
            reset_cursor = reset_conn.cursor()
            reset_cursor.execute("BEGIN IMMEDIATE")
            removal_summary = _reset_academic_records(reset_cursor)
            reset_conn.commit()
        except Exception:
            reset_conn.rollback()
            raise
        finally:
            reset_conn.close()

        rng = random.Random(20261211)
        credentials = _create_credentials()
        structure = _create_structure(database_path, credentials, rng)
        attempts = _seed_attempts(database_path, structure, rng)
        _seed_engagement(database_path, structure, attempts, rng)
        counts = _validate_seed(database_path, quality_before)
        conn = get_db_connection(str(database_path))
        try:
            summary = {key: counts.get(key, 0) for key in ("users", "departments", "classes", "question_banks", "question_bank_items", "quizzes", "questions", "quiz_attempts", "answers", "exam_feedback", "question_issues", "certificates")}
            conn.execute("UPDATE demo_seed_runs SET status = 'completed', summary_json = ?, completed_at = CURRENT_TIMESTAMP WHERE run_key = ?", (json.dumps(summary, sort_keys=True), RUN_KEY))
            conn.commit()
        finally:
            conn.close()
        _write_credentials(credentials_path, credentials)
        return {"mode": "seeded", "backup": str(backup_path), "credentials_file": str(credentials_path),
                "removed": removal_summary, "summary": summary}
    except Exception:
        _restore_backup(backup_path, database_path)
        # Restore additive migrations after the data rollback so the code and schema remain compatible.
        init_database(str(database_path))
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Safely reset and seed QuizMaster's local quiz.db demonstration data.")
    parser.add_argument("--database", default="quiz.db", help="Active database path; only quiz.db is accepted.")
    parser.add_argument("--backup", required=True, help="Verified SQLite backup created before the reset.")
    parser.add_argument("--credentials-file", default="demo_credentials.local.txt", help="New Git-ignored local credential file.")
    parser.add_argument("--confirm", help=f"Required exact confirmation phrase: {CONFIRMATION}")
    parser.add_argument("--dry-run", action="store_true", help="Validate the target and print the planned data without modifying it.")
    parser.add_argument("--remove-demo", action="store_true", help="Safely remove only records created by this completed demonstration run.")
    args = parser.parse_args()
    required_confirmation = REMOVAL_CONFIRMATION if args.remove_demo else CONFIRMATION
    if not args.dry_run and args.confirm != required_confirmation:
        parser.error(f"Pass --confirm {required_confirmation} to authorize this operation.")
    try:
        if args.remove_demo:
            result = {"mode": "removed", "removed": remove_demo_data(Path(args.database))}
        else:
            result = seed(Path(args.database), Path(args.backup), Path(args.credentials_file), dry_run=args.dry_run)
    except Exception as exc:
        print(f"DEMO SEED FAILED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
