"""
Teacher Portal Business Logic Service
QuizMaster — Online Examination Management System

Handles:
- Strict teacher ownership, collaborator permissions, and college tenant isolation
- Teacher dashboard KPIs, schedules, class rosters, and student examination histories
- Full quiz authoring, scheduling, randomization, attempt limits, and link/embed delivery
- Question authoring & editing across all 8 question types with media & safe embeds
- Live real-time examination monitoring and integrity event inspection
- Manual evaluation & partial mark adjustment for descriptive/file-upload/rubric items
- Class, subject, and question-level analytics & CSV reporting
- Teacher-to-teacher quiz collaboration and announcements
"""

import csv
import io
import json
import math
import secrets
from datetime import datetime
from werkzeug.security import generate_password_hash
from database import get_db_connection
from services.quiz_service import log_audit
from services.question_types import normalize_question_payload
from services.certificate_service import issue_certificate_if_eligible


# ==============================================================================
# AUTHORIZATION & TENANT ISOLATION HELPERS
# ==============================================================================
def can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="view", db_path=None):
    """
    Verifies quiz belongs to college_id AND requesting teacher is either creator
    or an authorized collaborator with the required permission level.
    """
    conn = get_db_connection(db_path)
    quiz = conn.execute("SELECT * FROM quizzes WHERE id = ? AND college_id = ?", (quiz_id, college_id)).fetchone()
    if not quiz:
        conn.close()
        return None

    if quiz["created_by"] == teacher_id:
        conn.close()
        return dict(quiz)

    collab = conn.execute("""
        SELECT permission FROM quiz_collaborators
        WHERE quiz_id = ? AND teacher_id = ? AND college_id = ?
    """, (quiz_id, teacher_id, college_id)).fetchone()
    conn.close()

    if not collab:
        return None

    perm = collab["permission"]
    if required_permission == "edit" and perm != "edit":
        return None
    if required_permission == "grade" and perm not in ("edit", "grade"):
        return None
    return dict(quiz)


def is_class_assigned_to_teacher(class_id, teacher_id, college_id, db_path=None):
    """Verifies that class_id exists in college_id and is assigned to teacher_id."""
    conn = get_db_connection(db_path)
    row = conn.execute("""
        SELECT tc.id FROM teacher_classes tc
        WHERE tc.class_id = ? AND tc.teacher_id = ? AND tc.college_id = ?
    """, (class_id, teacher_id, college_id)).fetchone()
    conn.close()
    return row is not None


# ==============================================================================
# TEACHER DASHBOARD & OVERVIEW
# ==============================================================================
def get_teacher_dashboard_kpis(teacher_id, college_id, db_path=None):
    """
    Computes dashboard analytics for a teacher's cockpit.
    Zero fabricated numbers; all queries aggregate actual relational records.
    """
    conn = get_db_connection(db_path)

    classes_row = conn.execute("""
        SELECT COUNT(DISTINCT class_id) AS total_classes
        FROM teacher_classes
        WHERE teacher_id = ? AND college_id = ?
    """, (teacher_id, college_id)).fetchone()
    total_classes = classes_row["total_classes"] if classes_row else 0

    students_row = conn.execute("""
        SELECT COUNT(DISTINCT se.student_id) AS total_students
        FROM student_enrollments se
        JOIN teacher_classes tc ON tc.class_id = se.class_id
        WHERE tc.teacher_id = ? AND tc.college_id = ?
    """, (teacher_id, college_id)).fetchone()
    total_students = students_row["total_students"] if students_row else 0

    quizzes = conn.execute("""
        SELECT DISTINCT q.id, q.title, q.is_published, q.start_time, q.end_time, q.duration, q.subject,
               cl.name AS class_name, cl.section AS class_section
        FROM quizzes q
        LEFT JOIN classes cl ON cl.id = q.class_id
        LEFT JOIN quiz_collaborators qc ON qc.quiz_id = q.id AND qc.teacher_id = ?
        WHERE q.college_id = ? AND (q.created_by = ? OR qc.teacher_id IS NOT NULL)
        ORDER BY q.id DESC
    """, (teacher_id, college_id, teacher_id)).fetchall()
    total_quizzes = len(quizzes)

    now_dt = datetime.now()
    active_exams = 0
    scheduled_exams = 0
    completed_exams = 0
    upcoming_schedule = []

    for q in quizzes:
        start_s = (q["start_time"] or "").replace("T", " ").strip()
        end_s = (q["end_time"] or "").replace("T", " ").strip()
        start_dt = end_dt = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            if start_s and not start_dt:
                try:
                    start_dt = datetime.strptime(start_s[:19], fmt)
                except ValueError:
                    pass
            if end_s and not end_dt:
                try:
                    end_dt = datetime.strptime(end_s[:19], fmt)
                except ValueError:
                    pass

        if end_dt and now_dt > end_dt:
            completed_exams += 1
        elif start_dt and now_dt < start_dt:
            scheduled_exams += 1
            upcoming_schedule.append(dict(q))
        elif q["is_published"]:
            active_exams += 1
            if start_dt:
                upcoming_schedule.append(dict(q))

    evals_row = conn.execute("""
        SELECT COUNT(DISTINCT qa.id) AS pending_evaluations
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        LEFT JOIN quiz_collaborators qc ON qc.quiz_id = q.id AND qc.teacher_id = ?
        WHERE q.college_id = ?
          AND (q.created_by = ? OR qc.permission IN ('edit', 'grade'))
          AND qa.needs_manual_evaluation = 1
    """, (teacher_id, college_id, teacher_id)).fetchone()
    pending_evaluations = evals_row["pending_evaluations"] if evals_row else 0

    avg_row = conn.execute("""
        SELECT ROUND(AVG(qa.percentage), 1) AS avg_score,
               COUNT(DISTINCT qa.id) AS total_attempts
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        LEFT JOIN quiz_collaborators qc ON qc.quiz_id = q.id AND qc.teacher_id = ?
        WHERE q.college_id = ?
          AND (q.created_by = ? OR qc.teacher_id IS NOT NULL)
          AND qa.status IN ('completed', 'timed_out')
    """, (teacher_id, college_id, teacher_id)).fetchone()
    avg_performance = avg_row["avg_score"] if (avg_row and avg_row["avg_score"] is not None) else 0.0
    total_completed_attempts = avg_row["total_attempts"] if avg_row else 0

    recent_activity = conn.execute("""
        SELECT qa.id, qa.user_id, u.username, u.full_name, q.title AS quiz_title,
               qa.score, qa.max_marks, qa.total_questions, qa.percentage, qa.status,
               qa.submitted_at, qa.needs_manual_evaluation, qa.is_guest, qa.guest_name
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        JOIN users u ON u.id = qa.user_id
        LEFT JOIN quiz_collaborators qc ON qc.quiz_id = q.id AND qc.teacher_id = ?
        WHERE q.college_id = ? AND (q.created_by = ? OR qc.teacher_id IS NOT NULL)
        ORDER BY qa.id DESC
        LIMIT 8
    """, (teacher_id, college_id, teacher_id)).fetchall()

    assigned_classes = conn.execute("""
        SELECT tc.id AS tc_id, tc.subject, cl.id AS class_id, cl.name AS class_name, cl.section,
               (SELECT COUNT(*) FROM student_enrollments se WHERE se.class_id = cl.id) AS enrolled_count
        FROM teacher_classes tc
        JOIN classes cl ON cl.id = tc.class_id
        WHERE tc.teacher_id = ? AND tc.college_id = ?
        ORDER BY cl.name ASC
    """, (teacher_id, college_id)).fetchall()

    conn.close()

    return {
        "total_classes": total_classes,
        "total_students": total_students,
        "total_quizzes": total_quizzes,
        "active_exams": active_exams,
        "scheduled_exams": scheduled_exams,
        "completed_exams": completed_exams,
        "pending_evaluations": pending_evaluations,
        "avg_performance": avg_performance,
        "total_completed_attempts": total_completed_attempts,
        "recent_activity": [dict(r) for r in recent_activity],
        "upcoming_schedule": upcoming_schedule[:5],
        "assigned_classes": [dict(c) for c in assigned_classes]
    }


