"""
Student Portal & Quiz Taking Routes

Features:
- Student dashboard with personal analytics, assigned exams, & campus notices
- College-isolated and class/assignment-aware quiz catalog
- Secure exam session taking (answers concealed) across all 8 question formats
- Synchronized server-enforced countdown timer & auto-save draft recovery
- Tab-switch / focus-loss integrity logging
- Atomic quiz submission with file upload validation & latency profiling
- Result display respecting instructor result-release & answer-key visibility rules
- Full attempt history & earned certificates
"""

import json
from datetime import datetime, timezone
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify
from routes.auth import login_required
from services.quiz_service import (
    get_available_quizzes, get_quiz_by_id, get_questions_for_student,
    start_quiz_attempt, get_attempt_detail, get_student_attempts,
    save_attempt_autosave, log_integrity_event
)
from services.grading_service import grade_attempt, AttemptNotFoundError
from services.tenant_service import get_student_class, list_announcements, get_college_by_id
from services.certificate_service import get_student_certificates, get_certificate_by_code
from services.media_service import save_uploaded_file
from services.analytics_service import get_student_performance_analytics
from services.engagement_service import (
    create_exam_feedback, create_question_issue, list_student_feedback,
    list_student_feedback_candidates, list_student_question_issues,
    list_student_reportable_questions,
)


student_bp = Blueprint("student", __name__, url_prefix="/student")


def extract_student_submission(form, files):
    """
    Extracts answers across all 8 question formats from HTML form & uploaded files.
    Shared by both Student Portal and Link/Guest delivery routes.
    Returns: (user_answers_dict, uploaded_files_dict)
    """
    user_answers = {}
    matching_buckets = {}
    blank_buckets = {}

    # Track multi-value checkboxes and simple fields
    for key in form.keys():
        if key.startswith("question_") and "_match_" in key:
            # Format: question_<qid>_match_<idx>
            parts = key.split("_match_", 1)
            q_id = parts[0].replace("question_", "")
            idx = parts[1]
            matching_buckets.setdefault(q_id, {})[idx] = form.get(key, "").strip()
        elif key.startswith("question_") and "_blank_" in key:
            # Format: question_<qid>_blank_<idx>
            parts = key.split("_blank_", 1)
            q_id = parts[0].replace("question_", "")
            idx = int(parts[1]) if parts[1].isdigit() else 0
            blank_buckets.setdefault(q_id, {})[idx] = form.get(key, "").strip()
        elif key.startswith("question_multi_"):
            # Format: question_multi_<qid>
            q_id = key.replace("question_multi_", "")
            user_answers[q_id] = form.getlist(key)
        elif key.startswith("question_"):
            q_id = key.replace("question_", "")
            vals = form.getlist(key)
            user_answers[q_id] = vals if len(vals) > 1 else (vals[0] if vals else "")

    for q_id, mapping in matching_buckets.items():
        user_answers[q_id] = mapping

    for q_id, idx_map in blank_buckets.items():
        ordered = [idx_map.get(i, "") for i in range(max(idx_map.keys()) + 1)]
        user_answers[q_id] = ordered

    uploaded_files = {}
    if files:
        for fkey, fobj in files.items():
            if fkey.startswith("file_question_") and fobj and fobj.filename:
                q_id = fkey.replace("file_question_", "")
                rel_path, _, orig_name = save_uploaded_file(fobj, category="submissions")
                uploaded_files[q_id] = {"path": rel_path, "name": orig_name}

    return user_answers, uploaded_files


