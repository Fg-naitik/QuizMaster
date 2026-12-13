"""
Administrative Routes & Assessment Management

Features:
- Administrative KPI dashboard
- Full Quiz CRUD (Create, Read, Update, Delete, Toggle Publish)
- Full Question CRUD with option validation and explanations
- Student account oversight & attempts monitoring
- Detailed attempt inspection and CSV export
- System audit log inspector
"""

import secrets
from urllib.parse import urlencode, urlparse

from flask import Blueprint, render_template, request, redirect, url_for, session, flash, Response
from routes.auth import admin_required
from database import get_db_connection
from services.quiz_service import (
    get_available_quizzes, get_quiz_by_id, create_quiz, update_quiz, delete_quiz,
    toggle_quiz_publish, get_questions_for_admin, add_question, get_question_by_id,
    update_question, delete_question, get_all_attempts_for_admin, get_attempt_detail
)
from services.reporting_service import export_attempts_to_csv
from services.analytics_service import (
    get_admin_academic_analytics, get_admin_filter_options, normalize_admin_analytics_filters,
)
from services.engagement_service import get_feedback_analytics
from services.export_service import export_csv, export_pdf, export_xlsx


admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


# ==============================================================================
# ADMIN DASHBOARD
# ==============================================================================
def _admin_college_scope():
    """Returns the active institution scope for the administrator session."""
    return session.get("college_id", 1)


@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    """Admin KPI overview and recent assessment activity scoped by college."""
    college_id = _admin_college_scope()
    conn = get_db_connection()

    if college_id is not None:
        quiz_count = conn.execute("SELECT COUNT(*) AS count FROM quizzes WHERE college_id = ?", (college_id,)).fetchone()["count"]
        question_count = conn.execute("""
            SELECT COUNT(*) AS count FROM questions qst
            JOIN quizzes q ON q.id = qst.quiz_id
            WHERE q.college_id = ?
        """, (college_id,)).fetchone()["count"]
        student_count = conn.execute("SELECT COUNT(*) AS count FROM users WHERE role = 'student' AND college_id = ?", (college_id,)).fetchone()["count"]
        attempt_count = conn.execute("SELECT COUNT(*) AS count FROM quiz_attempts WHERE college_id = ?", (college_id,)).fetchone()["count"]
        avg_score = conn.execute("SELECT AVG(percentage) AS avg_s FROM quiz_attempts WHERE status = 'completed' AND college_id = ?", (college_id,)).fetchone()["avg_s"] or 0.0
        recent_attempts = conn.execute("""
            SELECT qa.*, q.title AS quiz_title, u.username
            FROM quiz_attempts qa
            JOIN quizzes q ON q.id = qa.quiz_id
            JOIN users u ON u.id = qa.user_id
            WHERE q.college_id = ?
            ORDER BY qa.id DESC
            LIMIT 6
        """, (college_id,)).fetchall()
    else:
        quiz_count = conn.execute("SELECT COUNT(*) AS count FROM quizzes").fetchone()["count"]
        question_count = conn.execute("SELECT COUNT(*) AS count FROM questions").fetchone()["count"]
        student_count = conn.execute("SELECT COUNT(*) AS count FROM users WHERE role = 'student'").fetchone()["count"]
        attempt_count = conn.execute("SELECT COUNT(*) AS count FROM quiz_attempts").fetchone()["count"]
        avg_score = conn.execute("SELECT AVG(percentage) AS avg_s FROM quiz_attempts WHERE status = 'completed'").fetchone()["avg_s"] or 0.0
        recent_attempts = conn.execute("""
            SELECT qa.*, q.title AS quiz_title, u.username
            FROM quiz_attempts qa
            JOIN quizzes q ON q.id = qa.quiz_id
            JOIN users u ON u.id = qa.user_id
            ORDER BY qa.id DESC
            LIMIT 6
        """).fetchall()

    conn.close()

    return render_template(
        "admin/dashboard.html",
        quiz_count=quiz_count,
        question_count=question_count,
        student_count=student_count,
        attempt_count=attempt_count,
        avg_score=round(float(avg_score), 1),
        recent_attempts=recent_attempts
    )