def get_teacher_student_detail(student_id, teacher_id, college_id, db_path=None):
    """
    Fetches student profile and performance across teacher's exams.
    Enforces that student is enrolled in a class assigned to this teacher.
    """
    conn = get_db_connection(db_path)
    enrollment = conn.execute("""
        SELECT se.roll_number, cl.id AS class_id, cl.name AS class_name, cl.section
        FROM student_enrollments se
        JOIN teacher_classes tc ON tc.class_id = se.class_id
        JOIN classes cl ON cl.id = se.class_id
        WHERE se.student_id = ? AND tc.teacher_id = ? AND se.college_id = ?
        LIMIT 1
    """, (student_id, teacher_id, college_id)).fetchone()

    if not enrollment:
        conn.close()
        return None

    student = conn.execute("""
        SELECT id, username, full_name, email, status, created_at
        FROM users WHERE id = ? AND college_id = ?
    """, (student_id, college_id)).fetchone()
    if not student:
        conn.close()
        return None

    attempts = conn.execute("""
        SELECT qa.*, q.title AS quiz_title, q.subject, COALESCE(q.passing_marks, 40.0) AS passing_marks
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        WHERE qa.user_id = ? AND q.created_by = ? AND q.college_id = ?
        ORDER BY qa.id DESC
    """, (student_id, teacher_id, college_id)).fetchall()
    conn.close()

    completed = [a for a in attempts if a["status"] in ("completed", "timed_out")]
    avg_pct = round(sum(a["percentage"] for a in completed) / len(completed), 1) if completed else 0.0

    return {
        "student": dict(student),
        "enrollment": dict(enrollment),
        "attempts": [dict(a) for a in attempts],
        "avg_score": avg_pct,
        "completed_count": len(completed),
    }


# ==============================================================================
# TEACHER QUIZ MANAGEMENT
# ==============================================================================
def list_teacher_quizzes(teacher_id, college_id, db_path=None):
    """Lists all quizzes created by or shared with a teacher."""
    conn = get_db_connection(db_path)
    quizzes = conn.execute("""
        SELECT q.*, cl.name AS class_name, cl.section AS class_section,
               CASE WHEN q.created_by = ? THEN 'owner' ELSE COALESCE(qc.permission, 'view') END AS my_role,
               COUNT(DISTINCT quest.id) AS question_count,
               COUNT(DISTINCT qa.id) AS attempt_count,
               COALESCE(SUM(CASE WHEN qa.needs_manual_evaluation = 1 THEN 1 ELSE 0 END), 0) AS pending_evaluations
        FROM quizzes q
        LEFT JOIN classes cl ON cl.id = q.class_id
        LEFT JOIN questions quest ON quest.quiz_id = q.id
        LEFT JOIN quiz_attempts qa ON qa.quiz_id = q.id
        LEFT JOIN quiz_collaborators qc ON qc.quiz_id = q.id AND qc.teacher_id = ?
        WHERE q.college_id = ? AND (q.created_by = ? OR qc.teacher_id IS NOT NULL)
        GROUP BY q.id
        ORDER BY q.id DESC
    """, (teacher_id, teacher_id, college_id, teacher_id)).fetchall()
    conn.close()
    return quizzes


def get_teacher_quiz_detail(quiz_id, teacher_id, college_id, db_path=None):
    """Fetches quiz details ensuring teacher has view access within their college."""
    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="view", db_path=db_path)
    if not quiz:
        return None
    conn = get_db_connection(db_path)
    row = conn.execute("""
        SELECT q.*, cl.name AS class_name, cl.section AS class_section
        FROM quizzes q
        LEFT JOIN classes cl ON cl.id = q.class_id
        WHERE q.id = ? AND q.college_id = ?
    """, (quiz_id, college_id)).fetchone()
    conn.close()
    return dict(row) if row else None


def create_teacher_quiz(teacher_id, college_id, title, description, duration, class_id=None,
                        subject=None, passing_marks=40, total_marks=100, negative_marking=0,
                        shuffle_questions=0, randomize_answers=0, question_count_limit=0,
                        max_attempts=0, results_published=1, show_correct_answers=1,
                        allow_bookmark=1, allow_resit=1, resit_only_if_failed=0,
                        is_published=1, instructions=None, start_time=None, end_time=None,
                        access_mode="registered", access_password=None, allow_guest=0,
                        allow_embed=0, allowed_ips=None, tab_switch_warning=1, db_path=None):
    """Creates a new configured quiz scoped to teacher, college, and optional assigned class."""
    title = (title or "").strip()
    if not title:
        raise ValueError("Quiz title is required.")
    if duration is None or int(duration) < 1:
        raise ValueError("Duration must be at least 1 minute.")

    token = secrets.token_urlsafe(12)
    pw_hash = generate_password_hash(access_password.strip()) if access_password and access_password.strip() else None

    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO quizzes (
            title, description, duration, is_published, college_id, created_by,
            class_id, subject, passing_marks, total_marks, negative_marking,
            shuffle_questions, randomize_answers, question_count_limit, max_attempts,
            results_published, show_correct_answers, allow_bookmark, allow_resit,
            resit_only_if_failed, instructions, start_time, end_time,
            access_mode, access_token, access_password, allow_guest, allow_embed,
            allowed_ips, tab_switch_warning
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        title, (description or "").strip(), int(duration), 1 if is_published else 0,
        college_id, teacher_id,
        int(class_id) if class_id else None,
        (subject or "").strip() or None,
        float(passing_marks) if passing_marks not in (None, "") else 40.0,
        float(total_marks) if total_marks not in (None, "") else 100.0,
        1 if negative_marking else 0,
        1 if shuffle_questions else 0,
        1 if randomize_answers else 0,
        int(question_count_limit) if question_count_limit else 0,
        int(max_attempts) if max_attempts else 0,
        1 if results_published else 0,
        1 if show_correct_answers else 0,
        1 if allow_bookmark else 0,
        1 if allow_resit else 0,
        1 if resit_only_if_failed else 0,
        (instructions or "").strip() or None,
        start_time or None,
        end_time or None,
        access_mode if access_mode in ("registered", "link", "both") else "registered",
        token,
        pw_hash,
        1 if allow_guest else 0,
        1 if allow_embed else 0,
        (allowed_ips or "").strip() or None,
        1 if tab_switch_warning else 0,
    ))
    quiz_id = cursor.lastrowid
    conn.commit()
    conn.close()

    log_audit(teacher_id, f"Teacher #{teacher_id}", "CREATE_QUIZ", "quizzes", quiz_id,
              f"Teacher created quiz '{title}' for class #{class_id or 'all'}", db_path=db_path)
    return quiz_id