@student_bp.route("/dashboard")
@login_required
def dashboard():
    """Student dashboard displaying key metrics, class assignments, and announcements."""
    user_id = session["user_id"]
    college_id = session.get("college_id", 1)

    student_class = get_student_class(user_id, college_id)
    class_id = student_class["id"] if student_class else None

    available_quizzes = get_available_quizzes(
        published_only=True, college_id=college_id, user_id=user_id, class_id=class_id
    )


    past_attempts = get_student_attempts(user_id)
    college = get_college_by_id(college_id)
    announcements = list_announcements(college_id, class_id=class_id)[:3]
    certs = get_student_certificates(user_id)

    completed_attempts = [a for a in past_attempts if a["status"] in ("completed", "timed_out")]
    published_completed = [a for a in completed_attempts if a["results_published"] == 1]
    total_completed = len(completed_attempts)
    avg_score = round(sum(a["percentage"] for a in published_completed) / len(published_completed), 1) if published_completed else 0.0
    highest_score = max((a["percentage"] for a in published_completed), default=0.0)

    return render_template(
        "student/dashboard.html",
        quizzes=available_quizzes[:6],
        total_quizzes=len(available_quizzes),
        attempts=past_attempts[:5],
        total_attempts=total_completed,
        avg_score=avg_score,
        highest_score=highest_score,
        student_class=student_class,
        college=college,
        announcements=announcements,
        certificate_count=len(certs)
    )


@student_bp.route("/performance")
@login_required
def performance():
    """Show personal subject and topic performance for published results only."""
    return render_template(
        "student/performance.html",
        analytics=get_student_performance_analytics(session["user_id"], session.get("college_id", 1)),
    )


@student_bp.route("/feedback", methods=["GET", "POST"])
@login_required
def feedback():
    """Lets a student comment on one of their submitted examinations."""
    user_id = session["user_id"]
    college_id = session.get("college_id", 1)
    if request.method == "POST":
        try:
            create_exam_feedback(
                user_id, college_id, request.form.get("attempt_id", type=int),
                request.form.get("rating"), request.form.get("comments", ""),
            )
            flash("Thank you. Your examination feedback was saved for review.", "success")
            return redirect(url_for("student.feedback"))
        except (ValueError, PermissionError) as exc:
            flash(str(exc), "error")
    return render_template(
        "student/feedback.html",
        candidates=list_student_feedback_candidates(user_id, college_id),
        feedback_items=list_student_feedback(user_id, college_id),
        selected_attempt_id=request.args.get("attempt_id", type=int),
    )


@student_bp.route("/question-issues", methods=["GET", "POST"])
@login_required
def question_issues():
    """Allows students to report a question from an examination they completed."""
    user_id = session["user_id"]
    college_id = session.get("college_id", 1)
    if request.method == "POST":
        try:
            create_question_issue(
                user_id, college_id, request.form.get("question_id", type=int), request.form.get("details", ""),
            )
            flash("Question issue submitted for instructor review.", "success")
            return redirect(url_for("student.question_issues"))
        except (ValueError, PermissionError) as exc:
            flash(str(exc), "error")
    return render_template(
        "student/question_issues.html",
        questions=list_student_reportable_questions(user_id, college_id),
        issues=list_student_question_issues(user_id, college_id),
    )


@student_bp.route("/quizzes")
def quizzes():
    """Catalog of published quizzes accessible to this visitor or student."""
    search_q = request.args.get("q", "").strip()
    user_id = session.get("user_id")
    college_id = session.get("college_id", 1) if user_id else None
    class_id = None
    if user_id:
        cls = get_student_class(user_id, college_id)
        class_id = cls["id"] if cls else None

    available_quizzes = get_available_quizzes(
        search_query=search_q, published_only=True,
        college_id=college_id, user_id=user_id, class_id=class_id
    )
    return render_template("student/quizzes.html", quizzes=available_quizzes, search_query=search_q)


@student_bp.route("/quizzes/<int:quiz_id>/start", methods=["POST"])
@login_required
def start_quiz(quiz_id):
    """Starts a new attempt or resumes an active in-progress attempt."""
    user_id = session["user_id"]
    college_id = session.get("college_id", 1)
    access_password = request.form.get("access_password")

    quiz = get_quiz_by_id(quiz_id)
    if not quiz or (quiz["college_id"] and quiz["college_id"] != college_id):
        flash("Examination not found in your institution.", "error")
        return redirect(url_for("student.quizzes"))

    try:
        attempt_id, is_new, _ = start_quiz_attempt(
            user_id=user_id,
            quiz_id=quiz_id,
            ip_address=request.remote_addr,
            access_password=access_password
        )
        return redirect(url_for("student.take_quiz", attempt_id=attempt_id))
    except (ValueError, PermissionError) as e:
        flash(str(e), "error")
        return redirect(url_for("student.quizzes"))


