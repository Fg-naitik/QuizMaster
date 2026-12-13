"""Create an isolated QuizMaster demonstration database.

This script intentionally refuses to overwrite an existing database and never
targets the production ``quiz.db`` filename. Supply the three passwords when
creating the demo; they are hashed before storage and never printed.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from werkzeug.security import generate_password_hash

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from database import get_db_connection, init_database


def _add_quiz(cursor, teacher_id, class_id, title, subject, description, questions):
    quiz = cursor.execute(
        """INSERT INTO quizzes
           (title, description, duration, is_published, college_id, created_by, class_id,
            subject, passing_marks, total_marks, results_published, instructions)
           VALUES (?, ?, 30, 1, 1, ?, ?, ?, 40, ?, 1, ?)""",
        (title, description, teacher_id, class_id, subject, len(questions),
         "Read each question carefully. Results are available after submission."),
    )
    quiz_id = quiz.lastrowid
    question_ids = []
    for prompt, options, answer, topic in questions:
        question = cursor.execute(
            """INSERT INTO questions
               (quiz_id, question, option_a, option_b, option_c, option_d, correct_answer,
                explanation, question_type, marks, topic, difficulty)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'mcq', 1, ?, 'medium')""",
            (quiz_id, prompt, *options, answer,
             "Explanation is available only after the instructor publishes results.", topic),
        )
        question_ids.append(question.lastrowid)
    return quiz_id, question_ids


def _add_attempt(cursor, student_id, quiz_id, question_ids, correct_count):
    total = len(question_ids)
    score = min(correct_count, total)
    percentage = round((score / total) * 100, 1) if total else 0.0
    attempt = cursor.execute(
        """INSERT INTO quiz_attempts
           (user_id, quiz_id, score, total_questions, percentage, status, submitted_at,
            duration_taken_seconds, submission_latency_ms, college_id, max_marks, passed,
            teacher_feedback)
           VALUES (?, ?, ?, ?, ?, 'completed', CURRENT_TIMESTAMP, 1220, 480, 1, ?, ?, ?)""",
        (student_id, quiz_id, score, total, percentage, total, int(percentage >= 40),
         "Review your topic-level performance before the next assessment."),
    )
    attempt_id = attempt.lastrowid
    for index, question_id in enumerate(question_ids):
        correct = 1 if index < score else 0
        cursor.execute(
            """INSERT INTO answers
               (attempt_id, question_id, selected_answer, is_correct, awarded_marks, max_marks)
               VALUES (?, ?, ?, ?, ?, 1)""",
            (attempt_id, question_id, "A" if correct else "B", correct, correct),
        )
    return attempt_id


def create_demo_database(path: Path, admin_password: str, teacher_password: str, student_password: str):
    if path.name.lower() == "quiz.db":
        raise ValueError("Refusing to target quiz.db. Choose a separate demo database filename.")
    if path.exists():
        raise ValueError(f"Refusing to overwrite existing file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)

    # The application initializer hashes these only for this brand-new database.
    os.environ["ADMIN_PASSWORD"] = admin_password
    os.environ["TEACHER_PASSWORD"] = teacher_password
    os.environ["STUDENT_PASSWORD"] = student_password
    init_database(str(path))

    conn = get_db_connection(str(path))
    try:
        cursor = conn.cursor()
        # The stock seed is kept private in the demo; the visible data below is
        # purpose-made for demonstration and uses no quality-project wording.
        cursor.execute("UPDATE quizzes SET is_published = 0 WHERE id = 1")
        cursor.execute("INSERT INTO departments (college_id, name, code) VALUES (1, 'Mathematics and Computing', 'MAC')")
        math_department = cursor.lastrowid
        cursor.execute("INSERT INTO courses (college_id, department_id, name, code) VALUES (1, ?, 'BSc Data Science', 'BSC-DS')", (math_department,))
        course_id = cursor.lastrowid
        cursor.execute("INSERT INTO classes (college_id, course_id, session_id, name, section) VALUES (1, ?, 1, 'Data Science Year 2', 'A')", (course_id,))
        class_id = cursor.lastrowid

        # Reuse the isolated bootstrap teacher account so the operator can sign
        # in with the documented ``teacher`` username and supplied password.
        teacher_id = 3
        cursor.execute("UPDATE users SET full_name = 'Prof. Maya Rao', department_id = ? WHERE id = ?", (math_department, teacher_id))
        cursor.execute("INSERT INTO teacher_classes (college_id, teacher_id, class_id, subject) VALUES (1, ?, ?, 'Data Structures')", (teacher_id, class_id))
        cursor.execute("INSERT INTO teacher_classes (college_id, teacher_id, class_id, subject) VALUES (1, ?, ?, 'Statistics')", (teacher_id, class_id))
        cursor.execute("INSERT INTO question_banks (college_id, created_by, title, subject, description) VALUES (1, ?, 'Data Structures Essentials', 'Data Structures', 'Reviewed questions for the year-two cohort.')", (teacher_id,))

        student_ids = [2]
        cursor.execute("INSERT INTO student_enrollments (college_id, student_id, class_id, roll_number) VALUES (1, 2, ?, 'DS26-000')", (class_id,))
        for number, name in enumerate(("Aarav Shah", "Nila Kumar", "Rohan Iyer", "Sara Khan", "Vikram Das"), start=1):
            username = f"demo_student_{number}"
            cursor.execute(
                """INSERT INTO users (username, email, password, role, college_id, full_name, status)
                   VALUES (?, ?, ?, 'student', 1, ?, 'active')""",
                (username, f"{username}@demo.local", generate_password_hash(student_password), name),
            )
            student_id = cursor.lastrowid
            student_ids.append(student_id)
            cursor.execute("INSERT INTO student_enrollments (college_id, student_id, class_id, roll_number) VALUES (1, ?, ?, ?)", (student_id, class_id, f"DS26-{number:03d}"))

        algorithms_quiz, algorithms_questions = _add_quiz(cursor, teacher_id, class_id, "Algorithms checkpoint", "Data Structures", "A short formative assessment on graph and search concepts.", [
            ("Which traversal uses a first-in, first-out queue?", ("Breadth-first search", "Depth-first search", "Binary search", "Selection sort"), "A", "Graph traversal"),
            ("Which structure follows last-in, first-out order?", ("Stack", "Queue", "Heap", "Graph"), "A", "Linear structures"),
            ("What is the average lookup complexity of a balanced binary search tree?", ("O(log n)", "O(n²)", "O(1)", "O(n log n)"), "A", "Trees"),
        ])
        statistics_quiz, statistics_questions = _add_quiz(cursor, teacher_id, class_id, "Statistics fundamentals", "Statistics", "A formative assessment on descriptive statistics and probability.", [
            ("Which measure is most affected by an extreme outlier?", ("Mean", "Median", "Mode", "Range midpoint"), "A", "Descriptive statistics"),
            ("A probability value must be in which range?", ("0 to 1", "-1 to 1", "0 to 1000", "Any real number"), "A", "Probability"),
            ("What does a standard deviation describe?", ("Spread around the mean", "The largest value", "The sample size", "The median only"), "A", "Descriptive statistics"),
        ])

        attempts = []
        for index, student_id in enumerate(student_ids):
            attempts.append(_add_attempt(cursor, student_id, algorithms_quiz, algorithms_questions, 3 - (index % 3)))
            attempts.append(_add_attempt(cursor, student_id, statistics_quiz, statistics_questions, 2 + (index % 2)))

        cursor.execute("INSERT INTO course_outcomes (college_id, created_by, subject, outcome_code, description, target_percentage) VALUES (1, ?, 'Data Structures', 'CO-DS-1', 'Apply appropriate traversal and linear data structure concepts.', 65)", (teacher_id,))
        outcome_id = cursor.lastrowid
        cursor.executemany("INSERT INTO question_outcome_mappings (question_id, outcome_id) VALUES (?, ?)", [(question_id, outcome_id) for question_id in algorithms_questions])
        cursor.execute("INSERT INTO exam_feedback (college_id, attempt_id, quiz_id, student_id, rating, comments, status) VALUES (1, ?, ?, ?, 4, 'The time guidance and instructions were clear.', 'Reviewed')", (attempts[0], algorithms_quiz, student_ids[0]))
        cursor.execute("INSERT INTO question_issues (college_id, quiz_id, question_id, student_id, details, status, resolution, resolved_by) VALUES (1, ?, ?, ?, 'Please review the wording for new learners.', 'Resolved', 'Wording reviewed for the next delivery.', ?)", (algorithms_quiz, algorithms_questions[0], student_ids[1], teacher_id))
        cursor.execute("INSERT INTO user_notifications (college_id, user_id, title, message, category, link_url) VALUES (1, ?, 'Welcome to the demo', 'Your performance and examination history are ready to explore.', 'general', '/student/performance')", (student_ids[0],))

        cursor.execute("INSERT INTO quality_stakeholders (college_id, name, stakeholder_group, needs, influence, engagement_plan) VALUES (1, 'Examination Office', 'Operations', 'Traceable examination activity and dependable records.', 'High', 'Monthly operational review')")
        stakeholder_id = cursor.lastrowid
        cursor.execute("INSERT INTO quality_requirements (college_id, stakeholder_id, requirement_code, requirement_text, priority, technical_response, status) VALUES (1, ?, 'REQ-TRACE', 'Retain traceable examination activity.', 5, 'Protected audit logging and authorized report exports.', 'Implemented')", (stakeholder_id,))
        cursor.execute("INSERT INTO quality_risks (risk_code, module, process, potential_failure, severity, occurrence, detection, status, record_origin) VALUES ('RISK-DEMO-01', 'Examination delivery', 'Submission', 'A final submission is interrupted.', 8, 2, 4, 'Open', 'observed')")
        cursor.execute("INSERT INTO defect_logs (defect_code, category, title, description, severity, occurrence_count, status, record_origin) VALUES ('ISS-DEMO-01', 'Submission', 'Interrupted submission record', 'Demonstration operational record.', 'Medium', 2, 'Resolved', 'observed')")
        cursor.execute("INSERT INTO continuous_improvements (title, identified_problem, related_module, stage, implementation_status, planned_action) VALUES ('Submission status clarity', 'Users need unambiguous final submission feedback.', 'Examination delivery', 'Check', 'In progress', 'Review completion messages after each delivery.')")
        conn.commit()
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Create a separate QuizMaster demo database.")
    parser.add_argument("--database", default="demo_quiz.db", help="New database path (default: demo_quiz.db)")
    parser.add_argument("--admin-password", required=True)
    parser.add_argument("--teacher-password", required=True)
    parser.add_argument("--student-password", required=True)
    args = parser.parse_args()
    create_demo_database(Path(args.database).resolve(), args.admin_password, args.teacher_password, args.student_password)
    print(f"Demo database created: {Path(args.database).resolve()}")


if __name__ == "__main__":
    main()