def update_teacher_quiz(quiz_id, teacher_id, college_id, title, description, duration,
                        class_id=None, subject=None, passing_marks=40, total_marks=100,
                        negative_marking=0, shuffle_questions=0, randomize_answers=0,
                        question_count_limit=0, max_attempts=0, results_published=1,
                        show_correct_answers=1, allow_bookmark=1, allow_resit=1,
                        resit_only_if_failed=0, is_published=None, instructions=None,
                        start_time=None, end_time=None, access_mode="registered",
                        access_password=None, clear_password=False, allow_guest=0,
                        allow_embed=0, allowed_ips=None, tab_switch_warning=1, db_path=None):
    """Updates an existing quiz after verifying teacher edit ownership."""
    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="edit", db_path=db_path)
    if not quiz:
        raise PermissionError("Quiz not found or you do not have edit permission.")

    title = (title or "").strip()
    if not title:
        raise ValueError("Quiz title is required.")
    if duration is None or int(duration) < 1:
        raise ValueError("Duration must be at least 1 minute.")

    pw_hash = quiz.get("access_password")
    if clear_password:
        pw_hash = None
    elif access_password and access_password.strip():
        pw_hash = generate_password_hash(access_password.strip())

    token = quiz.get("access_token") or secrets.token_urlsafe(12)
    pub_val = quiz["is_published"] if is_published is None else (1 if is_published else 0)

    conn = get_db_connection(db_path)
    conn.execute("""
        UPDATE quizzes
        SET title = ?, description = ?, duration = ?, class_id = ?, subject = ?,
            passing_marks = ?, total_marks = ?, negative_marking = ?,
            shuffle_questions = ?, randomize_answers = ?, question_count_limit = ?,
            max_attempts = ?, results_published = ?, show_correct_answers = ?,
            allow_bookmark = ?, allow_resit = ?, resit_only_if_failed = ?,
            is_published = ?, instructions = ?, start_time = ?, end_time = ?,
            access_mode = ?, access_token = ?, access_password = ?,
            allow_guest = ?, allow_embed = ?, allowed_ips = ?, tab_switch_warning = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ? AND college_id = ?
    """, (
        title, (description or "").strip(), int(duration),
        int(class_id) if class_id else None,
        (subject or "").strip() or None,
        float(passing_marks) if passing_marks not in (None, "") else 40.0,
        float(total_marks) if total_marks not in (None, "") else 100.0,
        1 if negative_marking else 0,
        1 if shuffle_questions else 0,
        1 if randomize_answers else 0,
        int(question_count_limit) if question_count_limit else 0,
        int(max_attempts) if max_attempts else 0,
        1 if results_published else 0,
        1 if show_correct_answers else 0,
        1 if allow_bookmark else 0,
        1 if allow_resit else 0,
        1 if resit_only_if_failed else 0,
        pub_val,
        (instructions or "").strip() or None,
        start_time or None,
        end_time or None,
        access_mode if access_mode in ("registered", "link", "both") else "registered",
        token,
        pw_hash,
        1 if allow_guest else 0,
        1 if allow_embed else 0,
        (allowed_ips or "").strip() or None,
        1 if tab_switch_warning else 0,
        quiz_id, college_id
    ))
    conn.commit()
    conn.close()


def delete_teacher_quiz(quiz_id, teacher_id, college_id, db_path=None):
    """Deletes a quiz strictly owned by the teacher in their college."""
    conn = get_db_connection(db_path)
    quiz = conn.execute("""
        SELECT id, title FROM quizzes WHERE id = ? AND created_by = ? AND college_id = ?
    """, (quiz_id, teacher_id, college_id)).fetchone()
    if not quiz:
        conn.close()
        raise PermissionError("Only the quiz owner can delete this examination.")

    conn.execute("DELETE FROM quizzes WHERE id = ?", (quiz_id,))
    conn.commit()
    conn.close()
    log_audit(teacher_id, f"Teacher #{teacher_id}", "DELETE_QUIZ", "quizzes", quiz_id,
              f"Teacher deleted quiz '{quiz['title']}'", db_path=db_path)


def toggle_teacher_quiz_publish(quiz_id, teacher_id, college_id, db_path=None):
    """Publishes or unpublishes a quiz."""
    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="edit", db_path=db_path)
    if not quiz:
        raise PermissionError("Quiz not found or edit access denied.")

    new_val = 0 if quiz["is_published"] == 1 else 1
    conn = get_db_connection(db_path)
    conn.execute("UPDATE quizzes SET is_published = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (new_val, quiz_id))
    conn.commit()
    conn.close()
    return new_val


def duplicate_quiz(quiz_id, teacher_id, college_id, db_path=None):
    """Duplicates an authorized quiz and all of its questions (all 8 types) as a draft."""
    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="view", db_path=db_path)
    if not quiz:
        raise PermissionError("Quiz not found or not accessible in your institution.")

    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    new_title = f"{quiz['title']} (Copy)"
    new_token = secrets.token_urlsafe(12)
    cursor.execute("""
        INSERT INTO quizzes (
            title, description, duration, is_published, college_id, created_by,
            class_id, subject, passing_marks, total_marks, negative_marking,
            shuffle_questions, randomize_answers, question_count_limit, max_attempts,
            results_published, show_correct_answers, allow_bookmark, allow_resit,
            resit_only_if_failed, instructions, access_mode, access_token,
            allow_guest, allow_embed, tab_switch_warning
        ) VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        new_title, quiz["description"], quiz["duration"],
        college_id, teacher_id, quiz["class_id"], quiz["subject"],
        quiz.get("passing_marks", 40.0), quiz.get("total_marks", 100.0), quiz.get("negative_marking", 0),
        quiz.get("shuffle_questions", 0), quiz.get("randomize_answers", 0),
        quiz.get("question_count_limit", 0), quiz.get("max_attempts", 0),
        quiz.get("results_published", 1), quiz.get("show_correct_answers", 1),
        quiz.get("allow_bookmark", 1), quiz.get("allow_resit", 1),
        quiz.get("resit_only_if_failed", 0), quiz.get("instructions"),
        quiz.get("access_mode", "registered"), new_token,
        quiz.get("allow_guest", 0), quiz.get("allow_embed", 0), quiz.get("tab_switch_warning", 1)
    ))
    new_quiz_id = cursor.lastrowid

    questions = cursor.execute("SELECT * FROM questions WHERE quiz_id = ? ORDER BY id ASC", (quiz_id,)).fetchall()
    for q in questions:
        cursor.execute("""
            INSERT INTO questions (
                quiz_id, question, option_a, option_b, option_c, option_d,
                correct_answer, explanation, question_type, marks, negative_marks,
                topic, difficulty, rubric, accepted_answers, matching_pairs_json,
                media_path, media_type, embed_url, partial_credit, case_sensitive
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            new_quiz_id, q["question"], q["option_a"], q["option_b"], q["option_c"], q["option_d"],
            q["correct_answer"], q["explanation"], q["question_type"], q["marks"], q["negative_marks"],
            q["topic"], q["difficulty"], q["rubric"], q["accepted_answers"], q["matching_pairs_json"],
            q["media_path"], q["media_type"], q["embed_url"], q["partial_credit"], q["case_sensitive"]
        ))

    conn.commit()
    conn.close()
    return new_quiz_id