@student_bp.route("/attempts/<int:attempt_id>/take")
@login_required
def take_quiz(attempt_id):
    """Renders the live quiz interface with concealed keys and server countdown."""
    user_id = session["user_id"]
    data = get_attempt_detail(attempt_id, user_id=user_id, is_admin=False)

    if not data:
        flash("Attempt not found or unauthorized.", "error")
        return redirect(url_for("student.dashboard"))

    attempt = data["attempt"]

    if attempt["status"] in ("completed", "timed_out"):
        return redirect(url_for("student.result", attempt_id=attempt_id))

    quiz_id = attempt["quiz_id"]
    questions = get_questions_for_student(quiz_id, attempt_id=attempt_id)

    if not questions:
        flash("No questions found for this quiz.", "warning")
        return redirect(url_for("student.quizzes"))

    duration_mins = attempt["quiz_duration"]
    duration_seconds = duration_mins * 60

    elapsed_seconds = 0
    if attempt["started_at"]:
        try:
            start_dt = datetime.strptime(str(attempt["started_at"]).split(".")[0], "%Y-%m-%d %H:%M:%S")
            now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
            elapsed_seconds = max(0, int((now_utc - start_dt).total_seconds()))
        except Exception:
            elapsed_seconds = 0

    remaining_seconds = max(0, duration_seconds - elapsed_seconds)

    if remaining_seconds <= 0 and elapsed_seconds > 0:
        grade_attempt(attempt_id, {}, user_id=user_id, is_timeout=True)
        flash("Your quiz duration has expired. Answers have been automatically recorded.", "info")
        return redirect(url_for("student.result", attempt_id=attempt_id))

    draft_answers = {}
    if attempt.get("draft_answers_json"):
        try:
            draft_answers = json.loads(attempt["draft_answers_json"])
        except Exception:
            draft_answers = {}

    bookmarks = []
    if attempt.get("bookmarks_json"):
        try:
            bookmarks = json.loads(attempt["bookmarks_json"])
        except Exception:
            bookmarks = []

    return render_template(
        "student/attempt.html",
        attempt=attempt,
        questions=questions,
        remaining_seconds=remaining_seconds,
        duration_minutes=duration_mins,
        draft_answers=draft_answers,
        bookmarks=bookmarks
    )


@student_bp.route("/attempts/<int:attempt_id>/autosave", methods=["POST"])
@login_required
def autosave_attempt(attempt_id):
    """Auto-saves draft student responses and bookmarks without finalizing attempt."""
    user_id = session["user_id"]
    payload = request.get_json(silent=True) or {}
    draft_answers = payload.get("answers", {})
    bookmarks = payload.get("bookmarks")
    try:
        saved = save_attempt_autosave(attempt_id, user_id, draft_answers, bookmarks=bookmarks)
        return jsonify({"saved": saved})
    except PermissionError:
        return jsonify({"error": "Unauthorized"}), 403
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@student_bp.route("/attempts/<int:attempt_id>/log-event", methods=["POST"])
@login_required
def log_attempt_event(attempt_id):
    """Logs tab switch / focus loss events for examination integrity review."""
    user_id = session["user_id"]
    payload = request.get_json(silent=True) or {}
    event_type = payload.get("event_type", "tab_switch")
    details = payload.get("details", "")
    ok = log_integrity_event(attempt_id, event_type, details, ip_address=request.remote_addr, user_id=user_id)
    return jsonify({"logged": ok})


