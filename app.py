"""
QuizMaster — Online Quiz System
Main Application Entrypoint
"""

import os
import secrets
from flask import Flask, redirect, url_for, session, render_template, request, abort, send_from_directory
from config import (
    SECRET_KEY, APP_TITLE, SESSION_COOKIE_HTTPONLY,
    SESSION_COOKIE_SAMESITE, PERMANENT_SESSION_LIFETIME,
    WTF_CSRF_ENABLED, MAX_CONTENT_LENGTH, SMART_IMPORT_MAX_FILE_SIZE,
    SMART_IMPORT_MAX_PAGES, SMART_IMPORT_MAX_IMAGES
)
from database import init_database
from routes.auth import auth_bp
from routes.student import student_bp
from routes.admin import admin_bp
from routes.teacher import teacher_bp
from routes.quality import quality_bp
from routes.portal import portal_bp
from routes.help import help_bp
from routes.delivery import delivery_bp
from routes.api import api_bp
from services.quiz_service import get_available_quizzes
from services.tenant_service import get_college_by_id


def _get_or_create_csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(24)
        session["_csrf_token"] = token
    return token


def create_app(test_config=None):
    """Flask Application Factory."""
    app = Flask(__name__)

    # Configuration
    app.secret_key = SECRET_KEY
    app.config["SESSION_COOKIE_HTTPONLY"] = SESSION_COOKIE_HTTPONLY
    app.config["SESSION_COOKIE_SAMESITE"] = SESSION_COOKIE_SAMESITE
    app.config["PERMANENT_SESSION_LIFETIME"] = PERMANENT_SESSION_LIFETIME
    app.config["WTF_CSRF_ENABLED"] = WTF_CSRF_ENABLED
    app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
    app.config["SMART_IMPORT_MAX_FILE_SIZE"] = SMART_IMPORT_MAX_FILE_SIZE
    app.config["SMART_IMPORT_MAX_PAGES"] = SMART_IMPORT_MAX_PAGES
    app.config["SMART_IMPORT_MAX_IMAGES"] = SMART_IMPORT_MAX_IMAGES

    if test_config:
        app.config.update(test_config)

    # Initialize database tables and seeds
    with app.app_context():
        init_database(app.config.get("DATABASE_PATH"))

    # Register blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(teacher_bp)
    app.register_blueprint(quality_bp)
    app.register_blueprint(portal_bp)
    app.register_blueprint(help_bp)
    app.register_blueprint(delivery_bp)
    app.register_blueprint(api_bp)

    @app.before_request
    def verify_csrf_token():
        # Student answer uploads are private records. Older installations may
        # still contain files below static/uploads/submissions; block direct
        # static access and require the guarded teacher download endpoint.
        if request.path.replace("\\", "/").startswith("/static/uploads/submissions/"):
            abort(404)
        if not app.config.get("WTF_CSRF_ENABLED", True):
            return
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if request.path.startswith("/api/"):
                return
            expected = session.get("_csrf_token")
            provided = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
            if not expected or not provided or not secrets.compare_digest(str(expected), str(provided)):
                abort(403)

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if "X-Frame-Options" not in response.headers:
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
        return response

    # Context processor for global template variables
    @app.context_processor
    def inject_global_context():
        college_id = session.get("college_id", 1)
        college_name = "Apex Institute of Technology"
        try:
            if session.get("user_id"):
                c = get_college_by_id(college_id)
                if c:
                    college_name = c["name"]
        except Exception:
            pass

        unread_notifications = 0
        notification_preview = []
        if session.get("user_id"):
            try:
                from services.engagement_service import list_notifications, unread_notification_count
                unread_notifications = unread_notification_count(session["user_id"], college_id)
                notification_preview = list_notifications(session["user_id"], college_id)[:5]
            except Exception:
                unread_notifications = 0
                notification_preview = []

        return {
            "APP_TITLE": APP_TITLE,
            "college_name": college_name,
            "csrf_token": _get_or_create_csrf_token,
            "current_user": {
                "id": session.get("user_id"),
                "username": session.get("username"),
                "email": session.get("email"),
                "role": session.get("role"),
                "full_name": session.get("full_name") or session.get("username"),
                "college_id": college_id
            },
            "unread_notification_count": unread_notifications,
            "notification_preview": notification_preview,
        }

    # Public landing page
    @app.route("/")
    def index():
        available_quizzes = get_available_quizzes(published_only=True)
        return render_template(
            "index.html",
            quizzes=available_quizzes[:6],
            total_quizzes=len(available_quizzes)
        )

    # Friendly redirect for public quizzes
    @app.route("/quizzes")
    def public_quizzes():
        return redirect(url_for("student.quizzes"))

    @app.route("/service-worker.js")
    def service_worker():
        """Serve a static-only worker without caching authenticated page data."""
        response = send_from_directory(app.static_folder, "js/service-worker.js", mimetype="application/javascript")
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Service-Worker-Allowed"] = "/"
        return response

    # Error Handlers
    @app.errorhandler(404)
    def page_not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(403)
    def access_forbidden(e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(500)
    def internal_server_error(e):
        return render_template("errors/500.html"), 500

    return app


# Module-level application instance for WSGI servers & development
app = create_app()


if __name__ == "__main__":
    print("=================================================================")
    print("  QuizMaster — Online Quiz System")
    print("  Server starting on http://127.0.0.1:5000")
    print("=================================================================")
    app.run(debug=True, host="127.0.0.1", port=5000)
