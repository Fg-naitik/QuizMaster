"""
External Examination Delivery & Public Certificate Verification Routes
QuizMaster — Online Examination Management System

Handles:
- Secure link-based examination delivery (/exam/link/<token>)
- Guest access with optional password protection (zero private data leakage)
- Embedded examination delivery (/exam/embed/<token>) for LMS/iframe integration
- Public certificate authenticity verification (/verify-certificate)
"""

import secrets
from datetime import datetime, timezone
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, make_response
from werkzeug.security import generate_password_hash
from database import get_db_connection
from services.quiz_service import (
    get_quiz_by_token, get_questions_for_student,
    start_quiz_attempt, get_attempt_detail
)
from services.grading_service import grade_attempt
from services.certificate_service import get_certificate_by_code
from routes.student import extract_student_submission


delivery_bp = Blueprint("delivery", __name__)


def _get_or_create_guest_system_user(college_id):
    """Returns a dedicated guest candidate system user ID without exposing real student records."""
    conn = get_db_connection()
    row = conn.execute("SELECT id FROM users WHERE username = 'guest_candidate'").fetchone()
    if row:
        uid = row["id"]
        conn.close()
        return uid
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO users (username, email, password, role, college_id, full_name, status)
        VALUES ('guest_candidate', 'guest@system.local', ?, 'guest', ?, 'Guest Candidate', 'active')
    """, (generate_password_hash(secrets.token_hex(24)), college_id or 1))
    uid = cursor.lastrowid
    conn.commit()
    conn.close()
    return uid


@delivery_bp.route("/exam/link/<token>", methods=["GET", "POST"])
def link_landing(token):
    """Landing and entry gate for link-based or guest-accessible examinations."""
    quiz = get_quiz_by_token(token)
    if not quiz:
        flash("Invalid or expired examination link.", "error")
        return redirect(url_for("index"))

    if quiz["access_mode"] == "registered" and not session.get("user_id"):
        flash("Please sign in to take this registered examination.", "warning")
        return redirect(url_for("auth.login", next=request.path))

    if request.method == "POST":
        access_password = request.form.get("access_password", "").strip()
        guest_name = request.form.get("guest_name", "").strip()
        guest_email = request.form.get("guest_email", "").strip()

        if session.get("user_id"):
            user_id = session["user_id"]
            is_guest = False
            g_token = None
        else:
            if not quiz["allow_guest"]:
                flash("Guest access is disabled for this examination. Please log in.", "warning")
                return redirect(url_for("auth.login", next=request.path))
            if not guest_name:
                flash("Please enter your full name to begin.", "error")
                return render_template("delivery/link_entry.html", quiz=quiz, is_embed=False)
            user_id = _get_or_create_guest_system_user(quiz["college_id"])
            is_guest = True
            g_token = session.get("guest_token") or secrets.token_urlsafe(16)
            session["guest_token"] = g_token

        try:
            attempt_id, _, _ = start_quiz_attempt(
                user_id=user_id,
                quiz_id=quiz["id"],
                ip_address=request.remote_addr,
                access_password=access_password,
                is_guest=is_guest,
                guest_name=guest_name or None,
                guest_email=guest_email or None,
                guest_token=g_token,
            )
            return redirect(url_for("delivery.link_take", token=token, attempt_id=attempt_id))
        except (ValueError, PermissionError) as e:
            flash(str(e), "error")

    return render_template("delivery/link_entry.html", quiz=quiz, is_embed=False)


@delivery_bp.route("/exam/embed/<token>", methods=["GET", "POST"])
def embed_landing(token):
    """Iframe-compatible embedded examination delivery."""
    quiz = get_quiz_by_token(token)
    if not quiz or not quiz["allow_embed"]:
        return make_response("<h3>Embedding is not enabled for this examination.</h3>", 403)

    if request.method == "POST":
        access_password = request.form.get("access_password", "").strip()
        guest_name = request.form.get("guest_name", "").strip()
        guest_email = request.form.get("guest_email", "").strip()

        if session.get("user_id"):
            user_id = session["user_id"]
            is_guest = False
            g_token = None
        else:
            if not quiz["allow_guest"]:
                return make_response("<h3>Guest access must be enabled to embed for public visitors.</h3>", 403)
            if not guest_name:
                resp = make_response(render_template("delivery/link_entry.html", quiz=quiz, is_embed=True, error="Full name is required."))
                resp.headers["X-Frame-Options"] = "ALLOWALL"
                return resp
            user_id = _get_or_create_guest_system_user(quiz["college_id"])
            is_guest = True
            g_token = session.get("guest_token") or secrets.token_urlsafe(16)
            session["guest_token"] = g_token

        try:
            attempt_id, _, _ = start_quiz_attempt(
                user_id=user_id,
                quiz_id=quiz["id"],
                ip_address=request.remote_addr,
                access_password=access_password,
                is_guest=is_guest,
                guest_name=guest_name or None,
                guest_email=guest_email or None,
                guest_token=g_token,
            )
            return redirect(url_for("delivery.link_take", token=token, attempt_id=attempt_id, embed=1))
        except (ValueError, PermissionError) as e:
            resp = make_response(render_template("delivery/link_entry.html", quiz=quiz, is_embed=True, error=str(e)))
            resp.headers["X-Frame-Options"] = "ALLOWALL"
            return resp

    resp = make_response(render_template("delivery/link_entry.html", quiz=quiz, is_embed=True))
    resp.headers["X-Frame-Options"] = "ALLOWALL"
    return resp


@delivery_bp.route("/exam/link/<token>/take/<int:attempt_id>")
def link_take(token, attempt_id):
    """Renders link/guest examination interface without exposing private data."""
    quiz = get_quiz_by_token(token)
    if not quiz:
        flash("Invalid examination link.", "error")
        return redirect(url_for("index"))

    is_embed = request.args.get("embed") == "1" and bool(quiz["allow_embed"])
    user_id = session.get("user_id")
    g_token = session.get("guest_token")

    try:
        data = get_attempt_detail(attempt_id, user_id=user_id, is_admin=False, guest_token=g_token if not user_id else None)
    except PermissionError:
        flash("Unauthorized attempt access.", "error")
        return redirect(url_for("delivery.link_landing", token=token))

    if not data or data["attempt"]["quiz_id"] != quiz["id"]:
        flash("Attempt not found.", "error")
        return redirect(url_for("delivery.link_landing", token=token))

    attempt = data["attempt"]
    if attempt["status"] in ("completed", "timed_out"):
        return redirect(url_for("delivery.link_result", token=token, attempt_id=attempt_id, embed=1 if is_embed else 0))

    questions = get_questions_for_student(quiz["id"], attempt_id=attempt_id)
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

    resp = make_response(render_template(
        "delivery/link_take.html",
        quiz=quiz,
        attempt=attempt,
        questions=questions,
        remaining_seconds=remaining_seconds,
        duration_minutes=duration_mins,
        token=token,
        is_embed=is_embed
    ))
    if is_embed:
        resp.headers["X-Frame-Options"] = "ALLOWALL"
    return resp


@delivery_bp.route("/exam/link/<token>/submit/<int:attempt_id>", methods=["POST"])
def link_submit(token, attempt_id):
    """Submits a link/guest examination attempt."""
    quiz = get_quiz_by_token(token)
    if not quiz:
        flash("Invalid examination link.", "error")
        return redirect(url_for("index"))

    is_embed = request.args.get("embed") == "1"
    user_id = session.get("user_id")
    g_token = session.get("guest_token")

    data = get_attempt_detail(attempt_id, user_id=user_id, is_admin=False, guest_token=g_token if not user_id else None)
    if not data:
        flash("Unauthorized attempt.", "error")
        return redirect(url_for("delivery.link_landing", token=token))

    user_answers, uploaded_files = extract_student_submission(request.form, request.files)
    is_timeout = request.form.get("is_timeout") == "1"
    grade_attempt(
        attempt_id, user_answers,
        user_id=data["attempt"]["user_id"],
        is_timeout=is_timeout,
        uploaded_files=uploaded_files
    )
    return redirect(url_for("delivery.link_result", token=token, attempt_id=attempt_id, embed=1 if is_embed else 0))


@delivery_bp.route("/exam/link/<token>/result/<int:attempt_id>")
def link_result(token, attempt_id):
    """Displays link/guest attempt results respecting result visibility."""
    quiz = get_quiz_by_token(token)
    if not quiz:
        return redirect(url_for("index"))

    is_embed = request.args.get("embed") == "1"
    user_id = session.get("user_id")
    g_token = session.get("guest_token")

    data = get_attempt_detail(attempt_id, user_id=user_id, is_admin=False, guest_token=g_token if not user_id else None)
    if not data:
        flash("Result not accessible.", "error")
        return redirect(url_for("delivery.link_landing", token=token))

    resp = make_response(render_template(
        "delivery/link_result.html",
        attempt=data["attempt"],
        review=data["review"],
        is_embed=is_embed
    ))
    if is_embed:
        resp.headers["X-Frame-Options"] = "ALLOWALL"
    return resp


# ==============================================================================
# PUBLIC CERTIFICATE VERIFICATION
# ==============================================================================
@delivery_bp.route("/verify-certificate", methods=["GET", "POST"])
@delivery_bp.route("/verify-certificate/<cert_code>")
def verify_certificate(cert_code=None):
    """Public verification endpoint for validating QuizMaster certificate codes."""
    code = (cert_code or request.args.get("code") or request.form.get("code") or "").strip().upper()
    cert = get_certificate_by_code(code) if code else None
    return render_template("delivery/verify_certificate.html", code=code, cert=cert)