@student_bp.route("/attempts/<int:attempt_id>/submit", methods=["POST"])
@login_required
def submit_quiz(attempt_id):
    """Evaluates submitted answers server-side in an atomic transaction."""
    user_id = session["user_id"]
    is_timeout = request.form.get("is_timeout") == "1"

    try:
        user_answers, uploaded_files = extract_student_submission(request.form, request.files)
        result = grade_attempt(
            attempt_id, user_answers, user_id=user_id,
            is_timeout=is_timeout, uploaded_files=uploaded_files
        )
        attempt_info = get_attempt_detail(attempt_id, user_id=user_id, is_admin=False)
        if attempt_info and attempt_info["attempt"].get("results_published") == 0:
            flash("Examination submitted! Results will be available once published by your instructor.", "success")
        else:
            flash(
                f"Quiz submitted successfully! Score: {result['score']}/{result['max_marks']} "
                f"({result['percentage']}%) in {result['latency_ms']} ms.",
                "success"
            )
        return redirect(url_for("student.result", attempt_id=attempt_id))
    except AttemptNotFoundError:
        flash("Attempt not found.", "error")
        return redirect(url_for("student.dashboard"))
    except PermissionError:
        flash("Unauthorized attempt.", "error")
        return redirect(url_for("student.dashboard"))
    except ValueError as e:
        flash(f"Validation error: {str(e)}", "error")
        return redirect(url_for("student.take_quiz", attempt_id=attempt_id))
    except Exception as e:
        flash(f"Submission error: {str(e)}", "error")
        return redirect(url_for("student.take_quiz", attempt_id=attempt_id))


@student_bp.route("/attempts/<int:attempt_id>/result")
@login_required
def result(attempt_id):
    user_id = session["user_id"]
    try:
        data = get_attempt_detail(attempt_id, user_id=user_id, is_admin=False)
    except PermissionError:
        flash("Unauthorized attempt access.", "error")
        return redirect(url_for("student.dashboard"))

    if not data:
        flash("Attempt record not found.", "error")
        return redirect(url_for("student.dashboard"))

    attempt = data["attempt"]
    review = data["review"]

    def _has_response(r):
        return bool(
            r.get("selected_answer") or r.get("descriptive_answer")
            or r.get("uploaded_file_name")
            or (r.get("response_json") and r["response_json"] not in ("[]", "{}"))
        )

    correct_count = sum(1 for r in review if r.get("is_correct") == 1)
    answered_count = sum(1 for r in review if _has_response(r))
    incorrect_count = sum(1 for r in review if _has_response(r) and r.get("is_correct") == 0)
    unanswered_count = len(review) - answered_count

    pct = attempt["percentage"]
    if pct >= 90:
        grade = "A+"
        grade_badge = "badge-success"
    elif pct >= 80:
        grade = "A"
        grade_badge = "badge-success"
    elif pct >= 70:
        grade = "B"
        grade_badge = "badge-primary"
    elif pct >= 60:
        grade = "C"
        grade_badge = "badge-warning"
    elif pct >= 50:
        grade = "D"
        grade_badge = "badge-warning"
    else:
        grade = "F"
        grade_badge = "badge-danger"

    return render_template(
        "student/result.html",
        attempt=attempt,
        review=review,
        correct_count=correct_count,
        incorrect_count=incorrect_count,
        unanswered_count=unanswered_count,
        grade=grade,
        grade_badge=grade_badge
    )


@student_bp.route("/history")
@login_required
def history():
    """History of all previous quiz attempts made by the student."""
    user_id = session["user_id"]
    attempts = get_student_attempts(user_id)
    return render_template("student/history.html", attempts=attempts)


@student_bp.route("/certificates")
@login_required
def certificates():
    """Lists all earned certificates for the logged-in student."""
    user_id = session["user_id"]
    certs = get_student_certificates(user_id)
    return render_template("student/certificates.html", certificates=certs)


@student_bp.route("/certificates/<cert_code>")
@login_required
def view_certificate(cert_code):
    """Printable certificate view."""
    cert = get_certificate_by_code(cert_code)
    if not cert or cert["revoked"]:
        flash("Certificate not found.", "error")
        return redirect(url_for("student.certificates"))
    if cert["user_id"] != session["user_id"] and session.get("role") not in ("admin", "teacher", "assistant_teacher"):
        flash("Unauthorized access to certificate.", "error")
        return redirect(url_for("student.certificates"))
    return render_template("student/certificate_view.html", cert=cert)
