"""
Teacher Portal Routes
QuizMaster — Online Examination Management System

Dedicated workspace for teachers and assistant teachers:
- Teaching cockpit & dashboard (KPIs, schedules, live activity)
- Assigned class rosters, filters, and individual student exam histories
- Full quiz authoring, editing, deletion, duplication, draft/publish, preview, & sharing
- Complete Question Bank system (CRUD, shared banks, search/filter, CSV import/export, reuse)
- All 8 question formats + image/media attachments + YouTube/Vimeo embeds
- Live real-time examination monitoring & integrity log viewer
- Manual evaluation & mark adjustments for descriptive/file-upload/rubric items
- Result management, CSV export, printable reports, and analytics
- Class announcements broadcast
"""

import json
import os
from flask import (
    Blueprint, render_template, request, redirect, url_for,
    session, flash, Response, send_from_directory, send_file
)
from routes.auth import login_required, teacher_required
from config import BASE_DIR, PRIVATE_SUBMISSIONS_FOLDER
from database import get_db_connection
from services.teacher_service import (
    can_teacher_access_quiz, is_class_assigned_to_teacher,
    get_teacher_dashboard_kpis, get_teacher_student_detail,
    list_teacher_quizzes, get_teacher_quiz_detail,
    create_teacher_quiz, update_teacher_quiz, delete_teacher_quiz,
    toggle_teacher_quiz_publish, duplicate_quiz,
    get_quiz_assignments_and_collaborators, assign_quiz_target, remove_quiz_assignment,
    add_quiz_collaborator, remove_quiz_collaborator,
    add_teacher_question, update_teacher_question, delete_teacher_question,
    get_live_exam_monitor, get_pending_evaluations, get_attempt_for_evaluation,
    save_manual_evaluation, toggle_quiz_publish_results,
    get_class_analytics, get_teacher_results_report, export_teacher_results_csv
)
from services.question_bank_service import (
    list_question_banks, get_question_bank, create_question_bank,
    update_question_bank, delete_question_bank, list_bank_items,
    add_bank_item, delete_bank_item, add_bank_items_to_quiz,
    save_quiz_question_to_bank, export_bank_to_csv, import_bank_from_csv
)
from services.tenant_service import (
    list_teacher_classes, get_class_by_id, list_class_students,
    list_announcements, create_announcement
)
from services.quiz_service import get_questions_for_admin, get_question_by_id, log_audit
from services.media_service import save_uploaded_file, sanitize_embed_url
from services.question_types import SUPPORTED_QUESTION_TYPES
from services.smart_import_service import (
    SmartImportError, add_blank_review_question, cancel_smart_import, commit_smart_import, create_smart_import,
    get_import_source_path, get_review_questions, get_smart_import, list_smart_imports,
    save_review_questions,
)
from services.engagement_service import (
    FEEDBACK_STATUSES, ISSUE_STATUSES, create_course_outcome, list_teacher_feedback,
    list_teacher_outcomes, list_teacher_question_issues, list_teacher_questions_for_outcomes,
    map_question_to_outcome, resolve_question_issue, respond_to_feedback,
)
from services.export_service import export_pdf, export_xlsx


teacher_bp = Blueprint("teacher", __name__, url_prefix="/teacher")


def _extract_question_form_kwargs(form, files):
    """Extracts and validates question payload uniformly across all 8 types + media/embeds."""
    q_type = (form.get("question_type") or "mcq").lower().strip()
    prompt = form.get("question", "").strip()
    marks = form.get("marks", "1.0").strip()
    negative_marks = form.get("negative_marks", "0.0").strip()
    option_a = form.get("option_a", "").strip()
    option_b = form.get("option_b", "").strip()
    option_c = form.get("option_c", "").strip()
    option_d = form.get("option_d", "").strip()
    explanation = form.get("explanation", "").strip()
    topic = form.get("topic", "").strip()
    difficulty = form.get("difficulty", "medium").strip()
    partial_credit = 1 if form.get("partial_credit") else 0
    case_sensitive = 1 if form.get("case_sensitive") else 0

    # Resolve answer/rubric fields consistently by question type (Fixes tf_answer & desc_rubric bugs)
    accepted_answers = form.get("accepted_answers", "").strip()
    matching_pairs_raw = form.get("matching_pairs_raw", "").strip()
    rubric = form.get("rubric", "").strip()
    correct_answer = form.get("correct_answer", "").strip()

    if q_type == "true_false":
        correct_answer = (form.get("tf_answer") or correct_answer or "A").strip()
    elif q_type == "multiple_answer":
        selected_multi = form.getlist("multi_correct")
        if selected_multi:
            correct_answer = selected_multi
            accepted_answers = json.dumps(selected_multi)
    elif q_type in ("descriptive", "file_upload"):
        rubric = (form.get("desc_rubric") or rubric or correct_answer).strip()
        correct_answer = rubric
    elif q_type in ("short_answer", "fill_blank"):
        raw_acc = (form.get("accepted_answers") or correct_answer).strip()
        accepted_answers = raw_acc
        correct_answer = raw_acc

    # Media upload & YouTube/Vimeo embed sanitization
    media_path = None
    media_type = None
    if files and "media_file" in files and files["media_file"].filename:
        media_path, media_type, _ = save_uploaded_file(files["media_file"], category="questions")

    embed_raw = form.get("embed_url", "").strip()
    embed_url = sanitize_embed_url(embed_raw) if embed_raw else None

    return {
        "question_text": prompt,
        "question_type": q_type,
        "marks": marks,
        "negative_marks": negative_marks,
        "option_a": option_a,
        "option_b": option_b,
        "option_c": option_c,
        "option_d": option_d,
        "correct_answer": correct_answer,
        "accepted_answers": accepted_answers,
        "matching_pairs_raw": matching_pairs_raw,
        "explanation": explanation,
        "rubric": rubric,
        "topic": topic,
        "difficulty": difficulty,
        "partial_credit": partial_credit,
        "case_sensitive": case_sensitive,
        "media_path": media_path,
        "media_type": media_type,
        "embed_url": embed_url,
    }


