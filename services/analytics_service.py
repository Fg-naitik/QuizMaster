"""Role-scoped academic analytics calculated from persisted assessment data."""

import math
from datetime import date

from database import get_db_connection


FINAL_ATTEMPT_STATES = ("completed", "timed_out")


def _round(value, digits=1):
    return round(float(value), digits) if value is not None else None


def _percentage_summary(values):
    if not values:
        return {
            "attempts": 0, "average": None, "highest": None, "lowest": None,
            "median": None, "standard_deviation": None,
        }
    ordered = sorted(float(value) for value in values)
    midpoint = len(ordered) // 2
    median = ordered[midpoint] if len(ordered) % 2 else (ordered[midpoint - 1] + ordered[midpoint]) / 2
    mean = sum(ordered) / len(ordered)
    deviation = math.sqrt(sum((item - mean) ** 2 for item in ordered) / len(ordered)) if len(ordered) > 1 else 0.0
    return {
        "attempts": len(ordered), "average": _round(mean), "highest": _round(max(ordered)),
        "lowest": _round(min(ordered)), "median": _round(median), "standard_deviation": _round(deviation),
    }


def normalize_admin_analytics_filters(raw_filters):
    """Validate the single filter contract used by Admin analytics and reports."""
    result = {"start_date": "", "end_date": "", "department_id": None, "class_id": None, "subject": ""}
    for field in ("start_date", "end_date"):
        value = str(raw_filters.get(field) or "").strip()
        if value:
            try:
                date.fromisoformat(value)
            except ValueError as exc:
                raise ValueError("Dates must use the YYYY-MM-DD format.") from exc
        result[field] = value
    if result["start_date"] and result["end_date"] and result["start_date"] > result["end_date"]:
        raise ValueError("Start date cannot be after end date.")
    for field in ("department_id", "class_id"):
        value = str(raw_filters.get(field) or "").strip()
        if not value:
            continue
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Select a valid academic filter.") from exc
        if parsed < 1:
            raise ValueError("Select a valid academic filter.")
        result[field] = parsed
    result["subject"] = str(raw_filters.get("subject") or "").strip()[:160]
    return result


def get_admin_filter_options(college_id, db_path=None):
    """Return actual filter choices restricted to the active institution."""
    conn = get_db_connection(db_path)
    departments = conn.execute("SELECT id, name FROM departments WHERE college_id = ? ORDER BY name", (college_id,)).fetchall()
    classes = conn.execute("SELECT id, name, section FROM classes WHERE college_id = ? ORDER BY name, section", (college_id,)).fetchall()
    subjects = conn.execute("""
        SELECT DISTINCT TRIM(subject) AS subject FROM quizzes
        WHERE college_id = ? AND NULLIF(TRIM(subject), '') IS NOT NULL ORDER BY subject
    """, (college_id,)).fetchall()
    conn.close()
    return {
        "departments": [dict(row) for row in departments],
        "classes": [dict(row) for row in classes],
        "subjects": [row["subject"] for row in subjects],
    }


def _admin_attempt_scope(college_id, filters):
    """Build a parameterized source relation for aggregate and report queries."""
    clauses = [
        "q.college_id = ?", "qa.status IN ('completed', 'timed_out')", "COALESCE(qa.is_guest, 0) = 0",
    ]
    params = [college_id]
    if filters["start_date"]:
        clauses.append("date(qa.submitted_at) >= date(?)")
        params.append(filters["start_date"])
    if filters["end_date"]:
        clauses.append("date(qa.submitted_at) <= date(?)")
        params.append(filters["end_date"])
    if filters["department_id"]:
        clauses.append("d.id = ?")
        params.append(filters["department_id"])
    if filters["class_id"]:
        clauses.append("q.class_id = ?")
        params.append(filters["class_id"])
    if filters["subject"]:
        clauses.append("q.subject = ?")
        params.append(filters["subject"])
    return """
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        LEFT JOIN classes cl ON cl.id = q.class_id
        LEFT JOIN courses co ON co.id = cl.course_id
        LEFT JOIN departments d ON d.id = co.department_id
        WHERE """ + " AND ".join(clauses), params