@admin_bp.route("/analytics")
@admin_required
def analytics():
    """Institutional academic analytics derived from final attempt records."""
    college_id = _admin_college_scope()
    try:
        filters = _admin_reporting_filters()
    except ValueError as exc:
        flash(str(exc), "error")
        filters = normalize_admin_analytics_filters({})
    return render_template(
        "admin/analytics.html",
        analytics=get_admin_academic_analytics(college_id, filters=filters),
        filter_options=get_admin_filter_options(college_id),
        filter_query=_filter_query(filters),
    )


def _admin_report_table(records):
    headers = ["Attempt ID", "Student", "Email", "Examination", "Score", "Maximum", "Percentage", "Status", "Submitted"]
    rows = [
        [
            row["id"], row["username"], row["email"], row["quiz_title"], row["score"],
            row["max_marks"], row["percentage"], row["status"], row["submitted_at"],
        ]
        for row in records
    ]
    return headers, rows


def _admin_reporting_filters():
    """Read the shared validated filter set used for Admin reports and analytics."""
    return normalize_admin_analytics_filters(request.args)


def _filter_query(filters):
    return urlencode({key: value for key, value in filters.items() if value not in (None, "")})


@admin_bp.route("/reports")
@admin_required
def reports():
    """Administrative reports center with export formats backed by scoped attempts."""
    college_id = _admin_college_scope()
    try:
        filters = _admin_reporting_filters()
    except ValueError as exc:
        flash(str(exc), "error")
        filters = normalize_admin_analytics_filters({})
    records = get_all_attempts_for_admin(college_id=college_id, **filters)
    return render_template(
        "admin/reports.html", records=records[:100], total_records=len(records), filters=filters,
        filter_options=get_admin_filter_options(college_id), filter_query=_filter_query(filters),
    )