# ==============================================================================
# TEACHER DASHBOARD
# ==============================================================================
@teacher_bp.route("/dashboard")
@login_required
@teacher_required
def dashboard():
    """Main faculty cockpit with performance KPIs, schedules, and recent activity."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    kpis = get_teacher_dashboard_kpis(teacher_id, college_id)
    recent_announcements = list_announcements(college_id)[:3]

    return render_template(
        "teacher/dashboard.html",
        kpis=kpis,
        announcements=recent_announcements
    )


# ==============================================================================
# CLASS & STUDENT MANAGEMENT
# ==============================================================================
@teacher_bp.route("/classes")
@login_required
@teacher_required
def classes():
    """Lists classes and subjects assigned to this teacher."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    assigned_classes = list_teacher_classes(teacher_id, college_id)
    return render_template("teacher/classes.html", classes=assigned_classes)


@teacher_bp.route("/classes/<int:class_id>")
@login_required
@teacher_required
def class_detail(class_id):
    """Roster and individual student performance for a class assigned to this teacher."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    if not is_class_assigned_to_teacher(class_id, teacher_id, college_id):
        flash("Access denied: This class is not assigned to you.", "error")
        return redirect(url_for("teacher.classes"))

    cls = get_class_by_id(class_id, college_id)
    if not cls:
        flash("Class not found.", "error")
        return redirect(url_for("teacher.classes"))

    students = list_class_students(class_id, college_id)
    return render_template("teacher/class_detail.html", cls=cls, students=students)


@teacher_bp.route("/students")
@login_required
@teacher_required
def students():
    """Filterable directory of students enrolled across this teacher's assigned classes."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    class_filter = request.args.get("class_id", type=int)

    assigned_classes = list_teacher_classes(teacher_id, college_id)
    assigned_ids = {c["class_id"] for c in assigned_classes}

    roster = []
    if class_filter:
        if class_filter in assigned_ids:
            cls = get_class_by_id(class_filter, college_id)
            for s in list_class_students(class_filter, college_id):
                d = dict(s)
                d["class_name"] = cls["name"] if cls else ""
                d["section"] = cls["section"] if cls else ""
                roster.append(d)
        else:
            flash("Access denied: Class not assigned to you.", "error")
    else:
        seen = set()
        for c in assigned_classes:
            for s in list_class_students(c["class_id"], college_id):
                if s["id"] not in seen:
                    seen.add(s["id"])
                    d = dict(s)
                    d["class_name"] = c["class_name"]
                    d["section"] = c["section"]
                    roster.append(d)

    return render_template(
        "teacher/students.html",
        students=roster,
        classes=assigned_classes,
        selected_class_id=class_filter
    )


@teacher_bp.route("/students/<int:student_id>")
@login_required
@teacher_required
def student_detail(student_id):
    """Individual student performance and examination history on teacher's quizzes."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    detail = get_teacher_student_detail(student_id, teacher_id, college_id)
    if not detail:
        flash("Student not found in your assigned classes.", "error")
        return redirect(url_for("teacher.classes"))

    return render_template("teacher/student_detail.html", **detail)


# ==============================================================================
# QUIZ & QUESTION MANAGEMENT
# ==============================================================================
@teacher_bp.route("/quizzes")
@login_required
@teacher_required
def quizzes():
    """Lists all quizzes created by or shared with this teacher."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    quiz_list = list_teacher_quizzes(teacher_id, college_id)
    return render_template("teacher/quizzes.html", quizzes=quiz_list)


