"""
Authentication & Authorization Routes

Features:
- Secure login and registration with Werkzeug password hashing
- Role-Based Access Control (RBAC) via @login_required, @admin_required, @student_required
- Audit logging for login, register, and logout events
- Form validation and duplicate checking
"""

from functools import wraps
import re
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db_connection
from services.quiz_service import log_audit


auth_bp = Blueprint("auth", __name__)


# ==============================================================================
# RBAC DECORATORS
# ==============================================================================
def login_required(f):
    """Enforces active session login."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return f(*args, **kwargs)
    return decorated_function


def admin_required(f):
    """Enforces access to the administrative portal."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Administrator login required.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        if session.get("role") != "admin":
            flash("Access denied: Administrative privileges required.", "error")
            return redirect(url_for("student.dashboard"))
        return f(*args, **kwargs)
    return decorated_function


def teacher_required(f):
    """Enforces teacher or assistant teacher role."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Teacher login required.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        if session.get("role") not in ("teacher", "assistant_teacher", "admin"):
            flash("Access denied: Faculty privileges required.", "error")
            return redirect(url_for("student.dashboard"))
        return f(*args, **kwargs)
    return decorated_function


def student_required(f):
    """Enforces student role."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login"))
        if session.get("role") not in ("student", "admin"):
            flash("Student access required.", "error")
            return redirect(url_for("auth.login"))
        return f(*args, **kwargs)
    return decorated_function


def redirect_by_role(role):
    """Helper to redirect authenticated users to their corresponding dashboard."""
    if role == "admin":
        return redirect(url_for("admin.dashboard"))
    if role in ("teacher", "assistant_teacher"):
        return redirect(url_for("teacher.dashboard"))
    return redirect(url_for("student.dashboard"))


# ==============================================================================
# AUTHENTICATION ROUTES
# ==============================================================================
@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Student registration endpoint."""
    if "user_id" in session:
        return redirect_by_role(session.get("role"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        # Validation
        if not username or not email or not password:
            flash("All fields are required.", "error")
            return render_template("auth/register.html", username=username, email=email)

        if len(username) < 3 or len(username) > 30:
            flash("Username must be between 3 and 30 characters.", "error")
            return render_template("auth/register.html", username=username, email=email)

        if not re.match(r"^[\w.-]+$", username):
            flash("Username can only contain letters, numbers, dots, and underscores.", "error")
            return render_template("auth/register.html", username=username, email=email)

        email_regex = r"^[\w\.-]+@[\w\.-]+\.\w+$"
        if not re.match(email_regex, email):
            flash("Please enter a valid email address.", "error")
            return render_template("auth/register.html", username=username, email=email)

        if len(password) < 6:
            flash("Password must contain at least 6 characters.", "error")
            return render_template("auth/register.html", username=username, email=email)

        if confirm_password and password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("auth/register.html", username=username, email=email)

        conn = get_db_connection()
        existing = conn.execute("""
            SELECT username, email FROM users
            WHERE username = ? OR email = ?
        """, (username, email)).fetchone()

        if existing:
            conn.close()
            if existing["username"] == username:
                flash("This username is already taken. Please choose another.", "error")
            else:
                flash("An account with this email already exists.", "error")
            return render_template("auth/register.html", username=username, email=email)

        # Hash and persist
        hashed_pw = generate_password_hash(password)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO users (username, email, password, role)
            VALUES (?, ?, ?, 'student')
        """, (username, email, hashed_pw))
        user_id = cursor.lastrowid
        conn.commit()
        conn.close()

        log_audit(user_id, username, "USER_REGISTER", "users", user_id, f"Registered new student account: {email}", request.remote_addr)

        flash("Registration successful! You may now log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """User login endpoint for administrators, teachers, and students."""
    if "user_id" in session:
        return redirect_by_role(session.get("role"))

    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not identifier or not password:
            flash("Please enter both username/email and password.", "error")
            return render_template("auth/login.html", identifier=identifier)

        conn = get_db_connection()
        user = conn.execute("""
            SELECT * FROM users
            WHERE username = ? OR email = ?
        """, (identifier, identifier.lower())).fetchone()

        if user and check_password_hash(user["password"], password):
            user_keys = user.keys()
            if "status" in user_keys and user["status"] != "active":
                conn.close()
                flash("Your account is currently inactive or suspended.", "error")
                return render_template("auth/login.html", identifier=identifier)

            c_id = user["college_id"] if "college_id" in user_keys else 1
            if c_id:
                col = conn.execute("SELECT status FROM colleges WHERE id = ?", (c_id,)).fetchone()
                if col and col["status"] != "active":
                    conn.close()
                    flash("Your institution's access is currently suspended. Contact platform support.", "error")
                    return render_template("auth/login.html", identifier=identifier)

            conn.close()

            # Session initialization
            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["email"] = user["email"]
            session["role"] = user["role"]
            session["college_id"] = c_id
            session["full_name"] = user["full_name"] if "full_name" in user_keys and user["full_name"] else user["username"]

            log_audit(user["id"], user["username"], "USER_LOGIN", "users", user["id"], f"Successful login from {request.remote_addr}", request.remote_addr)

            flash(f"Welcome back, {session['full_name']}!", "success")

            next_url = request.args.get("next")
            if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)

            return redirect_by_role(user["role"])

        conn.close()
        flash("Invalid username/email or password.", "error")
        return render_template("auth/login.html", identifier=identifier)

    return render_template("auth/login.html")


@auth_bp.route("/logout")
def logout():
    """Terminates session safely."""
    user_id = session.get("user_id")
    username = session.get("username")

    if user_id and username:
        log_audit(user_id, username, "USER_LOGOUT", "users", user_id, "User logged out", request.remote_addr)

    session.clear()
    flash("You have been safely logged out.", "info")
    return redirect(url_for("auth.login"))