def get_admin_academic_analytics(college_id, filters=None, db_path=None):
    """Return filtered institutional aggregates without exposing answer data."""
    filters = normalize_admin_analytics_filters(filters or {})
    conn = get_db_connection(db_path)
    scope, params = _admin_attempt_scope(college_id, filters)
    attempt_rows = conn.execute("""
        SELECT qa.quiz_id, qa.user_id, qa.percentage, qa.status, qa.submitted_at,
               q.passing_marks, q.is_published
    """ + scope, params).fetchall()
    scores = [row["percentage"] for row in attempt_rows if row["percentage"] is not None]
    summary = _percentage_summary(scores)
    summary["passed"] = sum(1 for row in attempt_rows if row["percentage"] is not None and row["percentage"] >= (row["passing_marks"] or 40.0))
    summary["failed"] = max(0, summary["attempts"] - summary["passed"])
    summary["pass_rate"] = _round((summary["passed"] / summary["attempts"]) * 100) if summary["attempts"] else None

    subject_rows = conn.execute("""
        SELECT COALESCE(NULLIF(TRIM(q.subject), ''), 'General') AS label,
               COUNT(qa.id) AS attempts, ROUND(AVG(qa.percentage), 1) AS average,
               ROUND(MAX(qa.percentage), 1) AS highest, ROUND(MIN(qa.percentage), 1) AS lowest
    """ + scope + " GROUP BY label ORDER BY average DESC, label ASC", params).fetchall()
    class_rows = conn.execute("""
        SELECT COALESCE(cl.name || CASE WHEN COALESCE(cl.section, '') <> '' THEN ' — ' || cl.section ELSE '' END, 'Unassigned') AS label,
               COUNT(qa.id) AS attempts, ROUND(AVG(qa.percentage), 1) AS average
    """ + scope + " GROUP BY label ORDER BY average DESC, label ASC", params).fetchall()
    department_rows = conn.execute("""
        SELECT COALESCE(d.name, 'Unassigned') AS label, COUNT(qa.id) AS attempts,
               ROUND(AVG(qa.percentage), 1) AS average
    """ + scope + " GROUP BY label ORDER BY average DESC, label ASC", params).fetchall()
    teacher_scope = scope.replace(
        "LEFT JOIN classes cl", "JOIN users teacher ON teacher.id = q.created_by\n        LEFT JOIN classes cl", 1
    )
    teacher_rows = conn.execute("""
        SELECT COALESCE(NULLIF(TRIM(teacher.full_name), ''), teacher.username) AS label,
               COUNT(DISTINCT q.id) AS quizzes, COUNT(qa.id) AS attempts,
               ROUND(AVG(qa.percentage), 1) AS average
    """ + teacher_scope + " AND teacher.college_id = ? AND teacher.role IN ('teacher', 'assistant_teacher') GROUP BY teacher.id ORDER BY quizzes DESC, label ASC", [*params, college_id]).fetchall()
    trend_rows = conn.execute("""
        SELECT substr(qa.submitted_at, 1, 7) AS label, COUNT(qa.id) AS attempts,
               COUNT(DISTINCT qa.user_id) AS participants, ROUND(AVG(qa.percentage), 1) AS average
    """ + scope + " AND qa.submitted_at IS NOT NULL GROUP BY label ORDER BY label DESC LIMIT 12", params).fetchall()
    exam_rows = conn.execute("""
        SELECT q.title AS label, COALESCE(NULLIF(TRIM(q.subject), ''), 'General') AS subject,
               COUNT(qa.id) AS attempts, ROUND(AVG(qa.percentage), 1) AS average,
               ROUND(100.0 * SUM(CASE WHEN qa.percentage >= COALESCE(q.passing_marks, 40.0) THEN 1 ELSE 0 END) / COUNT(qa.id), 1) AS pass_rate
    """ + scope + " GROUP BY q.id ORDER BY average DESC, attempts DESC, q.title ASC LIMIT 20", params).fetchall()
    registered = conn.execute("""
        SELECT SUM(CASE WHEN role = 'student' THEN 1 ELSE 0 END) AS students,
               SUM(CASE WHEN role IN ('teacher', 'assistant_teacher') THEN 1 ELSE 0 END) AS teachers
        FROM users WHERE college_id = ?
    """, (college_id,)).fetchone()
    conn.close()
    summary["registered_students"] = registered["students"] or 0
    summary["registered_teachers"] = registered["teachers"] or 0
    summary["completed_examinations"] = len({row["quiz_id"] for row in attempt_rows})
    summary["active_examinations"] = len({row["quiz_id"] for row in attempt_rows if row["is_published"]})
    return {
        "summary": summary,
        "subjects": [dict(row) for row in subject_rows],
        "classes": [dict(row) for row in class_rows],
        "departments": [dict(row) for row in department_rows],
        "teachers": [dict(row) for row in teacher_rows],
        "trend": [dict(row) for row in reversed(trend_rows)],
        "examinations": [dict(row) for row in exam_rows],
        "filters": filters,
    }