# ==============================================================================
# ASSIGNMENTS & COLLABORATION
# ==============================================================================
def get_quiz_assignments_and_collaborators(quiz_id, teacher_id, college_id, db_path=None):
    """Returns class/student assignments and peer teacher collaborators for a quiz."""
    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="view", db_path=db_path)
    if not quiz:
        raise PermissionError("Quiz access denied.")

    conn = get_db_connection(db_path)
    assignments = conn.execute("""
        SELECT qa.*, cl.name AS class_name, cl.section AS class_section,
               u.username AS student_username, u.full_name AS student_name
        FROM quiz_assignments qa
        LEFT JOIN classes cl ON cl.id = qa.class_id
        LEFT JOIN users u ON u.id = qa.student_id
        WHERE qa.quiz_id = ? AND qa.college_id = ?
        ORDER BY qa.id DESC
    """, (quiz_id, college_id)).fetchall()

    collaborators = conn.execute("""
        SELECT qc.*, u.username, u.full_name, u.email
        FROM quiz_collaborators qc
        JOIN users u ON u.id = qc.teacher_id
        WHERE qc.quiz_id = ? AND qc.college_id = ?
        ORDER BY qc.id ASC
    """, (quiz_id, college_id)).fetchall()

    peer_teachers = conn.execute("""
        SELECT id, username, full_name, email
        FROM users
        WHERE college_id = ? AND role IN ('teacher', 'assistant_teacher') AND id != ?
        ORDER BY full_name ASC
    """, (college_id, teacher_id)).fetchall()

    college_students = conn.execute("""
        SELECT u.id, u.username, u.full_name, cl.name AS class_name, cl.section
        FROM users u
        LEFT JOIN student_enrollments se ON se.student_id = u.id
        LEFT JOIN classes cl ON cl.id = se.class_id
        WHERE u.college_id = ? AND u.role = 'student'
        ORDER BY u.username ASC
    """, (college_id,)).fetchall()

    conn.close()
    return {
        "assignments": [dict(a) for a in assignments],
        "collaborators": [dict(c) for c in collaborators],
        "peer_teachers": [dict(p) for p in peer_teachers],
        "students": [dict(s) for s in college_students],
    }


