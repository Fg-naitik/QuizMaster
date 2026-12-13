"""
Configuration module for QuizMaster — Online Quiz System
"""

import os
import secrets

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# ==============================================================================
# APPLICATION SETTINGS
# ==============================================================================
APP_TITLE = "QuizMaster — Online Quiz System"
# A deployment must supply SECRET_KEY. Local development remains usable
# without committing a reusable signing secret to source control.
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_urlsafe(48)

# Database location
DATABASE_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "quiz.db"))

# Session Security
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
PERMANENT_SESSION_LIFETIME = 3600  # 1 hour session lifetime
WTF_CSRF_ENABLED = True

# File Upload Settings
UPLOAD_FOLDER = os.environ.get(
    "QUIZMASTER_PUBLIC_UPLOAD_FOLDER", os.path.join(BASE_DIR, "static", "uploads")
)
PRIVATE_SUBMISSIONS_FOLDER = os.environ.get(
    "QUIZMASTER_PRIVATE_SUBMISSIONS_FOLDER", os.path.join(BASE_DIR, "uploads", "submissions")
)
SMART_IMPORT_FOLDER = os.environ.get(
    "QUIZMASTER_SMART_IMPORT_FOLDER", os.path.join(BASE_DIR, "uploads", "smart_imports")
)
SMART_IMPORT_MAX_FILE_SIZE = int(os.environ.get("SMART_IMPORT_MAX_FILE_SIZE", 10 * 1024 * 1024))
SMART_IMPORT_MAX_PAGES = int(os.environ.get("SMART_IMPORT_MAX_PAGES", 20))
SMART_IMPORT_MAX_IMAGES = int(os.environ.get("SMART_IMPORT_MAX_IMAGES", 5))
SMART_IMPORT_MAX_IMAGE_PIXELS = int(os.environ.get("SMART_IMPORT_MAX_IMAGE_PIXELS", 24_000_000))
SMART_IMPORT_TIMEOUT_SECONDS = int(os.environ.get("SMART_IMPORT_TIMEOUT_SECONDS", 30))
# Keep a conservative request-wide cap for every browser upload. The Smart
# Import service additionally enforces its own per-file and processing limits.
# Deployments that need large batches must set this explicitly alongside the
# Smart Import limits rather than silently widening unrelated upload routes.
MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH", 10 * 1024 * 1024))
ALLOWED_MEDIA_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
ALLOWED_SUBMISSION_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "txt", "doc", "docx", "zip", "py", "csv"}

# ==============================================================================
# PERFORMANCE & ACCURACY TARGETS
# ==============================================================================
SUBMISSION_LATENCY_TARGET_MS = 300.0  # Target response latency < 300 ms
GRADING_ACCURACY_TARGET_PCT = 100.0   # 100% grading accuracy target
DUPLICATE_SUBMISSION_TOLERANCE = 0    # Zero duplicate submissions allowed