def get_student_performance_analytics(student_id, college_id, db_path=None):
    """Return the requesting student's published-result aggregates only."""
    conn = get_db_connection(db_path)
    attempts = conn.execute("""
        SELECT qa.id, qa.percentage, qa.submitted_at, q.title, q.subject, q.passing_marks
        FROM quiz_attempts qa JOIN quizzes q ON q.id = qa.quiz_id
        WHERE qa.user_id = ? AND qa.college_id = ? AND qa.status IN ('completed', 'timed_out')
          AND COALESCE(q.results_published, 0) = 1
        ORDER BY qa.submitted_at DESC, qa.id DESC
    """, (student_id, college_id)).fetchall()
    scores = [row["percentage"] for row in attempts if row["percentage"] is not None]
    summary = _percentage_summary(scores)
    summary["passed"] = sum(1 for row in attempts if row["percentage"] is not None and row["percentage"] >= (row["passing_marks"] or 40.0))
    summary["pass_rate"] = _round((summary["passed"] / summary["attempts"]) * 100) if summary["attempts"] else None

    subject_rows = conn.execute("""
        SELECT COALESCE(NULLIF(TRIM(q.subject), ''), 'General') AS label, COUNT(qa.id) AS attempts,
               ROUND(AVG(qa.percentage), 1) AS average
        FROM quiz_attempts qa JOIN quizzes q ON q.id = qa.quiz_id
        WHERE qa.user_id = ? AND qa.college_id = ? AND qa.status IN ('completed', 'timed_out')
          AND COALESCE(q.results_published, 0) = 1
        GROUP BY label ORDER BY average DESC, label ASC
    """, (student_id, college_id)).fetchall()
    topic_rows = conn.execute("""
        SELECT NULLIF(TRIM(qst.topic), '') AS label, COUNT(ans.id) AS responses,
               ROUND(AVG(CASE WHEN COALESCE(qst.marks, 0) > 0 THEN (COALESCE(ans.awarded_marks, 0) * 100.0 / qst.marks) END), 1) AS average
        FROM answers ans JOIN quiz_attempts qa ON qa.id = ans.attempt_id
        JOIN quizzes q ON q.id = qa.quiz_id JOIN questions qst ON qst.id = ans.question_id
        WHERE qa.user_id = ? AND qa.college_id = ? AND qa.status IN ('completed', 'timed_out')
          AND COALESCE(q.results_published, 0) = 1 AND NULLIF(TRIM(qst.topic), '') IS NOT NULL
        GROUP BY label ORDER BY average DESC, label ASC
    """, (student_id, college_id)).fetchall()
    trend_rows = conn.execute("""
        SELECT substr(qa.submitted_at, 1, 7) AS label, COUNT(qa.id) AS attempts,
               ROUND(AVG(qa.percentage), 1) AS average
        FROM quiz_attempts qa JOIN quizzes q ON q.id = qa.quiz_id
        WHERE qa.user_id = ? AND qa.college_id = ? AND qa.status IN ('completed', 'timed_out')
          AND COALESCE(q.results_published, 0) = 1 AND qa.submitted_at IS NOT NULL
        GROUP BY label ORDER BY label DESC LIMIT 12
    """, (student_id, college_id)).fetchall()
    conn.close()
    recent_scores = [float(row["percentage"]) for row in attempts if row["percentage"] is not None]
    improvement = None
    if len(recent_scores) >= 4:
        recent_window = recent_scores[:min(3, len(recent_scores))]
        prior_window = recent_scores[3:6]
        if prior_window:
            improvement = _round((sum(recent_window) / len(recent_window)) - (sum(prior_window) / len(prior_window)))
    topics = [dict(row) for row in topic_rows]
    sufficient_topics = [row for row in topics if row["responses"] >= 3 and row["average"] is not None]
    return {
        "summary": summary,
        "subjects": [dict(row) for row in subject_rows],
        "topics": topics,
        "strong_topics": sorted((row for row in sufficient_topics if row["average"] >= 60), key=lambda row: row["average"], reverse=True)[:3],
        "weak_topics": sorted((row for row in sufficient_topics if row["average"] < 60), key=lambda row: row["average"])[:3],
        "trend": [dict(row) for row in reversed(trend_rows)],
        "recent_change": improvement,
        "recent": [dict(row) for row in attempts[:10]],
    }