def assign_quiz_target(quiz_id, teacher_id, college_id, class_id=None, student_id=None, due_date=None, db_path=None):
    """Assigns a quiz to a specific class or individual student."""
    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="edit", db_path=db_path)
    if not quiz:
        raise PermissionError("Edit permission required to assign examination.")

    if not class_id and not student_id:
        raise ValueError("Select a target class or student.")

    conn = get_db_connection(db_path)
    conn.execute("""
        INSERT INTO quiz_assignments (college_id, quiz_id, class_id, student_id, assigned_by, due_date)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (college_id, quiz_id, int(class_id) if class_id else None, int(student_id) if student_id else None,
          teacher_id, due_date or None))
    conn.commit()
    conn.close()


def remove_quiz_assignment(assignment_id, quiz_id, teacher_id, college_id, db_path=None):
    """Removes a quiz assignment."""
    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="edit", db_path=db_path)
    if not quiz:
        raise PermissionError("Edit permission required.")

    conn = get_db_connection(db_path)
    conn.execute("DELETE FROM quiz_assignments WHERE id = ? AND quiz_id = ? AND college_id = ?",
                 (assignment_id, quiz_id, college_id))
    conn.commit()
    conn.close()


def add_quiz_collaborator(quiz_id, owner_id, college_id, collaborator_id, permission="edit", db_path=None):
    """Shares a quiz with a peer teacher or assistant teacher in the same college."""
    conn = get_db_connection(db_path)
    quiz = conn.execute("SELECT id, created_by FROM quizzes WHERE id = ? AND college_id = ?", (quiz_id, college_id)).fetchone()
    if not quiz or quiz["created_by"] != owner_id:
        conn.close()
        raise PermissionError("Only the quiz creator can manage collaborators.")

    peer = conn.execute("SELECT id FROM users WHERE id = ? AND college_id = ? AND role IN ('teacher', 'assistant_teacher')",
                        (collaborator_id, college_id)).fetchone()
    if not peer:
        conn.close()
        raise ValueError("Selected teacher does not belong to your institution.")

    perm = permission if permission in ("view", "edit", "grade") else "edit"
    conn.execute("""
        INSERT INTO quiz_collaborators (college_id, quiz_id, teacher_id, permission, added_by)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(quiz_id, teacher_id) DO UPDATE SET permission = excluded.permission
    """, (college_id, quiz_id, collaborator_id, perm, owner_id))
    conn.commit()
    conn.close()


def remove_quiz_collaborator(quiz_id, owner_id, college_id, collaborator_id, db_path=None):
    """Removes a collaborator from a quiz."""
    conn = get_db_connection(db_path)
    quiz = conn.execute("SELECT id, created_by FROM quizzes WHERE id = ? AND college_id = ?", (quiz_id, college_id)).fetchone()
    if not quiz or quiz["created_by"] != owner_id:
        conn.close()
        raise PermissionError("Only the quiz creator can remove collaborators.")

    conn.execute("DELETE FROM quiz_collaborators WHERE quiz_id = ? AND teacher_id = ? AND college_id = ?",
                 (quiz_id, collaborator_id, college_id))
    conn.commit()
    conn.close()


# ==============================================================================
# QUESTION AUTHORING (ALL 8 TYPES + MEDIA + EMBEDS)
# ==============================================================================
def add_teacher_question(quiz_id, teacher_id, college_id, question_text, question_type="mcq",
                         marks=1.0, negative_marks=0.0, option_a="", option_b="",
                         option_c="", option_d="", correct_answer="", accepted_answers="",
                         matching_pairs_raw="", explanation="", rubric="",
                         topic="", difficulty="medium", partial_credit=1, case_sensitive=0,
                         media_path=None, media_type=None, embed_url=None, db_path=None):
    """Adds a validated question (supporting all 8 formats) to a teacher-editable quiz."""
    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="edit", db_path=db_path)
    if not quiz:
        raise PermissionError("Access denied: Quiz does not belong to you or your institution.")

    norm = normalize_question_payload(
        question_text=question_text,
        question_type=question_type,
        marks=marks,
        negative_marks=negative_marks,
        option_a=option_a,
        option_b=option_b,
        option_c=option_c,
        option_d=option_d,
        correct_answer=correct_answer,
        accepted_answers=accepted_answers,
        matching_pairs_raw=matching_pairs_raw,
        explanation=explanation,
        rubric=rubric,
        topic=topic,
        difficulty=difficulty,
        partial_credit=partial_credit,
        case_sensitive=case_sensitive,
        media_path=media_path,
        media_type=media_type,
        embed_url=embed_url,
    )

    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO questions (
            quiz_id, question, option_a, option_b, option_c, option_d,
            correct_answer, explanation, question_type, marks, negative_marks,
            topic, difficulty, rubric, accepted_answers, matching_pairs_json,
            media_path, media_type, embed_url, partial_credit, case_sensitive
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        quiz_id, norm["question"], norm["option_a"], norm["option_b"], norm["option_c"], norm["option_d"],
        norm["correct_answer"], norm["explanation"], norm["question_type"], norm["marks"], norm["negative_marks"],
        norm["topic"], norm["difficulty"], norm["rubric"], norm["accepted_answers"], norm["matching_pairs_json"],
        norm["media_path"], norm["media_type"], norm["embed_url"], norm["partial_credit"], norm["case_sensitive"]
    ))
    q_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return q_id


def update_teacher_question(question_id, teacher_id, college_id, question_text, question_type="mcq",
                            marks=1.0, negative_marks=0.0, option_a="", option_b="",
                            option_c="", option_d="", correct_answer="", accepted_answers="",
                            matching_pairs_raw="", explanation="", rubric="",
                            topic="", difficulty="medium", partial_credit=1, case_sensitive=0,
                            media_path=None, media_type=None, embed_url=None, db_path=None):
    """Updates an existing question after verifying teacher edit permission."""
    conn = get_db_connection(db_path)
    row = conn.execute("""
        SELECT qst.*, q.college_id
        FROM questions qst
        JOIN quizzes q ON q.id = qst.quiz_id
        WHERE qst.id = ? AND q.college_id = ?
    """, (question_id, college_id)).fetchone()
    conn.close()

    if not row:
        raise PermissionError("Question not found or access denied.")

    quiz = can_teacher_access_quiz(row["quiz_id"], teacher_id, college_id, required_permission="edit", db_path=db_path)
    if not quiz:
        raise PermissionError("You do not have edit permission on this quiz.")

    final_media_path = media_path if media_path is not None else row["media_path"]
    final_media_type = media_type if media_type is not None else row["media_type"]

    norm = normalize_question_payload(
        question_text=question_text,
        question_type=question_type,
        marks=marks,
        negative_marks=negative_marks,
        option_a=option_a,
        option_b=option_b,
        option_c=option_c,
        option_d=option_d,
        correct_answer=correct_answer,
        accepted_answers=accepted_answers,
        matching_pairs_raw=matching_pairs_raw,
        explanation=explanation,
        rubric=rubric,
        topic=topic,
        difficulty=difficulty,
        partial_credit=partial_credit,
        case_sensitive=case_sensitive,
        media_path=final_media_path,
        media_type=final_media_type,
        embed_url=embed_url,
    )

    conn = get_db_connection(db_path)
    conn.execute("""
        UPDATE questions
        SET question = ?, option_a = ?, option_b = ?, option_c = ?, option_d = ?,
            correct_answer = ?, explanation = ?, question_type = ?, marks = ?, negative_marks = ?,
            topic = ?, difficulty = ?, rubric = ?, accepted_answers = ?, matching_pairs_json = ?,
            media_path = ?, media_type = ?, embed_url = ?, partial_credit = ?, case_sensitive = ?
        WHERE id = ?
    """, (
        norm["question"], norm["option_a"], norm["option_b"], norm["option_c"], norm["option_d"],
        norm["correct_answer"], norm["explanation"], norm["question_type"], norm["marks"], norm["negative_marks"],
        norm["topic"], norm["difficulty"], norm["rubric"], norm["accepted_answers"], norm["matching_pairs_json"],
        norm["media_path"], norm["media_type"], norm["embed_url"], norm["partial_credit"], norm["case_sensitive"],
        question_id
    ))
    conn.commit()
    conn.close()
    return row["quiz_id"]


def delete_teacher_question(question_id, teacher_id, college_id, db_path=None):
    """Deletes a question after verifying BOTH quiz edit ownership AND college isolation."""
    conn = get_db_connection(db_path)
    q = conn.execute("""
        SELECT qst.id, qst.quiz_id, q.created_by, q.college_id
        FROM questions qst
        JOIN quizzes q ON q.id = qst.quiz_id
        WHERE qst.id = ? AND q.college_id = ?
    """, (question_id, college_id)).fetchone()

    if not q:
        conn.close()
        raise PermissionError("Question not found or access denied.")

    quiz = can_teacher_access_quiz(q["quiz_id"], teacher_id, college_id, required_permission="edit", db_path=db_path)
    if not quiz:
        conn.close()
        raise PermissionError("Access denied: You do not own this examination.")

    conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
    conn.commit()
    conn.close()


# ==============================================================================
# LIVE EXAM MONITORING & INTEGRITY LOGS
# ==============================================================================
def get_live_exam_monitor(quiz_id, teacher_id, college_id, db_path=None):
    """
    Returns real-time status of all students assigned to take the quiz,
    including integrity events / tab switches.
    """
    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="view", db_path=db_path)
    if not quiz:
        raise PermissionError("Quiz not found or access denied.")

    conn = get_db_connection(db_path)
    quiz_full = conn.execute("""
        SELECT q.*, cl.name AS class_name, cl.section AS class_section
        FROM quizzes q
        LEFT JOIN classes cl ON cl.id = q.class_id
        WHERE q.id = ? AND q.college_id = ?
    """, (quiz_id, college_id)).fetchone()

    class_id = quiz_full["class_id"]

    if class_id:
        students = conn.execute("""
            SELECT u.id AS student_id, u.username, u.full_name, u.email, se.roll_number,
                   qa.id AS attempt_id, qa.status AS attempt_status, qa.started_at,
                   qa.submitted_at, qa.score, qa.max_marks, qa.total_questions, qa.percentage,
                   qa.submission_latency_ms, qa.duration_taken_seconds,
                   qa.needs_manual_evaluation, COALESCE(qa.tab_switch_count, 0) AS tab_switch_count
            FROM student_enrollments se
            JOIN users u ON u.id = se.student_id
            LEFT JOIN quiz_attempts qa ON qa.id = (
                SELECT id FROM quiz_attempts WHERE user_id = u.id AND quiz_id = ? ORDER BY id DESC LIMIT 1
            )
            WHERE se.class_id = ?
            ORDER BY se.roll_number ASC, u.username ASC
        """, (quiz_id, class_id)).fetchall()
    else:
        students = conn.execute("""
            SELECT u.id AS student_id, u.username, u.full_name, u.email, NULL AS roll_number,
                   qa.id AS attempt_id, qa.status AS attempt_status, qa.started_at,
                   qa.submitted_at, qa.score, qa.max_marks, qa.total_questions, qa.percentage,
                   qa.submission_latency_ms, qa.duration_taken_seconds,
                   qa.needs_manual_evaluation, COALESCE(qa.tab_switch_count, 0) AS tab_switch_count
            FROM users u
            LEFT JOIN quiz_attempts qa ON qa.id = (
                SELECT id FROM quiz_attempts WHERE user_id = u.id AND quiz_id = ? ORDER BY id DESC LIMIT 1
            )
            WHERE u.college_id = ? AND u.role = 'student'
            ORDER BY u.username ASC
        """, (quiz_id, college_id)).fetchall()

    guest_attempts = conn.execute("""
        SELECT id AS attempt_id, guest_name, guest_email, status AS attempt_status,
               started_at, submitted_at, score, max_marks, total_questions, percentage,
               submission_latency_ms, needs_manual_evaluation, COALESCE(tab_switch_count, 0) AS tab_switch_count
        FROM quiz_attempts
        WHERE quiz_id = ? AND is_guest = 1
        ORDER BY id DESC
    """, (quiz_id,)).fetchall()

    conn.close()

    total_assigned = len(students)
    not_started = sum(1 for s in students if not s["attempt_status"])
    in_progress = sum(1 for s in students if s["attempt_status"] == "in_progress")
    submitted = sum(1 for s in students if s["attempt_status"] == "completed")
    timed_out = sum(1 for s in students if s["attempt_status"] == "timed_out")

    return {
        "quiz": dict(quiz_full),
        "students": [dict(s) for s in students],
        "guest_attempts": [dict(g) for g in guest_attempts],
        "metrics": {
            "total_assigned": total_assigned,
            "not_started": not_started,
            "in_progress": in_progress,
            "submitted": submitted,
            "timed_out": timed_out
        }
    }


# ==============================================================================
# MANUAL EVALUATION & MARK ADJUSTMENTS
# ==============================================================================
def get_pending_evaluations(teacher_id, college_id, db_path=None):
    """Lists attempts requiring manual grading on teacher's quizzes."""
    conn = get_db_connection(db_path)
    attempts = conn.execute("""
        SELECT qa.id, qa.user_id, u.username, u.full_name, u.email,
               qa.is_guest, qa.guest_name, qa.guest_email,
               q.id AS quiz_id, q.title AS quiz_title, qa.submitted_at,
               qa.score AS current_score, qa.max_marks, qa.total_questions, qa.percentage,
               cl.name AS class_name, cl.section AS class_section
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        JOIN users u ON u.id = qa.user_id
        LEFT JOIN classes cl ON cl.id = q.class_id
        LEFT JOIN quiz_collaborators qc ON qc.quiz_id = q.id AND qc.teacher_id = ?
        WHERE q.college_id = ?
          AND (q.created_by = ? OR qc.permission IN ('edit', 'grade'))
          AND qa.needs_manual_evaluation = 1
        ORDER BY qa.submitted_at ASC
    """, (teacher_id, college_id, teacher_id)).fetchall()
    conn.close()
    return attempts


def get_attempt_for_evaluation(attempt_id, teacher_id, college_id, db_path=None):
    """Retrieves full student answers and rubrics after verifying teacher grade permission."""
    conn = get_db_connection(db_path)
    attempt = conn.execute("""
        SELECT qa.*, q.title AS quiz_title, q.description AS quiz_description,
               q.passing_marks, q.results_published, q.created_by AS quiz_owner,
               u.username, u.full_name, u.email
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        JOIN users u ON u.id = qa.user_id
        WHERE qa.id = ? AND q.college_id = ?
    """, (attempt_id, college_id)).fetchone()

    if not attempt:
        conn.close()
        raise ValueError("Attempt record not found.")

    quiz_access = can_teacher_access_quiz(attempt["quiz_id"], teacher_id, college_id, required_permission="grade", db_path=db_path)
    if not quiz_access:
        conn.close()
        raise PermissionError("Access denied: You do not have grading access to this examination.")

    review_rows = conn.execute("""
        SELECT
            qst.id AS question_id,
            qst.question,
            COALESCE(qst.question_type, 'mcq') AS question_type,
            COALESCE(qst.marks, 1.0) AS max_marks,
            qst.correct_answer,
            qst.accepted_answers,
            qst.matching_pairs_json,
            qst.explanation,
            qst.rubric,
            ans.selected_answer,
            ans.descriptive_answer,
            ans.response_json,
            ans.uploaded_file_path,
            ans.uploaded_file_name,
            ans.is_correct,
            COALESCE(ans.awarded_marks, 0.0) AS awarded_marks,
            ans.feedback
        FROM questions qst
        LEFT JOIN answers ans
            ON ans.question_id = qst.id AND ans.attempt_id = ?
        WHERE qst.quiz_id = ?
        ORDER BY qst.id ASC
    """, (attempt_id, attempt["quiz_id"])).fetchall()

    integrity_logs = conn.execute("""
        SELECT * FROM exam_integrity_logs WHERE attempt_id = ? ORDER BY id DESC LIMIT 20
    """, (attempt_id,)).fetchall()

    conn.close()

    # Respect subset question_order_json if present
    selected_order = None
    if attempt["question_order_json"]:
        try:
            selected_order = [int(x) for x in json.loads(attempt["question_order_json"])]
        except Exception:
            selected_order = None
    if selected_order:
        rmap = {r["question_id"]: r for r in review_rows}
        filtered_rows = [rmap[qid] for qid in selected_order if qid in rmap]
    else:
        filtered_rows = list(review_rows)

    return {
        "attempt": dict(attempt),
        "review": [dict(r) for r in filtered_rows],
        "integrity_logs": [dict(l) for l in integrity_logs]
    }


def save_manual_evaluation(attempt_id, teacher_id, college_id, evaluation_payload, overall_feedback="", db_path=None):
    """
    Persists manual scores, score adjustments, and per-question feedback,
    recalculates overall attempt score/percentage/pass status, marks attempt graded,
    and issues certificate if passing criteria are met.
    """
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    attempt = cursor.execute("""
        SELECT qa.id, qa.quiz_id, qa.total_questions, qa.max_marks, qa.question_order_json,
               COALESCE(q.passing_marks, 40.0) AS passing_marks, q.college_id
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        WHERE qa.id = ? AND q.college_id = ?
    """, (attempt_id, college_id)).fetchone()

    if not attempt:
        conn.close()
        raise ValueError("Attempt not found.")

    quiz_access = can_teacher_access_quiz(attempt["quiz_id"], teacher_id, college_id, required_permission="grade", db_path=db_path)
    if not quiz_access:
        conn.close()
        raise PermissionError("Access denied: You are not authorized to grade this attempt.")

    for q_id_str, data in (evaluation_payload or {}).items():
        q_id = int(q_id_str)
        awarded = float(data.get("awarded_marks", 0.0))
        fb = (data.get("feedback") or "").strip()

        # Check answer exists; if missing (edge case), insert it
        ans_exists = cursor.execute("""
            SELECT id FROM answers WHERE attempt_id = ? AND question_id = ?
        """, (attempt_id, q_id)).fetchone()

        if ans_exists:
            cursor.execute("""
                UPDATE answers
                SET awarded_marks = ?, feedback = ?, is_correct = CASE WHEN ? > 0 THEN 1 ELSE 0 END
                WHERE attempt_id = ? AND question_id = ?
            """, (awarded, fb, awarded, attempt_id, q_id))
        else:
            cursor.execute("""
                INSERT INTO answers (attempt_id, question_id, is_correct, awarded_marks, feedback)
                VALUES (?, ?, CASE WHEN ? > 0 THEN 1 ELSE 0 END, ?, ?)
            """, (attempt_id, q_id, awarded, awarded, fb))

    total_row = cursor.execute("""
        SELECT COALESCE(SUM(awarded_marks), 0.0) AS total_score
        FROM answers
        WHERE attempt_id = ?
    """, (attempt_id,)).fetchone()
    total_score = round(float(total_row["total_score"] if total_row else 0.0), 2)

    # Calculate max_marks for this attempt
    max_marks = float(attempt["max_marks"] or 0.0)
    if max_marks <= 0:
        if attempt["question_order_json"]:
            try:
                q_ids = [int(x) for x in json.loads(attempt["question_order_json"])]
                if q_ids:
                    ph = ",".join("?" for _ in q_ids)
                    max_row = cursor.execute(
                        f"SELECT COALESCE(SUM(COALESCE(marks, 1.0)), 0.0) AS m FROM questions WHERE id IN ({ph})",
                        q_ids
                    ).fetchone()
                    max_marks = float(max_row["m"]) if max_row else 0.0
            except Exception:
                pass
        if max_marks <= 0:
            max_row = cursor.execute("""
                SELECT COALESCE(SUM(COALESCE(marks, 1.0)), COUNT(id)) AS max_marks
                FROM questions WHERE quiz_id = ?
            """, (attempt["quiz_id"],)).fetchone()
            max_marks = float(max_row["max_marks"]) if max_row and max_row["max_marks"] > 0 else 1.0

    percentage = round((max(0.0, total_score) / max_marks) * 100.0, 2)
    passing_marks = float(attempt["passing_marks"] or 40.0)
    passed = 1 if percentage >= passing_marks else 0
    clean_total = int(total_score) if total_score.is_integer() else total_score

    cursor.execute("""
        UPDATE quiz_attempts
        SET score = ?, max_marks = ?, percentage = ?, needs_manual_evaluation = 0,
            evaluated_by = ?, evaluated_at = CURRENT_TIMESTAMP,
            teacher_feedback = ?, passed = ?
        WHERE id = ?
    """, (clean_total, max_marks, percentage, teacher_id, (overall_feedback or "").strip(), passed, attempt_id))

    conn.commit()
    conn.close()

    log_audit(teacher_id, f"Teacher #{teacher_id}", "MANUAL_EVALUATION", "quiz_attempts", attempt_id,
              f"Graded attempt #{attempt_id}: {clean_total}/{max_marks} ({percentage}%)", db_path=db_path)

    issue_certificate_if_eligible(attempt_id, db_path=db_path)


def toggle_quiz_publish_results(quiz_id, teacher_id, college_id, db_path=None):
    """Toggles whether evaluated results are visible to students, triggering certificates when published."""
    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="edit", db_path=db_path)
    if not quiz:
        raise PermissionError("Quiz not found or edit access denied.")

    new_val = 0 if quiz["results_published"] == 1 else 1
    conn = get_db_connection(db_path)
    conn.execute("UPDATE quizzes SET results_published = ? WHERE id = ?", (new_val, quiz_id))
    conn.commit()

    if new_val == 1:
        # Check completed attempts that may now qualify for a certificate
        att_rows = conn.execute("""
            SELECT id FROM quiz_attempts
            WHERE quiz_id = ? AND status IN ('completed', 'timed_out') AND needs_manual_evaluation = 0
        """, (quiz_id,)).fetchall()
        conn.close()
        for r in att_rows:
            issue_certificate_if_eligible(r["id"], db_path=db_path)
    else:
        conn.close()

    return new_val


