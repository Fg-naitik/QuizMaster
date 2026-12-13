"""
Pytest Fixtures and Test Setup for QuizMaster
"""

import os
import shutil
import tempfile
import pytest

# app.py exposes a module-level WSGI application for normal deployments. Its
# import creates the schema, so point that bootstrap instance at a disposable
# database before importing the factory. Individual tests still create their
# own database through ``temp_db`` below.
_BOOTSTRAP_DIR = tempfile.mkdtemp(prefix="quizmaster-pytest-")
_BOOTSTRAP_DB = os.path.join(_BOOTSTRAP_DIR, "bootstrap.db")
os.environ["DATABASE_PATH"] = _BOOTSTRAP_DB
os.environ["QUIZMASTER_PUBLIC_UPLOAD_FOLDER"] = os.path.join(_BOOTSTRAP_DIR, "public_uploads")
os.environ["QUIZMASTER_PRIVATE_SUBMISSIONS_FOLDER"] = os.path.join(_BOOTSTRAP_DIR, "private_submissions")
os.environ["QUIZMASTER_SMART_IMPORT_FOLDER"] = os.path.join(_BOOTSTRAP_DIR, "smart_imports")
os.environ.update({
    "ADMIN_PASSWORD": "admin123",
    "STUDENT_PASSWORD": "student123",
    "TEACHER_PASSWORD": "teacher123",
})

from app import create_app
from database import init_database, get_db_connection


def pytest_sessionfinish(session, exitstatus):
    """Remove only the isolated module-import bootstrap database."""
    shutil.rmtree(_BOOTSTRAP_DIR, ignore_errors=True)


@pytest.fixture
def temp_db(tmp_path):
    """Creates a temporary, isolated SQLite database for each test run."""
    db_file = tmp_path / "test_quiz.db"
    db_path = str(db_file)
    init_database(db_path)
    return db_path


@pytest.fixture
def app(temp_db):
    """Creates a test Flask application configured with the temporary database."""
    test_config = {
        "TESTING": True,
        "DATABASE_PATH": temp_db,
        "SECRET_KEY": "test-secret-key-quizmaster-verification",
        "WTF_CSRF_ENABLED": False
    }
    app = create_app(test_config)
    return app


@pytest.fixture
def client(app):
    """Test HTTP client."""
    return app.test_client()


@pytest.fixture
def client_admin(client):
    """HTTP client pre-authenticated as the administrator."""
    client.post("/login", data={"username": "admin", "password": "admin123"}, follow_redirects=True)
    return client


@pytest.fixture
def client_student(client):
    """HTTP client pre-authenticated as the student."""
    client.post("/login", data={"username": "student", "password": "student123"}, follow_redirects=True)
    return client