@teacher_bp.route("/quizzes/create", methods=["GET", "POST"])
@login_required
@teacher_required
def create_quiz_view():
    """Creates a new quiz with full examination configuration."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        duration = request.form.get("duration", "30").strip()
        class_id = request.form.get("class_id")
        subject = request.form.get("subject", "").strip()
        passing_marks = request.form.get("passing_marks", "40").strip()
        total_marks = request.form.get("total_marks", "100").strip()
        negative_marking = 1 if request.form.get("negative_marking") else 0
        shuffle_questions = 1 if request.form.get("shuffle_questions") else 0
        randomize_answers = 1 if request.form.get("randomize_answers") else 0
        question_count_limit = request.form.get("question_count_limit", "0").strip()
        max_attempts = request.form.get("max_attempts", "0").strip()
        is_published = 0 if request.form.get("save_draft") else (1 if request.form.get("is_published", "1") else 0)
        results_published = 1 if request.form.get("results_published") else 0
        show_correct_answers = 1 if request.form.get("show_correct_answers") else 0
        allow_bookmark = 1 if request.form.get("allow_bookmark") else 0
        allow_resit = 1 if request.form.get("allow_resit") else 0
        resit_only_if_failed = 1 if request.form.get("resit_only_if_failed") else 0
        tab_switch_warning = 1 if request.form.get("tab_switch_warning") else 0
        instructions = request.form.get("instructions", "").strip()
        start_time = request.form.get("start_time", "").strip() or None
        end_time = request.form.get("end_time", "").strip() or None
        access_mode = request.form.get("access_mode", "registered").strip()
        access_password = request.form.get("access_password", "").strip() or None
        allow_guest = 1 if request.form.get("allow_guest") else 0
        allow_embed = 1 if request.form.get("allow_embed") else 0
        allowed_ips = request.form.get("allowed_ips", "").strip() or None

        try:
            quiz_id = create_teacher_quiz(
                teacher_id=teacher_id,
                college_id=college_id,
                title=title,
                description=description,
                duration=int(duration),
                class_id=class_id if class_id else None,
                subject=subject if subject else None,
                passing_marks=float(passing_marks),
                total_marks=float(total_marks or 100),
                negative_marking=negative_marking,
                shuffle_questions=shuffle_questions,
                randomize_answers=randomize_answers,
                question_count_limit=int(question_count_limit or 0),
                max_attempts=int(max_attempts or 0),
                results_published=results_published,
                show_correct_answers=show_correct_answers,
                allow_bookmark=allow_bookmark,
                allow_resit=allow_resit,
                resit_only_if_failed=resit_only_if_failed,
                is_published=is_published,
                instructions=instructions,
                start_time=start_time,
                end_time=end_time,
                access_mode=access_mode,
                access_password=access_password,
                allow_guest=allow_guest,
                allow_embed=allow_embed,
                allowed_ips=allowed_ips,
                tab_switch_warning=tab_switch_warning,
            )
            flash(f"Examination '{title}' created! Add questions or import from a Question Bank.", "success")
            return redirect(url_for("teacher.manage_questions", quiz_id=quiz_id))
        except Exception as e:
            flash(f"Error creating quiz: {str(e)}", "error")

    assigned_classes = list_teacher_classes(teacher_id, college_id)
    return render_template("teacher/create_quiz.html", classes=assigned_classes)


@teacher_bp.route("/quizzes/<int:quiz_id>/edit", methods=["GET", "POST"])
@login_required
@teacher_required
def edit_quiz(quiz_id):
    """Modifies quiz configuration, scheduling, delivery, and security rules."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    quiz = can_teacher_access_quiz(quiz_id, teacher_id, college_id, required_permission="edit")
    if not quiz:
        flash("Quiz not found or edit permission denied.", "error")
        return redirect(url_for("teacher.quizzes"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        duration = request.form.get("duration", "30").strip()
        class_id = request.form.get("class_id")
        subject = request.form.get("subject", "").strip()
        passing_marks = request.form.get("passing_marks", "40").strip()
        total_marks = request.form.get("total_marks", "100").strip()
        negative_marking = 1 if request.form.get("negative_marking") else 0
        shuffle_questions = 1 if request.form.get("shuffle_questions") else 0
        randomize_answers = 1 if request.form.get("randomize_answers") else 0
        question_count_limit = request.form.get("question_count_limit", "0").strip()
        max_attempts = request.form.get("max_attempts", "0").strip()
        is_published = 1 if request.form.get("is_published") else 0
        results_published = 1 if request.form.get("results_published") else 0
        show_correct_answers = 1 if request.form.get("show_correct_answers") else 0
        allow_bookmark = 1 if request.form.get("allow_bookmark") else 0
        allow_resit = 1 if request.form.get("allow_resit") else 0
        resit_only_if_failed = 1 if request.form.get("resit_only_if_failed") else 0
        tab_switch_warning = 1 if request.form.get("tab_switch_warning") else 0
        instructions = request.form.get("instructions", "").strip()
        start_time = request.form.get("start_time", "").strip() or None
        end_time = request.form.get("end_time", "").strip() or None
        access_mode = request.form.get("access_mode", "registered").strip()
        access_password = request.form.get("access_password", "").strip() or None
        clear_password = bool(request.form.get("clear_password"))
        allow_guest = 1 if request.form.get("allow_guest") else 0
        allow_embed = 1 if request.form.get("allow_embed") else 0
        allowed_ips = request.form.get("allowed_ips", "").strip() or None

        try:
            update_teacher_quiz(
                quiz_id=quiz_id,
                teacher_id=teacher_id,
                college_id=college_id,
                title=title,
                description=description,
                duration=int(duration),
                class_id=class_id if class_id else None,
                subject=subject if subject else None,
                passing_marks=float(passing_marks),
                total_marks=float(total_marks or 100),
                negative_marking=negative_marking,
                shuffle_questions=shuffle_questions,
                randomize_answers=randomize_answers,
                question_count_limit=int(question_count_limit or 0),
                max_attempts=int(max_attempts or 0),
                results_published=results_published,
                show_correct_answers=show_correct_answers,
                allow_bookmark=allow_bookmark,
                allow_resit=allow_resit,
                resit_only_if_failed=resit_only_if_failed,
                is_published=is_published,
                instructions=instructions,
                start_time=start_time,
                end_time=end_time,
                access_mode=access_mode,
                access_password=access_password,
                clear_password=clear_password,
                allow_guest=allow_guest,
                allow_embed=allow_embed,
                allowed_ips=allowed_ips,
                tab_switch_warning=tab_switch_warning,
            )
            flash("Examination configuration updated successfully.", "success")
            return redirect(url_for("teacher.quizzes"))
        except Exception as e:
            flash(f"Error updating quiz: {str(e)}", "error")

    assigned_classes = list_teacher_classes(teacher_id, college_id)
    return render_template("teacher/edit_quiz.html", quiz=quiz, classes=assigned_classes)


@teacher_bp.route("/quizzes/<int:quiz_id>/delete", methods=["POST"])
@login_required
@teacher_required
def delete_quiz_view(quiz_id):
    """Deletes a quiz owned by this teacher."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    try:
        delete_teacher_quiz(quiz_id, teacher_id, college_id)
        flash("Examination deleted successfully.", "success")
    except Exception as e:
        flash(f"Failed to delete examination: {str(e)}", "error")
    return redirect(url_for("teacher.quizzes"))


@teacher_bp.route("/quizzes/<int:quiz_id>/toggle-publish", methods=["POST"])
@login_required
@teacher_required
def toggle_publish(quiz_id):
    """Publishes or saves a quiz as draft."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    try:
        new_status = toggle_teacher_quiz_publish(quiz_id, teacher_id, college_id)
        flash("Examination published." if new_status == 1 else "Examination saved as draft.", "success")
    except Exception as e:
        flash(f"Error updating publish status: {str(e)}", "error")
    return redirect(request.referrer or url_for("teacher.quizzes"))


@teacher_bp.route("/quizzes/<int:quiz_id>/preview")
@login_required
@teacher_required
def preview_quiz(quiz_id):
    """Instructor preview of how the examination appears to students."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    quiz = get_teacher_quiz_detail(quiz_id, teacher_id, college_id)
    if not quiz:
        flash("Quiz not found or unauthorized.", "error")
        return redirect(url_for("teacher.quizzes"))
    questions = get_questions_for_admin(quiz_id)
    return render_template("teacher/preview_quiz.html", quiz=quiz, questions=questions)


@teacher_bp.route("/quizzes/<int:quiz_id>/duplicate", methods=["POST"])
@login_required
@teacher_required
def duplicate_quiz_view(quiz_id):
    """Clones an existing quiz and questions for rapid reuse."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    try:
        new_quiz_id = duplicate_quiz(quiz_id, teacher_id, college_id)
        flash("Quiz cloned successfully as draft.", "success")
        return redirect(url_for("teacher.manage_questions", quiz_id=new_quiz_id))
    except Exception as e:
        flash(f"Error duplicating quiz: {str(e)}", "error")
        return redirect(url_for("teacher.quizzes"))


@teacher_bp.route("/quizzes/<int:quiz_id>/assign", methods=["GET", "POST"])
@login_required
@teacher_required
def assign_quiz(quiz_id):
    """Manage class/student assignments, link/embed sharing, and peer collaborators."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    quiz = get_teacher_quiz_detail(quiz_id, teacher_id, college_id)
    if not quiz:
        flash("Quiz not found or unauthorized.", "error")
        return redirect(url_for("teacher.quizzes"))

    if request.method == "POST":
        action = request.form.get("action")
        try:
            if action == "assign_class":
                assign_quiz_target(
                    quiz_id, teacher_id, college_id,
                    class_id=request.form.get("class_id"),
                    due_date=request.form.get("due_date")
                )
                flash("Assigned examination to class.", "success")
            elif action == "assign_student":
                assign_quiz_target(
                    quiz_id, teacher_id, college_id,
                    student_id=request.form.get("student_id"),
                    due_date=request.form.get("due_date")
                )
                flash("Assigned examination to student.", "success")
            elif action == "remove_assignment":
                remove_quiz_assignment(request.form.get("assignment_id", type=int), quiz_id, teacher_id, college_id)
                flash("Assignment removed.", "info")
            elif action == "add_collaborator":
                add_quiz_collaborator(
                    quiz_id, teacher_id, college_id,
                    collaborator_id=request.form.get("collaborator_id", type=int),
                    permission=request.form.get("permission", "edit")
                )
                flash("Collaborator added successfully.", "success")
            elif action == "remove_collaborator":
                remove_quiz_collaborator(quiz_id, teacher_id, college_id, request.form.get("collaborator_id", type=int))
                flash("Collaborator removed.", "info")
        except Exception as e:
            flash(f"Action failed: {str(e)}", "error")
        return redirect(url_for("teacher.assign_quiz", quiz_id=quiz_id))

    data = get_quiz_assignments_and_collaborators(quiz_id, teacher_id, college_id)
    assigned_classes = list_teacher_classes(teacher_id, college_id)
    return render_template("teacher/assign_quiz.html", quiz=quiz, classes=assigned_classes, **data)


@teacher_bp.route("/quizzes/<int:quiz_id>/questions", methods=["GET", "POST"])
@login_required
@teacher_required
def manage_questions(quiz_id):
    """Authoring screen for all 8 question types + importing from question banks."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    quiz = get_teacher_quiz_detail(quiz_id, teacher_id, college_id)
    if not quiz:
        flash("Quiz not found or unauthorized.", "error")
        return redirect(url_for("teacher.quizzes"))

    if request.method == "POST":
        action = request.form.get("action", "add_question")
        if action == "save_to_bank":
            q_id = request.form.get("question_id", type=int)
            bank_id = request.form.get("bank_id", type=int)
            try:
                save_quiz_question_to_bank(q_id, bank_id, teacher_id, college_id)
                flash("Question archived to Question Bank.", "success")
            except Exception as e:
                flash(f"Failed to archive question: {str(e)}", "error")
            return redirect(url_for("teacher.manage_questions", quiz_id=quiz_id))

        try:
            kwargs = _extract_question_form_kwargs(request.form, request.files)
            add_teacher_question(
                quiz_id=quiz_id,
                teacher_id=teacher_id,
                college_id=college_id,
                **kwargs
            )
            flash("Question added successfully!", "success")
            return redirect(url_for("teacher.manage_questions", quiz_id=quiz_id))
        except Exception as e:
            flash(f"Failed to add question: {str(e)}", "error")

    questions = get_questions_for_admin(quiz_id)
    banks = list_question_banks(teacher_id, college_id)
    return render_template(
        "teacher/manage_questions.html",
        quiz=quiz,
        questions=questions,
        question_types=SUPPORTED_QUESTION_TYPES,
        banks=banks
    )


@teacher_bp.route("/questions/<int:question_id>/edit", methods=["GET", "POST"])
@login_required
@teacher_required
def edit_question(question_id):
    """Edits an individual question belonging to an authorized teacher quiz."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    q = get_question_by_id(question_id)
    if not q:
        flash("Question not found.", "error")
        return redirect(url_for("teacher.quizzes"))

    quiz = can_teacher_access_quiz(q["quiz_id"], teacher_id, college_id, required_permission="edit")
    if not quiz:
        flash("Access denied: You cannot edit this question.", "error")
        return redirect(url_for("teacher.quizzes"))

    if request.method == "POST":
        try:
            kwargs = _extract_question_form_kwargs(request.form, request.files)
            update_teacher_question(
                question_id=question_id,
                teacher_id=teacher_id,
                college_id=college_id,
                **kwargs
            )
            flash("Question updated successfully.", "success")
            return redirect(url_for("teacher.manage_questions", quiz_id=q["quiz_id"]))
        except Exception as e:
            flash(f"Failed to update question: {str(e)}", "error")

    matching_text = ""
    if q["matching_pairs_json"]:
        try:
            pairs = json.loads(q["matching_pairs_json"])
            matching_text = "\n".join(f"{p['left']} -> {p['right']}" for p in pairs)
        except Exception:
            pass

    accepted_text = ""
    if q["accepted_answers"]:
        try:
            acc = json.loads(q["accepted_answers"])
            if isinstance(acc, list):
                accepted_text = " | ".join(str(x) for x in acc) if q["question_type"] == "fill_blank" else ", ".join(str(x) for x in acc)
        except Exception:
            accepted_text = q["accepted_answers"]

    return render_template(
        "teacher/edit_question.html",
        quiz=quiz,
        question=q,
        matching_text=matching_text,
        accepted_text=accepted_text,
        question_types=SUPPORTED_QUESTION_TYPES
    )


@teacher_bp.route("/questions/<int:question_id>/delete", methods=["POST"])
@login_required
@teacher_required
def delete_question_view(question_id):
    """Removes a question from a quiz with strict teacher ownership verification."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    quiz_id = request.form.get("quiz_id")

    try:
        delete_teacher_question(question_id, teacher_id, college_id)
        flash("Question removed successfully.", "success")
    except Exception as e:
        flash(f"Failed to remove question: {str(e)}", "error")

    if quiz_id:
        return redirect(url_for("teacher.manage_questions", quiz_id=quiz_id))
    return redirect(url_for("teacher.quizzes"))


# ==============================================================================
# QUESTION BANKS SYSTEM
# ==============================================================================
def _review_updates_from_form(review_questions):
    """Builds a controlled review payload from Smart Import edit cards."""
    updates = []
    for question in review_questions:
        qid = question["id"]
        updates.append({
            "id": qid,
            "selected": request.form.get(f"selected_{qid}") == "1",
            "position": request.form.get(f"position_{qid}", question["position"]),
            "question_text": request.form.get(f"question_text_{qid}", ""),
            "question_type": request.form.get(f"question_type_{qid}", "short_answer"),
            "option_a": request.form.get(f"option_a_{qid}", ""),
            "option_b": request.form.get(f"option_b_{qid}", ""),
            "option_c": request.form.get(f"option_c_{qid}", ""),
            "option_d": request.form.get(f"option_d_{qid}", ""),
            "correct_answer": request.form.get(f"correct_answer_{qid}", ""),
            "accepted_answers": request.form.get(f"accepted_answers_{qid}", ""),
            "matching_pairs_json": request.form.get(f"matching_pairs_json_{qid}", ""),
            "explanation": request.form.get(f"explanation_{qid}", ""),
            "rubric": request.form.get(f"rubric_{qid}", ""),
            "marks": request.form.get(f"marks_{qid}", "1"),
            "negative_marks": request.form.get(f"negative_marks_{qid}", "0"),
            "partial_credit": request.form.get(f"partial_credit_{qid}") == "1",
            "case_sensitive": request.form.get(f"case_sensitive_{qid}") == "1",
            "topic": request.form.get(f"topic_{qid}", ""),
            "category": request.form.get(f"category_{qid}", ""),
            "difficulty": request.form.get(f"difficulty_{qid}", "medium"),
        })
    return updates


@teacher_bp.route("/smart-import", methods=["GET", "POST"])
@login_required
@teacher_required
def smart_import():
    """Entry and private import history for the local Smart Question Import wizard."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    if request.method == "POST":
        try:
            import_id = create_smart_import(
                teacher_id, college_id,
                request.files.getlist("source_files"),
                answer_key_files=request.files.getlist("answer_key_files"),
                page_spec=request.form.get("page_selection", ""),
                ocr_language=request.form.get("ocr_language", "eng"),
            )
            flash("Extraction is ready for review. Verify every question and answer key before importing.", "success")
            review_args = {"import_id": import_id}
            initial_quiz_id = request.args.get("quiz_id", type=int)
            initial_bank_id = request.args.get("bank_id", type=int)
            if initial_quiz_id:
                review_args["quiz_id"] = initial_quiz_id
            if initial_bank_id:
                review_args["bank_id"] = initial_bank_id
            return redirect(url_for("teacher.smart_import_review", **review_args))
        except (SmartImportError, PermissionError) as exc:
            flash(str(exc), "error")
        except Exception:
            flash("The document could not be processed. No questions were imported.", "error")

    return render_template(
        "teacher/smart_import.html",
        imports=list_smart_imports(teacher_id, college_id),
        initial_quiz_id=request.args.get("quiz_id", type=int),
        initial_bank_id=request.args.get("bank_id", type=int),
    )


@teacher_bp.route("/smart-import/<int:import_id>/review", methods=["GET", "POST"])
@login_required
@teacher_required
def smart_import_review(import_id):
    """Editable review and explicit destination confirmation for extracted questions."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    smart_job = get_smart_import(import_id, teacher_id, college_id)
    if not smart_job:
        flash("Import not found or access denied.", "error")
        return redirect(url_for("teacher.smart_import"))

    review_url_args = {"import_id": import_id}
    initial_quiz_id = request.args.get("quiz_id", type=int)
    initial_bank_id = request.args.get("bank_id", type=int)
    if initial_quiz_id:
        review_url_args["quiz_id"] = initial_quiz_id
    if initial_bank_id:
        review_url_args["bank_id"] = initial_bank_id

    if request.method == "POST":
        action = request.form.get("action", "save_review")
        try:
            if action == "cancel":
                cancel_smart_import(import_id, teacher_id, college_id)
                flash("Smart import cancelled and private source files removed.", "info")
                return redirect(url_for("teacher.smart_import"))

            if action == "add_blank":
                add_blank_review_question(import_id, teacher_id, college_id)
                flash("Added a blank question card. Complete it and save your review before importing.", "info")
                return redirect(url_for("teacher.smart_import_review", **review_url_args))

            review_questions = get_review_questions(import_id, teacher_id, college_id)
            save_review_questions(import_id, teacher_id, college_id, _review_updates_from_form(review_questions))
            if action == "save_review":
                flash("Review edits saved. Questions are still not imported.", "success")
                return redirect(url_for("teacher.smart_import_review", **review_url_args))

            if action == "commit":
                destination_choice = request.form.get("destination_choice", "")
                if ":" in destination_choice:
                    destination_type, raw_destination_id = destination_choice.split(":", 1)
                    try:
                        destination_id = int(raw_destination_id)
                    except ValueError:
                        raise SmartImportError("Choose a valid import destination.")
                else:
                    destination_type = destination_choice
                    destination_id = None
                result = commit_smart_import(
                    import_id, teacher_id, college_id,
                    destination_type=destination_type,
                    destination_id=destination_id,
                    destination_title=request.form.get("destination_title", ""),
                    subject=request.form.get("destination_subject", ""),
                    skip_duplicates=request.form.get("skip_duplicates") == "1",
                )
                flash(
                    f"Imported {result['imported']} question(s)"
                    + (f"; skipped {result['skipped']} duplicate(s)." if result["skipped"] else "."),
                    "success",
                )
                if result["destination_type"] == "quiz":
                    return redirect(url_for("teacher.manage_questions", quiz_id=result["destination_id"]))
                return redirect(url_for("teacher.question_bank_detail", bank_id=result["destination_id"]))
        except (SmartImportError, PermissionError, ValueError) as exc:
            flash(str(exc), "error")

    review_questions = get_review_questions(import_id, teacher_id, college_id)
    review_summary = {
        "total": len(review_questions),
        "selected": sum(1 for item in review_questions if item["selected"]),
        "requires_correction": sum(1 for item in review_questions if item["warnings"]),
        "duplicates": sum(1 for item in review_questions if item["duplicate_status"]),
    }
    return render_template(
        "teacher/smart_import_review.html",
        smart_import=smart_job,
        review_questions=review_questions,
        question_types=SUPPORTED_QUESTION_TYPES,
        quizzes=list_teacher_quizzes(teacher_id, college_id),
        banks=list_question_banks(teacher_id, college_id, include_shared=False),
        initial_quiz_id=request.args.get("quiz_id", type=int),
        initial_bank_id=request.args.get("bank_id", type=int),
        review_summary=review_summary,
    )


@teacher_bp.route("/smart-import/<int:import_id>/source/<int:source_index>")
@login_required
@teacher_required
def smart_import_source(import_id, source_index):
    """Streams an untrusted source document only to its owning teacher."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    try:
        source_path, original_name = get_import_source_path(import_id, source_index, teacher_id, college_id)
        return send_file(source_path, download_name=original_name, as_attachment=False, conditional=True)
    except (SmartImportError, PermissionError):
        flash("Original source file is unavailable or access is denied.", "error")
        return redirect(url_for("teacher.smart_import_review", import_id=import_id))


@teacher_bp.route("/question-banks", methods=["GET", "POST"])
@login_required
@teacher_required
def question_banks():
    """Lists and creates Question Banks."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    if request.method == "POST":
        action = request.form.get("action", "create_bank")
        try:
            if action == "create_bank":
                title = request.form.get("title", "").strip()
                subject = request.form.get("subject", "").strip()
                category = request.form.get("category", "General").strip()
                description = request.form.get("description", "").strip()
                is_shared = 1 if request.form.get("is_shared") else 0
                b_id = create_question_bank(college_id, teacher_id, title, subject, category, description, is_shared)
                flash(f"Question Bank '{title}' created!", "success")
                return redirect(url_for("teacher.question_bank_detail", bank_id=b_id))
        except Exception as e:
            flash(f"Error: {str(e)}", "error")

    banks = list_question_banks(teacher_id, college_id)
    return render_template("teacher/question_banks.html", banks=banks)


@teacher_bp.route("/question-banks/<int:bank_id>", methods=["GET", "POST"])
@login_required
@teacher_required
def question_bank_detail(bank_id):
    """Manages items inside a Question Bank (search, filter, create, CSV import, push to quiz)."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    bank = get_question_bank(bank_id, teacher_id, college_id)
    if not bank:
        flash("Question bank not found or access denied.", "error")
        return redirect(url_for("teacher.question_banks"))

    if request.method == "POST":
        action = request.form.get("action", "add_item")
        try:
            if action == "edit_bank":
                update_question_bank(
                    bank_id, teacher_id, college_id,
                    title=request.form.get("title", ""),
                    subject=request.form.get("subject", ""),
                    category=request.form.get("category", "General"),
                    description=request.form.get("description", ""),
                    is_shared=1 if request.form.get("is_shared") else 0
                )
                flash("Question bank details updated.", "success")
            elif action == "add_item":
                kwargs = _extract_question_form_kwargs(request.form, request.files)
                add_bank_item(bank_id, teacher_id, college_id, kwargs)
                flash("Question added to Question Bank.", "success")
            elif action == "delete_item":
                delete_bank_item(request.form.get("item_id", type=int), bank_id, teacher_id, college_id)
                flash("Question removed from bank.", "info")
            elif action == "push_to_quiz":
                target_quiz_id = request.form.get("target_quiz_id", type=int)
                selected_ids = request.form.getlist("item_ids")
                count = add_bank_items_to_quiz(bank_id, selected_ids, target_quiz_id, teacher_id, college_id)
                flash(f"Added {count} question(s) to examination.", "success")
            elif action == "import_csv":
                csv_file = request.files.get("csv_file")
                if not csv_file or not csv_file.filename:
                    raise ValueError("Please select a CSV file to import.")
                text = csv_file.read().decode("utf-8-sig", errors="replace")
                imported, errors = import_bank_from_csv(bank_id, text, teacher_id, college_id)
                flash(f"Imported {imported} questions from CSV." + (f" ({len(errors)} row(s) skipped)" if errors else ""), "success" if imported else "warning")
        except Exception as e:
            flash(f"Action failed: {str(e)}", "error")
        return redirect(url_for("teacher.question_bank_detail", bank_id=bank_id))

    search = request.args.get("q", "").strip()
    diff = request.args.get("difficulty", "").strip()
    q_type = request.args.get("question_type", "").strip()

    items = list_bank_items(bank_id, college_id, search=search, difficulty=diff, question_type=q_type)
    quizzes = list_teacher_quizzes(teacher_id, college_id)
    return render_template(
        "teacher/question_bank_detail.html",
        bank=bank,
        items=items,
        quizzes=quizzes,
        question_types=SUPPORTED_QUESTION_TYPES,
        search=search,
        selected_difficulty=diff,
        selected_type=q_type,
        is_owner=(bank["created_by"] == teacher_id)
    )


@teacher_bp.route("/question-banks/<int:bank_id>/delete", methods=["POST"])
@login_required
@teacher_required
def delete_bank_view(bank_id):
    """Deletes a Question Bank owned by the teacher."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    try:
        delete_question_bank(bank_id, teacher_id, college_id)
        flash("Question Bank deleted.", "success")
    except Exception as e:
        flash(f"Delete failed: {str(e)}", "error")
    return redirect(url_for("teacher.question_banks"))


@teacher_bp.route("/question-banks/<int:bank_id>/export")
@login_required
@teacher_required
def export_bank_view(bank_id):
    """Exports a Question Bank to CSV."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    try:
        csv_data = export_bank_to_csv(bank_id, teacher_id, college_id)
        return Response(
            csv_data,
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename=question_bank_{bank_id}.csv"}
        )
    except Exception as e:
        flash(f"Export failed: {str(e)}", "error")
        return redirect(url_for("teacher.question_banks"))


# ==============================================================================
# LIVE EXAM MONITORING
# ==============================================================================
@teacher_bp.route("/quizzes/<int:quiz_id>/monitor")
@login_required
@teacher_required
def monitor(quiz_id):
    """Real-time live monitoring cockpit for examination in progress."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    try:
        data = get_live_exam_monitor(quiz_id, teacher_id, college_id)
        return render_template("teacher/monitor.html", **data)
    except Exception as e:
        flash(f"Could not load exam monitor: {str(e)}", "error")
        return redirect(url_for("teacher.quizzes"))


# ==============================================================================
# MANUAL EVALUATION & SUBMISSION FILE DOWNLOADS
# ==============================================================================
@teacher_bp.route("/evaluations")
@login_required
@teacher_required
def evaluations():
    """Lists all student attempts requiring teacher grading."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    pending = get_pending_evaluations(teacher_id, college_id)
    return render_template("teacher/evaluations.html", pending_evaluations=pending)


@teacher_bp.route("/evaluations/<int:attempt_id>", methods=["GET", "POST"])
@login_required
@teacher_required
def evaluate_attempt(attempt_id):
    """Manual grading and score adjustment interface with per-question feedback."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    if request.method == "POST":
        overall_feedback = request.form.get("overall_feedback", "").strip()
        evaluation_payload = {}
        for key, val in request.form.items():
            if key.startswith("marks_"):
                q_id = key.split("_", 1)[1]
                awarded = float(val) if val not in (None, "") else 0.0
                fb = request.form.get(f"feedback_{q_id}", "").strip()
                evaluation_payload[q_id] = {
                    "awarded_marks": awarded,
                    "feedback": fb
                }

        try:
            save_manual_evaluation(attempt_id, teacher_id, college_id, evaluation_payload, overall_feedback)
            flash("Evaluation saved! Attempt score and eligibility updated.", "success")
            return redirect(url_for("teacher.evaluations"))
        except Exception as e:
            flash(f"Error saving evaluation: {str(e)}", "error")

    try:
        data = get_attempt_for_evaluation(attempt_id, teacher_id, college_id)
        return render_template("teacher/evaluate_attempt.html", **data)
    except Exception as e:
        flash(str(e), "error")
        return redirect(url_for("teacher.evaluations"))


@teacher_bp.route("/submissions/<path:subpath>")
@login_required
@teacher_required
def download_submission_file(subpath):
    """Serves a submitted file only to a teacher allowed to grade its quiz."""
    clean_rel = subpath.replace("\\", "/").lstrip("/")
    is_private = clean_rel.startswith("submissions/")
    is_legacy = clean_rel.startswith("uploads/submissions/")
    if not (is_private or is_legacy):
        flash("Invalid submission file path.", "error")
        return redirect(url_for("teacher.evaluations"))

    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    conn = get_db_connection()
    authorized = conn.execute("""
        SELECT q.id
        FROM answers ans
        JOIN quiz_attempts qa ON qa.id = ans.attempt_id
        JOIN quizzes q ON q.id = qa.quiz_id
        LEFT JOIN quiz_collaborators qc
            ON qc.quiz_id = q.id AND qc.teacher_id = ? AND qc.college_id = q.college_id
        WHERE ans.uploaded_file_path = ?
          AND q.college_id = ?
          AND (q.created_by = ? OR qc.permission IN ('edit', 'grade'))
        LIMIT 1
    """, (teacher_id, clean_rel, college_id, teacher_id)).fetchone()
    conn.close()

    if not authorized:
        flash("Access denied: You cannot download this submission.", "error")
        return redirect(url_for("teacher.evaluations"))

    if is_private:
        return send_from_directory(PRIVATE_SUBMISSIONS_FOLDER, clean_rel.split("/", 1)[1], as_attachment=True)

    # Backward compatibility for legacy records. Direct static access is
    # blocked in app.py, so these files remain teacher-only.
    static_dir = os.path.join(BASE_DIR, "static")
    return send_from_directory(static_dir, clean_rel, as_attachment=True)


@teacher_bp.route("/quizzes/<int:quiz_id>/toggle-results", methods=["POST"])
@login_required
@teacher_required
def toggle_results_publish(quiz_id):
    """Controls whether students can view results and answer keys."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    try:
        new_val = toggle_quiz_publish_results(quiz_id, teacher_id, college_id)
        msg = "Results published to students." if new_val == 1 else "Results hidden from students."
        flash(msg, "info")
    except Exception as e:
        flash(f"Error toggling results: {str(e)}", "error")
    return redirect(request.referrer or url_for("teacher.quizzes"))


# ==============================================================================
# RESULTS CENTER, REPORTS & ANALYTICS
# ==============================================================================
@teacher_bp.route("/results")
@login_required
@teacher_required
def results():
    """Result management cockpit with filtering, CSV export, and printable report."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    quiz_id = request.args.get("quiz_id", type=int)
    class_id = request.args.get("class_id", type=int)

    rows = get_teacher_results_report(teacher_id, college_id, quiz_id=quiz_id, class_id=class_id)
    quizzes = list_teacher_quizzes(teacher_id, college_id)
    classes = list_teacher_classes(teacher_id, college_id)

    return render_template(
        "teacher/results.html",
        results=rows,
        quizzes=quizzes,
        classes=classes,
        selected_quiz_id=quiz_id,
        selected_class_id=class_id
    )


@teacher_bp.route("/results/export")
@login_required
@teacher_required
def export_results():
    """Exports filtered teacher results to CSV."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    quiz_id = request.args.get("quiz_id", type=int)
    class_id = request.args.get("class_id", type=int)
    csv_data = export_teacher_results_csv(teacher_id, college_id, quiz_id=quiz_id, class_id=class_id)
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=examination_results.csv"}
    )


@teacher_bp.route("/results/export/<report_format>")
@login_required
@teacher_required
def export_results_advanced(report_format):
    """Downloads an authorized teacher report in Excel or PDF form."""
    if report_format not in ("xlsx", "pdf"):
        flash("Unsupported report format.", "error")
        return redirect(url_for("teacher.results"))
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    quiz_id = request.args.get("quiz_id", type=int)
    class_id = request.args.get("class_id", type=int)
    records = get_teacher_results_report(teacher_id, college_id, quiz_id=quiz_id, class_id=class_id)
    headers = ["Attempt ID", "Student", "Examination", "Subject", "Score", "Maximum", "Percentage", "Passed", "Status", "Submitted"]
    rows = [
        [
            row["attempt_id"], row["guest_name"] if row["is_guest"] else (row["full_name"] or row["username"]),
            row["quiz_title"], row["subject"], row["score"], row["max_marks"], row["percentage"],
            "Yes" if row["passed"] else "No", row["status"], row["submitted_at"],
        ]
        for row in records
    ]
    if report_format == "xlsx":
        content = export_xlsx(headers, rows, "Examination results")
        mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = "examination-results.xlsx"
    else:
        content = export_pdf("QuizMaster teacher examination report", headers, rows)
        mimetype = "application/pdf"
        filename = "examination-results.pdf"
    return Response(content, mimetype=mimetype, headers={"Content-Disposition": f"attachment; filename={filename}"})


@teacher_bp.route("/results/print")
@login_required
@teacher_required
def print_results_report():
    """Printable examination report view."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    quiz_id = request.args.get("quiz_id", type=int)
    class_id = request.args.get("class_id", type=int)
    rows = get_teacher_results_report(teacher_id, college_id, quiz_id=quiz_id, class_id=class_id)
    return render_template("teacher/print_report.html", results=rows)


@teacher_bp.route("/analytics")
@login_required
@teacher_required
def analytics():
    """Class performance distribution, subject averages, question accuracy, and interventions."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)
    class_id = request.args.get("class_id", type=int)

    data = get_class_analytics(teacher_id, college_id, class_id=class_id)
    assigned_classes = list_teacher_classes(teacher_id, college_id)

    return render_template(
        "teacher/analytics.html",
        analytics=data,
        classes=assigned_classes,
        selected_class_id=class_id
    )


@teacher_bp.route("/outcomes", methods=["GET", "POST"])
@login_required
@teacher_required
def outcomes():
    """Manage teacher-owned course outcomes and mappings to accessible questions."""
    teacher_id = session["user_id"]
    college_id = session.get("college_id", 1)
    if request.method == "POST":
        try:
            action = request.form.get("action")
            if action == "create":
                outcome_id = create_course_outcome(
                    teacher_id, college_id, request.form.get("subject"), request.form.get("outcome_code"),
                    request.form.get("description"), request.form.get("target_percentage"),
                )
                log_audit(teacher_id, session["username"], "CREATE_COURSE_OUTCOME", "course_outcomes", outcome_id, "Created course outcome")
                flash("Course outcome created.", "success")
            elif action == "map":
                map_question_to_outcome(
                    request.form.get("question_id", type=int), request.form.get("outcome_id", type=int),
                    teacher_id, college_id,
                )
                log_audit(teacher_id, session["username"], "MAP_COURSE_OUTCOME", "question_outcome_mappings", None, "Mapped question to course outcome")
                flash("Question mapped to the course outcome.", "success")
            else:
                raise ValueError("Unknown outcome action.")
            return redirect(url_for("teacher.outcomes"))
        except (ValueError, PermissionError) as exc:
            flash(str(exc), "error")
    return render_template(
        "teacher/outcomes.html",
        outcomes=list_teacher_outcomes(teacher_id, college_id),
        questions=list_teacher_questions_for_outcomes(teacher_id, college_id),
    )


@teacher_bp.route("/feedback", methods=["GET", "POST"])
@login_required
@teacher_required
def feedback():
    """Review and respond to feedback for accessible teacher examinations."""
    teacher_id = session["user_id"]
    college_id = session.get("college_id", 1)
    if request.method == "POST":
        try:
            feedback_id = request.form.get("feedback_id", type=int)
            respond_to_feedback(
                feedback_id, teacher_id, college_id, request.form.get("staff_response", ""),
                request.form.get("status", "Responded"),
            )
            log_audit(teacher_id, session["username"], "RESPOND_EXAM_FEEDBACK", "exam_feedback", feedback_id, "Responded to examination feedback")
            flash("Feedback response saved and the student was notified.", "success")
            return redirect(url_for("teacher.feedback"))
        except (ValueError, PermissionError) as exc:
            flash(str(exc), "error")
    return render_template("teacher/feedback.html", feedback_items=list_teacher_feedback(teacher_id, college_id), feedback_statuses=FEEDBACK_STATUSES)


@teacher_bp.route("/question-issues", methods=["GET", "POST"])
@login_required
@teacher_required
def question_issues():
    """Review reports from students without disclosing examination answers."""
    teacher_id = session["user_id"]
    college_id = session.get("college_id", 1)
    if request.method == "POST":
        try:
            issue_id = request.form.get("issue_id", type=int)
            resolve_question_issue(
                issue_id, teacher_id, college_id, request.form.get("status", ""), request.form.get("resolution", ""),
            )
            log_audit(teacher_id, session["username"], "UPDATE_QUESTION_ISSUE", "question_issues", issue_id, "Updated question issue")
            flash("Question issue updated.", "success")
            return redirect(url_for("teacher.question_issues"))
        except (ValueError, PermissionError) as exc:
            flash(str(exc), "error")
    return render_template("teacher/question_issues.html", issues=list_teacher_question_issues(teacher_id, college_id), issue_statuses=ISSUE_STATUSES)


@teacher_bp.route("/announcements", methods=["GET", "POST"])
@login_required
@teacher_required
def announcements():
    """Broadcasts announcements to assigned classes."""
    teacher_id = session.get("user_id")
    college_id = session.get("college_id", 1)

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()
        class_id = request.form.get("class_id")
        is_urgent = 1 if request.form.get("is_urgent") else 0

        if not title or not content:
            flash("Title and content are required.", "error")
        else:
            try:
                create_announcement(
                    college_id=college_id,
                    author_id=teacher_id,
                    class_id=int(class_id) if class_id else None,
                    title=title,
                    content=content,
                    is_urgent=is_urgent
                )
                flash("Announcement posted successfully!", "success")
                return redirect(url_for("teacher.announcements"))
            except Exception as e:
                flash(f"Failed to post announcement: {str(e)}", "error")

    announcement_list = list_announcements(college_id)
    assigned_classes = list_teacher_classes(teacher_id, college_id)

    return render_template(
        "teacher/announcements.html",
        announcements=announcement_list,
        classes=assigned_classes
    )