# ==============================================================================
# CLASS PERFORMANCE ANALYTICS & RESULTS REPORTING
# ==============================================================================
def get_class_analytics(teacher_id, college_id, class_id=None, db_path=None):
    """
    Computes rigorous analytics from real attempt records:
    - Score distribution tiers, pass/fail stats, highest/lowest/average scores
    - Subject performance breakdown
    - Question-wise accuracy & hardest questions
    - Students needing academic intervention (<50% average)
    """
    conn = get_db_connection(db_path)

    base_where = """
        WHERE q.created_by = ? AND q.college_id = ? AND qa.status IN ('completed', 'timed_out')
    """
    params = [teacher_id, college_id]
    if class_id:
        base_where += " AND q.class_id = ?"
        params.append(class_id)

    dist_row = conn.execute(f"""
        SELECT
            COALESCE(SUM(CASE WHEN qa.percentage >= 80 THEN 1 ELSE 0 END), 0) AS tier_distinction,
            COALESCE(SUM(CASE WHEN qa.percentage >= 60 AND qa.percentage < 80 THEN 1 ELSE 0 END), 0) AS tier_first_class,
            COALESCE(SUM(CASE WHEN qa.percentage >= 40 AND qa.percentage < 60 THEN 1 ELSE 0 END), 0) AS tier_pass,
            COALESCE(SUM(CASE WHEN qa.percentage < 40 THEN 1 ELSE 0 END), 0) AS tier_fail,
            COALESCE(SUM(CASE WHEN qa.percentage >= COALESCE(q.passing_marks, 40.0) THEN 1 ELSE 0 END), 0) AS passed_count,
            COALESCE(SUM(CASE WHEN qa.percentage < COALESCE(q.passing_marks, 40.0) THEN 1 ELSE 0 END), 0) AS failed_count,
            COUNT(qa.id) AS total_attempts,
            ROUND(COALESCE(AVG(qa.percentage), 0.0), 1) AS avg_percentage,
            ROUND(COALESCE(MAX(qa.percentage), 0.0), 1) AS highest_percentage,
            ROUND(COALESCE(MIN(qa.percentage), 0.0), 1) AS lowest_percentage
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        {base_where}
    """, params).fetchone()

    subject_perf = conn.execute(f"""
        SELECT COALESCE(NULLIF(TRIM(q.subject), ''), 'General') AS subject_name,
               COUNT(qa.id) AS attempts_count,
               ROUND(AVG(qa.percentage), 1) AS avg_pct
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        {base_where}
        GROUP BY subject_name
        ORDER BY avg_pct DESC
    """, params).fetchall()

    q_where = "WHERE q.created_by = ? AND q.college_id = ?"
    q_params = [teacher_id, college_id]
    if class_id:
        q_where += " AND q.class_id = ?"
        q_params.append(class_id)

    hardest_questions = conn.execute(f"""
        SELECT qst.id, qst.question, COALESCE(qst.question_type, 'mcq') AS question_type,
               q.title AS quiz_title,
               COUNT(ans.id) AS total_answered,
               SUM(CASE WHEN ans.is_correct = 1 THEN 1 ELSE 0 END) AS correct_answers,
               ROUND((CAST(SUM(CASE WHEN ans.is_correct = 1 THEN 1 ELSE 0 END) AS FLOAT) / MAX(1, COUNT(ans.id))) * 100.0, 1) AS accuracy_pct
        FROM questions qst
        JOIN quizzes q ON q.id = qst.quiz_id
        JOIN answers ans ON ans.question_id = qst.id
        {q_where}
        GROUP BY qst.id
        HAVING total_answered > 0
        ORDER BY accuracy_pct ASC, total_answered DESC
        LIMIT 8
    """, q_params).fetchall()

    support_students = conn.execute(f"""
        SELECT u.id, u.username, u.full_name, u.email,
               COUNT(qa.id) AS attempts_count,
               ROUND(AVG(qa.percentage), 1) AS avg_score
        FROM users u
        JOIN quiz_attempts qa ON qa.user_id = u.id
        JOIN quizzes q ON q.id = qa.quiz_id
        {base_where} AND COALESCE(qa.is_guest, 0) = 0
        GROUP BY u.id
        HAVING avg_score < 50.0
        ORDER BY avg_score ASC
        LIMIT 10
    """, params).fetchall()

    topic_mastery = conn.execute(f"""
        SELECT COALESCE(NULLIF(TRIM(qst.topic), ''), 'Unclassified') AS topic,
               COUNT(ans.id) AS response_count,
               ROUND(
                   (CAST(SUM(CASE WHEN ans.is_correct = 1 THEN 1 ELSE 0 END) AS FLOAT)
                   / MAX(1, COUNT(ans.id))) * 100.0, 1
               ) AS mastery_percentage
        FROM questions qst
        JOIN quizzes q ON q.id = qst.quiz_id
        JOIN answers ans ON ans.question_id = qst.id
        JOIN quiz_attempts qa ON qa.id = ans.attempt_id
        {q_where} AND qa.status IN ('completed', 'timed_out')
        GROUP BY topic
        ORDER BY mastery_percentage ASC, response_count DESC
    """, q_params).fetchall()

    timing = conn.execute(f"""
        SELECT COUNT(qa.id) AS finalized_attempts,
               SUM(CASE WHEN qa.status = 'completed' THEN 1 ELSE 0 END) AS completed_attempts,
               SUM(CASE WHEN qa.status = 'timed_out' THEN 1 ELSE 0 END) AS timed_out_attempts,
               ROUND(AVG(NULLIF(qa.duration_taken_seconds, 0)), 1) AS average_completion_seconds
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        {base_where}
    """, params).fetchone()
    coverage_rows = conn.execute(f"""
        SELECT qst.id, qst.question, q.title AS quiz_title,
               COUNT(DISTINCT qa.id) AS eligible_attempts,
               COUNT(ans.id) AS answered_count,
               SUM(CASE WHEN ans.is_correct = 1 THEN 1 ELSE 0 END) AS correct_answers
        FROM questions qst
        JOIN quizzes q ON q.id = qst.quiz_id
        LEFT JOIN quiz_attempts qa ON qa.quiz_id = q.id AND qa.status IN ('completed', 'timed_out')
        LEFT JOIN answers ans ON ans.question_id = qst.id AND ans.attempt_id = qa.id
        {q_where}
        GROUP BY qst.id
        HAVING eligible_attempts > 0
    """, q_params).fetchall()
    response_rows = conn.execute(f"""
        SELECT ans.question_id, ans.is_correct, qa.percentage
        FROM answers ans
        JOIN quiz_attempts qa ON qa.id = ans.attempt_id
        JOIN quizzes q ON q.id = qa.quiz_id
        {q_where} AND qa.status IN ('completed', 'timed_out')
    """, q_params).fetchall()

    response_sets = {}
    for row in response_rows:
        response_sets.setdefault(row["question_id"], []).append((float(row["percentage"] or 0), bool(row["is_correct"])))
    question_diagnostics = []
    for row in coverage_rows:
        eligible = int(row["eligible_attempts"] or 0)
        answered = int(row["answered_count"] or 0)
        correct = int(row["correct_answers"] or 0)
        responses = response_sets.get(row["id"], [])
        discrimination = None
        if len(responses) >= 10:
            ordered = sorted(responses, key=lambda item: item[0])
            group_size = max(1, math.ceil(len(ordered) * 0.27))
            bottom = ordered[:group_size]
            top = ordered[-group_size:]
            discrimination = round((sum(item[1] for item in top) / len(top)) - (sum(item[1] for item in bottom) / len(bottom)), 2)
        question_diagnostics.append({
            "id": row["id"], "question": row["question"], "quiz_title": row["quiz_title"],
            "eligible_attempts": eligible, "answered_count": answered,
            "unanswered_count": max(0, eligible - answered),
            "answer_rate": round((answered / eligible) * 100, 1) if eligible else None,
            "accuracy_pct": round((correct / answered) * 100, 1) if answered else None,
            "difficulty_index": round(correct / answered, 2) if answered else None,
            "discrimination_index": discrimination,
            "sufficient_discrimination_sample": len(responses) >= 10,
        })
    question_diagnostics.sort(key=lambda item: (item["accuracy_pct"] is None, item["accuracy_pct"] if item["accuracy_pct"] is not None else 101, -item["answered_count"]))

    conn.close()

    return {
        "distribution": dict(dist_row) if dist_row else {
            "tier_distinction": 0, "tier_first_class": 0, "tier_pass": 0, "tier_fail": 0,
            "passed_count": 0, "failed_count": 0, "total_attempts": 0,
            "avg_percentage": 0.0, "highest_percentage": 0.0, "lowest_percentage": 0.0
        },
        "subject_performance": [dict(s) for s in subject_perf],
        "hardest_questions": [dict(q) for q in hardest_questions],
        "support_students": [dict(s) for s in support_students],
        "topic_mastery": [dict(topic) for topic in topic_mastery],
        "timing": dict(timing) if timing else {"finalized_attempts": 0, "completed_attempts": 0, "timed_out_attempts": 0, "average_completion_seconds": None},
        "question_diagnostics": question_diagnostics[:12],
    }


