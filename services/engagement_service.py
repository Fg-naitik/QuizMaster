"""Portal engagement, feedback, notification, and outcome business rules.

All functions operate on the current college and enforce ownership before a
student, teacher, or administrator-facing route may mutate a record.
"""

from __future__ import annotations

from database import get_db_connection
from services.teacher_service import can_teacher_access_quiz


FINAL_ATTEMPT_STATUSES = ("completed", "timed_out")
ISSUE_STATUSES = ("Open", "Under review", "Resolved", "Closed")
FEEDBACK_STATUSES = ("New", "Reviewed", "Responded", "Closed")


def _text(value, label, maximum=2000, required=True):
    value = (value or "").strip()
    if required and not value:
        raise ValueError(f"{label} is required.")
    if len(value) > maximum:
        raise ValueError(f"{label} must be {maximum} characters or fewer.")
    return value


def create_notification(college_id, user_id, title, message, category="general", link_url=None, db_path=None):
    """Persists a private in-app notification for an existing user."""
    conn = get_db_connection(db_path)
    try:
        conn.execute(
            """INSERT INTO user_notifications
               (college_id, user_id, title, message, category, link_url)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (college_id, user_id, _text(title, "Notification title", 160),
             _text(message, "Notification message", 1000), category, link_url),
        )
        conn.commit()
    finally:
        conn.close()


def list_notifications(user_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT id, title, message, category, link_url, is_read, created_at
           FROM user_notifications
           WHERE user_id = ? AND college_id = ?
           ORDER BY is_read ASC, id DESC LIMIT 100""",
        (user_id, college_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def unread_notification_count(user_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    count = conn.execute(
        "SELECT COUNT(*) AS count FROM user_notifications WHERE user_id = ? AND college_id = ? AND is_read = 0",
        (user_id, college_id),
    ).fetchone()["count"]
    conn.close()
    return int(count)


def mark_notifications_read(user_id, college_id, notification_id=None, db_path=None):
    conn = get_db_connection(db_path)
    try:
        if notification_id is None:
            conn.execute(
                "UPDATE user_notifications SET is_read = 1 WHERE user_id = ? AND college_id = ?",
                (user_id, college_id),
            )
        else:
            conn.execute(
                "UPDATE user_notifications SET is_read = 1 WHERE id = ? AND user_id = ? AND college_id = ?",
                (notification_id, user_id, college_id),
            )
        conn.commit()
    finally:
        conn.close()


def create_exam_feedback(student_id, college_id, attempt_id, rating, comments, db_path=None):
    """Creates or updates a student's feedback for one of their final attempts."""
    try:
        rating = int(rating)
    except (TypeError, ValueError):
        raise ValueError("Select a rating from 1 to 5.")
    if rating not in range(1, 6):
        raise ValueError("Select a rating from 1 to 5.")
    comments = _text(comments, "Feedback", 2000)

    conn = get_db_connection(db_path)
    try:
        attempt = conn.execute(
            """SELECT qa.id, qa.quiz_id, q.created_by
               FROM quiz_attempts qa JOIN quizzes q ON q.id = qa.quiz_id
               WHERE qa.id = ? AND qa.user_id = ? AND qa.college_id = ?
                 AND qa.status IN ('completed', 'timed_out')""",
            (attempt_id, student_id, college_id),
        ).fetchone()
        if not attempt:
            raise PermissionError("Only your submitted examinations can receive feedback.")
        conn.execute(
            """INSERT INTO exam_feedback
               (college_id, attempt_id, quiz_id, student_id, rating, comments, status)
               VALUES (?, ?, ?, ?, ?, ?, 'New')
               ON CONFLICT(attempt_id) DO UPDATE SET
                   rating = excluded.rating, comments = excluded.comments,
                   status = 'New', staff_response = NULL, responded_by = NULL,
                   updated_at = CURRENT_TIMESTAMP""",
            (college_id, attempt_id, attempt["quiz_id"], student_id, rating, comments),
        )
        if attempt["created_by"] and attempt["created_by"] != student_id:
            conn.execute(
                """INSERT INTO user_notifications
                   (college_id, user_id, title, message, category, link_url)
                   VALUES (?, ?, ?, ?, 'feedback', ?)""",
                (college_id, attempt["created_by"], "New examination feedback",
                 "A student submitted feedback for one of your examinations.", "/teacher/feedback"),
            )
        conn.commit()
    finally:
        conn.close()


def list_student_feedback(student_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT ef.*, q.title AS quiz_title, qa.submitted_at
           FROM exam_feedback ef
           JOIN quizzes q ON q.id = ef.quiz_id
           JOIN quiz_attempts qa ON qa.id = ef.attempt_id
           WHERE ef.student_id = ? AND ef.college_id = ?
           ORDER BY ef.updated_at DESC, ef.id DESC""",
        (student_id, college_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def list_student_feedback_candidates(student_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT qa.id AS attempt_id, q.title AS quiz_title, qa.submitted_at,
                  ef.id AS feedback_id
           FROM quiz_attempts qa
           JOIN quizzes q ON q.id = qa.quiz_id
           LEFT JOIN exam_feedback ef ON ef.attempt_id = qa.id
           WHERE qa.user_id = ? AND qa.college_id = ?
             AND qa.status IN ('completed', 'timed_out')
           ORDER BY qa.id DESC""",
        (student_id, college_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def list_teacher_feedback(teacher_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT DISTINCT ef.*, q.title AS quiz_title, u.full_name AS student_name,
                  u.username AS student_username
           FROM exam_feedback ef
           JOIN quizzes q ON q.id = ef.quiz_id
           JOIN users u ON u.id = ef.student_id
           LEFT JOIN quiz_collaborators qc
             ON qc.quiz_id = q.id AND qc.teacher_id = ? AND qc.college_id = ?
           WHERE ef.college_id = ? AND (q.created_by = ? OR qc.teacher_id IS NOT NULL)
           ORDER BY ef.updated_at DESC, ef.id DESC""",
        (teacher_id, college_id, college_id, teacher_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def respond_to_feedback(feedback_id, teacher_id, college_id, response, status="Responded", db_path=None):
    response = _text(response, "Response", 2000)
    if status not in FEEDBACK_STATUSES:
        raise ValueError("Choose a valid feedback status.")
    conn = get_db_connection(db_path)
    try:
        row = conn.execute("SELECT quiz_id, student_id FROM exam_feedback WHERE id = ? AND college_id = ?", (feedback_id, college_id)).fetchone()
        if not row or not can_teacher_access_quiz(row["quiz_id"], teacher_id, college_id, "grade", db_path):
            raise PermissionError("Feedback record not found or access denied.")
        conn.execute(
            """UPDATE exam_feedback
               SET staff_response = ?, status = ?, responded_by = ?, updated_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (response, status, teacher_id, feedback_id),
        )
        conn.execute(
            """INSERT INTO user_notifications
               (college_id, user_id, title, message, category, link_url)
               VALUES (?, ?, 'Feedback response available', ?, 'feedback', '/student/feedback')""",
            (college_id, row["student_id"], "Your examination feedback has received a response."),
        )
        conn.commit()
    finally:
        conn.close()


def get_feedback_analytics(college_id, db_path=None):
    conn = get_db_connection(db_path)
    summary = conn.execute(
        """SELECT COUNT(*) AS total, ROUND(COALESCE(AVG(rating), 0), 1) AS average_rating,
                  SUM(CASE WHEN status = 'New' THEN 1 ELSE 0 END) AS new_count,
                  SUM(CASE WHEN status = 'Responded' THEN 1 ELSE 0 END) AS responded_count
           FROM exam_feedback WHERE college_id = ?""",
        (college_id,),
    ).fetchone()
    by_quiz = conn.execute(
        """SELECT q.title AS quiz_title, COUNT(ef.id) AS feedback_count,
                  ROUND(AVG(ef.rating), 1) AS average_rating
           FROM quizzes q LEFT JOIN exam_feedback ef ON ef.quiz_id = q.id
           WHERE q.college_id = ? GROUP BY q.id HAVING feedback_count > 0
           ORDER BY average_rating ASC, feedback_count DESC LIMIT 20""",
        (college_id,),
    ).fetchall()
    recent = conn.execute(
        """SELECT ef.id, ef.rating, ef.comments, ef.status, ef.created_at, q.title AS quiz_title,
                  u.full_name AS student_name, u.username
           FROM exam_feedback ef JOIN quizzes q ON q.id = ef.quiz_id
           JOIN users u ON u.id = ef.student_id
           WHERE ef.college_id = ? ORDER BY ef.id DESC LIMIT 20""",
        (college_id,),
    ).fetchall()
    conn.close()
    return {"summary": dict(summary), "by_quiz": [dict(row) for row in by_quiz], "recent": [dict(row) for row in recent]}


def list_student_reportable_questions(student_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT DISTINCT qst.id AS question_id, qst.question, q.title AS quiz_title, q.id AS quiz_id
           FROM quiz_attempts qa
           JOIN quizzes q ON q.id = qa.quiz_id
           JOIN questions qst ON qst.quiz_id = q.id
           WHERE qa.user_id = ? AND qa.college_id = ?
             AND qa.status IN ('completed', 'timed_out')
           ORDER BY qa.id DESC, qst.id""",
        (student_id, college_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def create_question_issue(student_id, college_id, question_id, details, db_path=None):
    details = _text(details, "Issue details", 2000)
    conn = get_db_connection(db_path)
    try:
        source = conn.execute(
            """SELECT qst.id, qst.quiz_id, q.created_by
               FROM questions qst JOIN quizzes q ON q.id = qst.quiz_id
               WHERE qst.id = ? AND q.college_id = ? AND EXISTS (
                   SELECT 1 FROM quiz_attempts qa
                   WHERE qa.quiz_id = q.id AND qa.user_id = ? AND qa.college_id = ?
                     AND qa.status IN ('completed', 'timed_out')
               )""",
            (question_id, college_id, student_id, college_id),
        ).fetchone()
        if not source:
            raise PermissionError("This question is not available for issue reporting.")
        cursor = conn.execute(
            """INSERT INTO question_issues
               (college_id, quiz_id, question_id, student_id, details)
               VALUES (?, ?, ?, ?, ?)""",
            (college_id, source["quiz_id"], question_id, student_id, details),
        )
        if source["created_by"] and source["created_by"] != student_id:
            conn.execute(
                """INSERT INTO user_notifications
                   (college_id, user_id, title, message, category, link_url)
                   VALUES (?, ?, 'Question issue reported', ?, 'question_issue', '/teacher/question-issues')""",
                (college_id, source["created_by"], "A student reported a question for review."),
            )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def list_student_question_issues(student_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT qi.*, q.title AS quiz_title, qst.question
           FROM question_issues qi JOIN quizzes q ON q.id = qi.quiz_id
           JOIN questions qst ON qst.id = qi.question_id
           WHERE qi.student_id = ? AND qi.college_id = ?
           ORDER BY qi.updated_at DESC, qi.id DESC""",
        (student_id, college_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def list_teacher_question_issues(teacher_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT DISTINCT qi.*, q.title AS quiz_title, qst.question,
                  u.full_name AS student_name, u.username AS student_username
           FROM question_issues qi
           JOIN quizzes q ON q.id = qi.quiz_id
           JOIN questions qst ON qst.id = qi.question_id
           JOIN users u ON u.id = qi.student_id
           LEFT JOIN quiz_collaborators qc
             ON qc.quiz_id = q.id AND qc.teacher_id = ? AND qc.college_id = ?
           WHERE qi.college_id = ? AND (q.created_by = ? OR qc.teacher_id IS NOT NULL)
           ORDER BY CASE qi.status WHEN 'Open' THEN 0 WHEN 'Under review' THEN 1 ELSE 2 END, qi.id DESC""",
        (teacher_id, college_id, college_id, teacher_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def resolve_question_issue(issue_id, teacher_id, college_id, status, resolution, db_path=None):
    if status not in ISSUE_STATUSES:
        raise ValueError("Choose a valid issue status.")
    resolution = _text(resolution, "Resolution", 2000, required=status in ("Resolved", "Closed"))
    conn = get_db_connection(db_path)
    try:
        row = conn.execute("SELECT quiz_id, student_id FROM question_issues WHERE id = ? AND college_id = ?", (issue_id, college_id)).fetchone()
        if not row or not can_teacher_access_quiz(row["quiz_id"], teacher_id, college_id, "edit", db_path):
            raise PermissionError("Question issue not found or access denied.")
        conn.execute(
            """UPDATE question_issues
               SET status = ?, resolution = ?, resolved_by = ?, updated_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (status, resolution or None, teacher_id, issue_id),
        )
        if status in ("Resolved", "Closed"):
            conn.execute(
                """INSERT INTO user_notifications
                   (college_id, user_id, title, message, category, link_url)
                   VALUES (?, ?, 'Question issue updated', ?, 'question_issue', '/student/question-issues')""",
                (college_id, row["student_id"], "Your reported question has been reviewed."),
            )
        conn.commit()
    finally:
        conn.close()


def create_course_outcome(teacher_id, college_id, subject, outcome_code, description, target_percentage, db_path=None):
    subject = _text(subject, "Subject", 160)
    outcome_code = _text(outcome_code, "Outcome code", 40).upper()
    description = _text(description, "Outcome description", 1000)
    try:
        target_percentage = float(target_percentage)
    except (TypeError, ValueError):
        raise ValueError("Target percentage must be a number.")
    if not 0 <= target_percentage <= 100:
        raise ValueError("Target percentage must be between 0 and 100.")
    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute(
            """INSERT INTO course_outcomes
               (college_id, created_by, subject, outcome_code, description, target_percentage)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (college_id, teacher_id, subject, outcome_code, description, target_percentage),
        )
        conn.commit()
        return cursor.lastrowid
    except Exception as exc:
        if "UNIQUE" in str(exc).upper():
            raise ValueError("An outcome with this code already exists in the institution.")
        raise
    finally:
        conn.close()


def list_teacher_outcomes(teacher_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT co.*, COUNT(DISTINCT qom.question_id) AS mapped_questions,
                  COUNT(ans.id) AS answered_count,
                  ROUND(COALESCE(AVG(CASE WHEN ans.is_correct = 1 THEN 100.0 ELSE 0.0 END), 0), 1) AS attainment_percentage
           FROM course_outcomes co
           LEFT JOIN question_outcome_mappings qom ON qom.outcome_id = co.id
           LEFT JOIN questions qst ON qst.id = qom.question_id
           LEFT JOIN quizzes q ON q.id = qst.quiz_id
           LEFT JOIN answers ans ON ans.question_id = qst.id
           LEFT JOIN quiz_attempts qa ON qa.id = ans.attempt_id AND qa.status IN ('completed', 'timed_out')
           WHERE co.created_by = ? AND co.college_id = ?
           GROUP BY co.id ORDER BY co.subject, co.outcome_code""",
        (teacher_id, college_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def list_teacher_questions_for_outcomes(teacher_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT DISTINCT qst.id, qst.question, qst.topic, q.title AS quiz_title,
                  GROUP_CONCAT(co.outcome_code, ', ') AS outcome_codes
           FROM questions qst JOIN quizzes q ON q.id = qst.quiz_id
           LEFT JOIN quiz_collaborators qc
             ON qc.quiz_id = q.id AND qc.teacher_id = ? AND qc.college_id = ?
           LEFT JOIN question_outcome_mappings qom ON qom.question_id = qst.id
           LEFT JOIN course_outcomes co ON co.id = qom.outcome_id
           WHERE q.college_id = ? AND (q.created_by = ? OR qc.teacher_id IS NOT NULL)
           GROUP BY qst.id ORDER BY q.id DESC, qst.id""",
        (teacher_id, college_id, college_id, teacher_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def map_question_to_outcome(question_id, outcome_id, teacher_id, college_id, db_path=None):
    conn = get_db_connection(db_path)
    try:
        question = conn.execute("SELECT quiz_id FROM questions WHERE id = ?", (question_id,)).fetchone()
        outcome = conn.execute(
            "SELECT id FROM course_outcomes WHERE id = ? AND created_by = ? AND college_id = ?",
            (outcome_id, teacher_id, college_id),
        ).fetchone()
        if not question or not outcome or not can_teacher_access_quiz(question["quiz_id"], teacher_id, college_id, "edit", db_path):
            raise PermissionError("Question or course outcome not found, or access denied.")
        conn.execute("INSERT OR IGNORE INTO question_outcome_mappings (question_id, outcome_id) VALUES (?, ?)", (question_id, outcome_id))
        conn.commit()
    finally:
        conn.close()


def get_user_profile(user_id, db_path=None):
    conn = get_db_connection(db_path)
    row = conn.execute("SELECT id, username, email, full_name, role, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_user_profile(user_id, full_name, email, db_path=None):
    full_name = _text(full_name, "Full name", 160)
    email = _text(email, "Email", 254).lower()
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        raise ValueError("Enter a valid email address.")
    conn = get_db_connection(db_path)
    try:
        duplicate = conn.execute("SELECT id FROM users WHERE email = ? AND id <> ?", (email, user_id)).fetchone()
        if duplicate:
            raise ValueError("That email address is already in use.")
        conn.execute("UPDATE users SET full_name = ?, email = ? WHERE id = ?", (full_name, email, user_id))
        conn.commit()
    finally:
        conn.close()


def search_portal_records(user_id, college_id, role, query, db_path=None):
    """Returns only title-level records the current portal is allowed to discover."""
    query = _text(query, "Search", 80)
    term = f"%{query}%"
    conn = get_db_connection(db_path)
    try:
        results = []
        if role == "admin":
            rows = conn.execute(
                "SELECT id, title, subject FROM quizzes WHERE college_id = ? AND (title LIKE ? OR subject LIKE ?) ORDER BY id DESC LIMIT 8",
                (college_id, term, term),
            ).fetchall()
            results.extend({"label": row["title"], "detail": row["subject"] or "Assessment", "url": "/admin/quizzes"} for row in rows)
            people = conn.execute(
                "SELECT id, username, full_name, role FROM users WHERE college_id = ? AND (username LIKE ? OR full_name LIKE ?) LIMIT 8",
                (college_id, term, term),
            ).fetchall()
            results.extend({"label": row["full_name"] or row["username"], "detail": row["role"].replace("_", " ").title(), "url": "/admin/students" if row["role"] == "student" else "/admin/teachers"} for row in people)
        elif role in ("teacher", "assistant_teacher"):
            rows = conn.execute(
                """SELECT DISTINCT q.id, q.title, q.subject FROM quizzes q
                   LEFT JOIN quiz_collaborators qc ON qc.quiz_id = q.id AND qc.teacher_id = ? AND qc.college_id = ?
                   WHERE q.college_id = ? AND (q.created_by = ? OR qc.teacher_id IS NOT NULL)
                     AND (q.title LIKE ? OR q.subject LIKE ?) ORDER BY q.id DESC LIMIT 12""",
                (user_id, college_id, college_id, user_id, term, term),
            ).fetchall()
            results.extend({"label": row["title"], "detail": row["subject"] or "Assessment", "url": "/teacher/quizzes"} for row in rows)
        else:
            rows = conn.execute(
                """SELECT DISTINCT q.id, q.title, q.subject FROM quiz_attempts qa
                   JOIN quizzes q ON q.id = qa.quiz_id
                   WHERE qa.user_id = ? AND qa.college_id = ? AND (q.title LIKE ? OR q.subject LIKE ?)
                   ORDER BY qa.id DESC LIMIT 12""",
                (user_id, college_id, term, term),
            ).fetchall()
            results.extend({"label": row["title"], "detail": row["subject"] or "Attempted examination", "url": "/student/history"} for row in rows)
        return results[:16]
    finally:
        conn.close()