@admin_bp.route("/reports/export/<report_format>")
@admin_required
def export_reports(report_format):
    try:
        filters = _admin_reporting_filters()
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("admin.reports"))
    records = get_all_attempts_for_admin(college_id=_admin_college_scope(), **filters)
    headers, rows = _admin_report_table(records)
    if report_format == "csv":
        content, mimetype, filename = export_csv(headers, rows), "text/csv", "quizmaster-administrative-report.csv"
    elif report_format == "xlsx":
        content, mimetype, filename = export_xlsx(headers, rows, "Administrative report"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "quizmaster-administrative-report.xlsx"
    elif report_format == "pdf":
        content, mimetype, filename = export_pdf("QuizMaster administrative report", headers, rows), "application/pdf", "quizmaster-administrative-report.pdf"
    else:
        flash("Unsupported report format.", "error")
        return redirect(url_for("admin.reports"))
    return Response(content, mimetype=mimetype, headers={"Content-Disposition": f"attachment; filename={filename}"})


@admin_bp.route("/feedback")
@admin_required
def feedback():
    """Institutional feedback analytics without exposing internal quality records to students."""
    return render_template("admin/feedback.html", feedback=get_feedback_analytics(_admin_college_scope()))


# ==============================================================================
# QUIZ MANAGEMENT (CRUD)
# ==============================================================================
@admin_bp.route("/quizzes")
@admin_required
def manage_quizzes():
    """List all quizzes with question count, attempt count, and controls."""
    quizzes = get_available_quizzes(published_only=False, college_id=_admin_college_scope())
    return render_template("admin/manage_quizzes.html", quizzes=quizzes)


@admin_bp.route("/quizzes/create", methods=["GET", "POST"])
@admin_required
def create_quiz_view():
    """Create a new assessment."""
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        duration = request.form.get("duration", type=int)
        is_published = 1 if request.form.get("is_published") == "1" else 0
        college_id = session.get("college_id") or 1

        try:
            quiz_id = create_quiz(
                title=title,
                description=description,
                duration=duration,
                is_published=is_published,
                user_id=session["user_id"],
                username=session["username"],
                college_id=college_id
            )
            flash(f"Quiz '{title}' created successfully! You can now add questions.", "success")
            return redirect(url_for("admin.manage_questions", quiz_id=quiz_id))
        except ValueError as e:
            flash(str(e), "error")
            return render_template("admin/create_quiz.html", title=title, description=description, duration=duration)

    return render_template("admin/create_quiz.html")


@admin_bp.route("/quizzes/<int:quiz_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_quiz(quiz_id):
    """Edit existing quiz metadata and publication status."""
    college_id = _admin_college_scope()
    quiz = get_quiz_by_id(quiz_id, college_id=college_id)
    if not quiz:
        flash("Quiz not found.", "error")
        return redirect(url_for("admin.manage_quizzes"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        duration = request.form.get("duration", type=int)
        is_published = 1 if request.form.get("is_published") == "1" else 0

        try:
            update_quiz(
                quiz_id=quiz_id,
                title=title,
                description=description,
                duration=duration,
                is_published=is_published,
                user_id=session["user_id"],
                username=session["username"],
                college_id=college_id
            )
            flash("Quiz updated successfully.", "success")
            return redirect(url_for("admin.manage_quizzes"))
        except ValueError as e:
            flash(str(e), "error")

    return render_template("admin/edit_quiz.html", quiz=quiz)


@admin_bp.route("/quizzes/<int:quiz_id>/delete", methods=["POST"])
@admin_required
def delete_quiz_view(quiz_id):
    """Delete a quiz and its questions/attempts safely."""
    try:
        delete_quiz(quiz_id, user_id=session["user_id"], username=session["username"], college_id=_admin_college_scope())
        flash("Quiz and associated questions deleted successfully.", "success")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("admin.manage_quizzes"))


@admin_bp.route("/quizzes/<int:quiz_id>/toggle-publish", methods=["POST"])
@admin_required
def toggle_publish(quiz_id):
    """Toggles quiz publication status."""
    try:
        new_status = toggle_quiz_publish(quiz_id, user_id=session["user_id"], username=session["username"], college_id=_admin_college_scope())
        status_text = "published" if new_status == 1 else "unpublished"
        flash(f"Quiz successfully {status_text}.", "success")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("admin.manage_quizzes"))


# ==============================================================================
# QUESTION MANAGEMENT (CRUD)
# ==============================================================================
@admin_bp.route("/quizzes/<int:quiz_id>/questions")
@admin_required
def manage_questions(quiz_id):
    """View and manage all questions within a specific quiz."""
    quiz = get_quiz_by_id(quiz_id, college_id=_admin_college_scope())
    if not quiz:
        flash("Quiz not found.", "error")
        return redirect(url_for("admin.manage_quizzes"))

    questions = get_questions_for_admin(quiz_id)
    return render_template("admin/manage_questions.html", quiz=quiz, questions=questions)


@admin_bp.route("/quizzes/<int:quiz_id>/questions/add", methods=["GET", "POST"])
@admin_required
def add_question_view(quiz_id):
    """Add a new MCQ to a quiz."""
    quiz = get_quiz_by_id(quiz_id, college_id=_admin_college_scope())
    if not quiz:
        flash("Quiz not found.", "error")
        return redirect(url_for("admin.manage_quizzes"))

    if request.method == "POST":
        question = request.form.get("question", "")
        option_a = request.form.get("option_a", "")
        option_b = request.form.get("option_b", "")
        option_c = request.form.get("option_c", "")
        option_d = request.form.get("option_d", "")
        correct_answer = request.form.get("correct_answer", "")
        explanation = request.form.get("explanation", "")

        try:
            add_question(
                quiz_id=quiz_id,
                question=question,
                option_a=option_a,
                option_b=option_b,
                option_c=option_c,
                option_d=option_d,
                correct_answer=correct_answer,
                explanation=explanation,
                user_id=session["user_id"],
                username=session["username"]
            )
            flash("Question added successfully!", "success")
            if request.form.get("action") == "save_and_add_another":
                return redirect(url_for("admin.add_question_view", quiz_id=quiz_id))
            return redirect(url_for("admin.manage_questions", quiz_id=quiz_id))
        except ValueError as e:
            flash(str(e), "error")
            return render_template(
                "admin/add_question.html",
                quiz=quiz,
                question=question,
                option_a=option_a,
                option_b=option_b,
                option_c=option_c,
                option_d=option_d,
                correct_answer=correct_answer,
                explanation=explanation
            )

    return render_template("admin/add_question.html", quiz=quiz)


@admin_bp.route("/questions/<int:question_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_question_view(question_id):
    """Edit an existing MCQ."""
    question = get_question_by_id(question_id)
    if not question:
        flash("Question not found.", "error")
        return redirect(url_for("admin.manage_quizzes"))

    quiz = get_quiz_by_id(question["quiz_id"])

    if request.method == "POST":
        q_text = request.form.get("question", "")
        option_a = request.form.get("option_a", "")
        option_b = request.form.get("option_b", "")
        option_c = request.form.get("option_c", "")
        option_d = request.form.get("option_d", "")
        correct_answer = request.form.get("correct_answer", "")
        explanation = request.form.get("explanation", "")

        try:
            update_question(
                question_id=question_id,
                question=q_text,
                option_a=option_a,
                option_b=option_b,
                option_c=option_c,
                option_d=option_d,
                correct_answer=correct_answer,
                explanation=explanation,
                user_id=session["user_id"],
                username=session["username"]
            )
            flash("Question updated successfully.", "success")
            return redirect(url_for("admin.manage_questions", quiz_id=question["quiz_id"]))
        except ValueError as e:
            flash(str(e), "error")

    return render_template("admin/edit_question.html", question=question, quiz=quiz)


@admin_bp.route("/questions/<int:question_id>/delete", methods=["POST"])
@admin_required
def delete_question_view(question_id):
    """Delete an MCQ from a quiz."""
    question = get_question_by_id(question_id)
    if not question:
        flash("Question not found.", "error")
        return redirect(url_for("admin.manage_quizzes"))

    quiz_id = question["quiz_id"]
    delete_question(question_id, user_id=session["user_id"], username=session["username"])
    flash("Question deleted successfully.", "success")
    return redirect(url_for("admin.manage_questions", quiz_id=quiz_id))


# ==============================================================================
# STUDENTS & ATTEMPTS
# ==============================================================================
@admin_bp.route("/students")
@admin_required
def students():
    """List of all registered students within institution with participation stats."""
    college_id = _admin_college_scope()
    conn = get_db_connection()
    if college_id is not None:
        student_list = conn.execute("""
            SELECT u.id, u.username, u.email, u.full_name, u.created_at,
                   COUNT(qa.id) AS attempt_count,
                   AVG(CASE WHEN qa.status = 'completed' THEN qa.percentage ELSE NULL END) AS avg_percentage
            FROM users u
            LEFT JOIN quiz_attempts qa ON qa.user_id = u.id
            WHERE u.role = 'student' AND u.college_id = ?
            GROUP BY u.id
            ORDER BY u.created_at DESC
        """, (college_id,)).fetchall()
    else:
        student_list = conn.execute("""
            SELECT u.id, u.username, u.email, u.full_name, u.created_at,
                   COUNT(qa.id) AS attempt_count,
                   AVG(CASE WHEN qa.status = 'completed' THEN qa.percentage ELSE NULL END) AS avg_percentage
            FROM users u
            LEFT JOIN quiz_attempts qa ON qa.user_id = u.id
            WHERE u.role = 'student'
            GROUP BY u.id
            ORDER BY u.created_at DESC
        """).fetchall()
    conn.close()
    return render_template("admin/students.html", students=student_list)


@admin_bp.route("/attempts")
@admin_required
def attempts():
    """View all student quiz attempts within institution with optional quiz filter."""
    college_id = _admin_college_scope()
    quiz_filter = request.args.get("quiz_id", type=int)
    user_filter = request.args.get("user_id", type=int)
    attempts_list = get_all_attempts_for_admin(quiz_id=quiz_filter, user_id=user_filter, college_id=college_id)
    quizzes = get_available_quizzes(published_only=False, college_id=college_id)
    return render_template("admin/attempts.html", attempts=attempts_list, quizzes=quizzes, selected_quiz=quiz_filter)


@admin_bp.route("/attempts/<int:attempt_id>")
@admin_required
def attempt_detail_view(attempt_id):
    """Inspect detailed answer breakdown for any attempt within institution scope."""
    college_id = _admin_college_scope()
    data = get_attempt_detail(attempt_id, is_admin=True)
    if not data or (college_id is not None and data["attempt"].get("college_id") != college_id):
        flash("Attempt record not found.", "error")
        return redirect(url_for("admin.attempts"))

    return render_template(
        "admin/attempt_detail.html",
        attempt=data["attempt"],
        review=data["review"]
    )


@admin_bp.route("/attempts/export")
@admin_required
def export_attempts():
    """Export all attempt records to CSV."""
    csv_data = export_attempts_to_csv()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=quiz_attempts_export.csv"}
    )


# ==============================================================================
# AUDIT LOGS
# ==============================================================================
@admin_bp.route("/audit")
@admin_required
def audit_logs():
    """View system audit logs for administrative actions."""
    conn = get_db_connection()
    logs = conn.execute("""
        SELECT * FROM audit_logs
        ORDER BY id DESC
        LIMIT 100
    """).fetchall()
    conn.close()
    return render_template("admin/audit_logs.html", logs=logs)


# ==============================================================================
# ACADEMIC STRUCTURE & FACULTY MANAGEMENT
# ==============================================================================
@admin_bp.route("/teachers", methods=["GET", "POST"])
@admin_required
def teachers():
    """Manage faculty members and teaching assignments within the institution."""
    from werkzeug.security import generate_password_hash
    from services.tenant_service import (
        list_departments, list_classes, assign_teacher_class, list_teacher_classes
    )
    from services.quiz_service import log_audit

    college_id = session.get("college_id", 1)
    conn = get_db_connection()

    if request.method == "POST":
        action = request.form.get("action", "create_teacher")
        if action == "create_teacher":
            username = request.form.get("username", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            full_name = request.form.get("full_name", "").strip()
            dept_id = request.form.get("department_id")
            role_choice = request.form.get("role", "teacher").strip()
            if role_choice not in ("teacher", "assistant_teacher"):
                role_choice = "teacher"

            if not username or not email or not password:
                flash("Username, email, and password are required.", "error")
            else:
                try:
                    hashed_pw = generate_password_hash(password)
                    conn.execute("""
                        INSERT INTO users (username, email, password, role, college_id, full_name, department_id, status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 'active')
                    """, (username, email, hashed_pw, role_choice, college_id, full_name or username, int(dept_id) if dept_id else None))
                    conn.commit()
                    flash(f"Faculty account '{username}' ({role_choice.replace('_', ' ').title()}) created successfully!", "success")
                except Exception as e:
                    flash(f"Error creating teacher: {str(e)}", "error")

        elif action == "assign_class":
            teacher_id = request.form.get("teacher_id")
            class_id = request.form.get("class_id")
            subject = request.form.get("subject", "").strip()
            if teacher_id and class_id and subject:
                try:
                    assign_teacher_class(college_id, int(teacher_id), int(class_id), subject)
                    flash("Class assignment saved successfully!", "success")
                except Exception as e:
                    flash(f"Error assigning class: {str(e)}", "error")

    # Fetch teachers in college
    teacher_rows = conn.execute("""
        SELECT u.*, d.name AS department_name,
               (SELECT COUNT(*) FROM teacher_classes tc WHERE tc.teacher_id = u.id) AS assigned_class_count,
               (SELECT COUNT(*) FROM quizzes q WHERE q.created_by = u.id) AS quiz_count
        FROM users u
        LEFT JOIN departments d ON d.id = u.department_id
        WHERE u.role IN ('teacher', 'assistant_teacher') AND (u.college_id = ? OR u.college_id IS NULL)
        ORDER BY u.full_name ASC
    """, (college_id,)).fetchall()

    departments = list_departments(college_id)
    all_classes = list_classes(college_id)

    # Attach assignments to each teacher
    teachers_list = []
    for t in teacher_rows:
        t_dict = dict(t)
        t_dict["assignments"] = list_teacher_classes(t["id"], college_id)
        teachers_list.append(t_dict)

    conn.close()

    return render_template(
        "admin/teachers.html",
        teachers=teachers_list,
        departments=departments,
        classes=all_classes
    )


@admin_bp.route("/classes", methods=["GET", "POST"])
@admin_required
def classes():
    """Manage academic hierarchy: departments, courses, and classes/sections."""
    from services.tenant_service import (
        list_departments, create_department,
        list_courses, create_course,
        list_classes, create_class,
        list_academic_sessions, enroll_student_in_class
    )

    college_id = session.get("college_id", 1)

    if request.method == "POST":
        action = request.form.get("action")
        if action == "create_dept":
            name = request.form.get("name", "").strip()
            code = request.form.get("code", "").strip()
            if name and code:
                try:
                    create_department(college_id, name, code)
                    flash(f"Department '{name}' created.", "success")
                except Exception as e:
                    flash(f"Error: {str(e)}", "error")

        elif action == "create_course":
            dept_id = request.form.get("department_id")
            name = request.form.get("name", "").strip()
            code = request.form.get("code", "").strip()
            if dept_id and name and code:
                try:
                    create_course(college_id, int(dept_id), name, code)
                    flash(f"Course '{name}' created.", "success")
                except Exception as e:
                    flash(f"Error: {str(e)}", "error")

        elif action == "create_class":
            course_id = request.form.get("course_id")
            session_id = request.form.get("session_id")
            name = request.form.get("name", "").strip()
            section = request.form.get("section", "A").strip()
            if course_id and session_id and name:
                try:
                    create_class(college_id, int(course_id), int(session_id), name, section)
                    flash(f"Class '{name} - Section {section}' created.", "success")
                except Exception as e:
                    flash(f"Error: {str(e)}", "error")

        elif action == "create_session":
            name = request.form.get("name", "").strip()
            start_date = request.form.get("start_date", "").strip() or None
            end_date = request.form.get("end_date", "").strip() or None
            if name:
                try:
                    conn_s = get_db_connection()
                    conn_s.execute("""
                        INSERT INTO academic_sessions (college_id, name, is_current, start_date, end_date)
                        VALUES (?, ?, 1, ?, ?)
                    """, (college_id, name, start_date, end_date))
                    conn_s.commit()
                    conn_s.close()
                    flash(f"Academic session '{name}' created.", "success")
                except Exception as e:
                    flash(f"Error creating session: {str(e)}", "error")

        elif action == "enroll_student":
            student_id = request.form.get("student_id")
            class_id = request.form.get("class_id")
            roll_number = request.form.get("roll_number", "").strip()
            if student_id and class_id:
                try:
                    enroll_student_in_class(college_id, int(student_id), int(class_id), roll_number)
                    flash("Student enrolled in class successfully.", "success")
                except Exception as e:
                    flash(f"Error enrolling student: {str(e)}", "error")

    depts = list_departments(college_id)
    courses_list = list_courses(college_id)
    classes_list = list_classes(college_id)
    sessions_list = list_academic_sessions(college_id)

    conn = get_db_connection()
    students_list = conn.execute("""
        SELECT u.id, u.username, u.full_name, u.email,
               (SELECT cl.name FROM student_enrollments se JOIN classes cl ON cl.id = se.class_id WHERE se.student_id = u.id) AS current_class
        FROM users u
        WHERE u.role = 'student' AND (u.college_id = ? OR u.college_id IS NULL)
        ORDER BY u.username ASC
    """, (college_id,)).fetchall()
    conn.close()

    return render_template(
        "admin/classes.html",
        departments=depts,
        courses=courses_list,
        classes=classes_list,
        academic_sessions=sessions_list,
        students=students_list
    )


@admin_bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    """Institution settings: certificate branding, REST API keys, and webhooks."""
    from routes.api import create_api_token
    from services.quiz_service import log_audit

    college_id = session.get("college_id") or 1
    conn = get_db_connection()
    new_token_plaintext = None
    new_webhook_secret = None

    if request.method == "POST":
        action = request.form.get("action")
        if action == "branding":
            cert_title = request.form.get("certificate_title", "").strip() or "Certificate of Achievement"
            cert_sub = request.form.get("certificate_subtitle", "").strip() or "Awarded for Excellence in Academic Assessment"
            cert_sig = request.form.get("certificate_signatory", "").strip() or "Director of Academic Affairs"
            brand_color = request.form.get("brand_color", "#4f46e5").strip()
            conn.execute("""
                UPDATE colleges
                SET certificate_title = ?, certificate_subtitle = ?, certificate_signatory = ?, brand_color = ?
                WHERE id = ?
            """, (cert_title, cert_sub, cert_sig, brand_color, college_id))
            conn.commit()
            log_audit(session["user_id"], session["username"], "UPDATE_BRANDING", "colleges", college_id,
                      "Updated institutional certificate branding")
            flash("Certificate branding settings saved!", "success")

        elif action == "create_token":
            name = request.form.get("token_name", "").strip() or "LMS Integration Key"
            new_token_plaintext = create_api_token(college_id, session["user_id"], name)
            flash("API token created! Copy the secret key below now — it will not be shown again.", "success")

        elif action == "revoke_token":
            t_id = request.form.get("token_id", type=int)
            conn.execute("UPDATE api_tokens SET is_active = 0 WHERE id = ? AND college_id = ?", (t_id, college_id))
            conn.commit()
            flash("API token revoked.", "info")

        elif action == "create_webhook":
            name = request.form.get("webhook_name", "").strip()
            target_url = request.form.get("target_url", "").strip()
            event_type = request.form.get("event_type", "attempt.submitted").strip()
            parsed_url = urlparse(target_url)
            allowed_events = {"attempt.submitted", "certificate.issued"}
            if name and parsed_url.scheme == "https" and parsed_url.netloc and event_type in allowed_events:
                new_webhook_secret = secrets.token_urlsafe(32)
                conn.execute("""
                    INSERT INTO webhooks (college_id, created_by, name, target_url, event_type, secret)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (college_id, session["user_id"], name, target_url, event_type, new_webhook_secret))
                conn.commit()
                flash(f"Webhook '{name}' registered. Copy its signing secret now.", "success")
            else:
                flash("Use a webhook name, an HTTPS URL, and a supported event type.", "error")

        elif action == "delete_webhook":
            w_id = request.form.get("webhook_id", type=int)
            conn.execute("DELETE FROM webhooks WHERE id = ? AND college_id = ?", (w_id, college_id))
            conn.commit()
            flash("Webhook removed.", "info")

    college = conn.execute("SELECT * FROM colleges WHERE id = ?", (college_id,)).fetchone()
    tokens = conn.execute("""
        SELECT id, name, token_prefix, is_active, created_at, last_used_at
        FROM api_tokens WHERE college_id = ? ORDER BY id DESC
    """, (college_id,)).fetchall()
    hooks = conn.execute("""
        SELECT * FROM webhooks WHERE college_id = ? ORDER BY id DESC
    """, (college_id,)).fetchall()
    certs = conn.execute("""
        SELECT * FROM certificates WHERE college_id = ? ORDER BY id DESC LIMIT 25
    """, (college_id,)).fetchall()
    conn.close()

    return render_template(
        "admin/settings.html",
        college=college,
        tokens=tokens,
        webhooks=hooks,
        certificates=certs,
        new_token_plaintext=new_token_plaintext,
        new_webhook_secret=new_webhook_secret
    )