def get_teacher_results_report(teacher_id, college_id, quiz_id=None, class_id=None, student_id=None, db_path=None):
    """Fetches filterable examination results across teacher's quizzes."""
    conn = get_db_connection(db_path)
    sql = """
        SELECT qa.id AS attempt_id, qa.user_id, qa.quiz_id, qa.score, qa.max_marks,
               qa.total_questions, qa.percentage, qa.status, qa.submitted_at,
               qa.needs_manual_evaluation, qa.is_guest, qa.guest_name, qa.guest_email,
               qa.passed,
               q.title AS quiz_title, q.subject, COALESCE(q.passing_marks, 40.0) AS passing_marks,
               cl.name AS class_name, cl.section AS class_section,
               u.username, u.full_name, u.email
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        JOIN users u ON u.id = qa.user_id
        LEFT JOIN classes cl ON cl.id = q.class_id
        LEFT JOIN quiz_collaborators qc ON qc.quiz_id = q.id AND qc.teacher_id = ?
        WHERE q.college_id = ? AND (q.created_by = ? OR qc.teacher_id IS NOT NULL)
    """
    params = [teacher_id, college_id, teacher_id]
    if quiz_id:
        sql += " AND q.id = ?"
        params.append(int(quiz_id))
    if class_id:
        sql += " AND q.class_id = ?"
        params.append(int(class_id))
    if student_id:
        sql += " AND qa.user_id = ?"
        params.append(int(student_id))

    sql += " ORDER BY qa.id DESC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def export_teacher_results_csv(teacher_id, college_id, quiz_id=None, class_id=None, db_path=None):
    """Exports filtered examination results to CSV."""
    rows = get_teacher_results_report(teacher_id, college_id, quiz_id=quiz_id, class_id=class_id, db_path=db_path)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Attempt ID", "Candidate Name", "Username / Guest Email", "Exam Title",
        "Subject", "Class", "Score", "Max Marks", "Percentage (%)", "Passed",
        "Status", "Needs Grading", "Submitted At"
    ])
    for r in rows:
        name = r["guest_name"] if r["is_guest"] and r["guest_name"] else (r["full_name"] or r["username"])
        ident = r["guest_email"] if r["is_guest"] and r["guest_email"] else r["email"]
        cls_label = f"{r['class_name']} ({r['class_section']})" if r["class_name"] else "Campus-Wide"
        writer.writerow([
            r["attempt_id"], name, ident, r["quiz_title"], r["subject"] or "General",
            cls_label, r["score"], r["max_marks"] or r["total_questions"], r["percentage"],
            "Yes" if r["passed"] else "No", r["status"],
            "Yes" if r["needs_manual_evaluation"] else "No", r["submitted_at"] or ""
        ])
    return output.getvalue()
