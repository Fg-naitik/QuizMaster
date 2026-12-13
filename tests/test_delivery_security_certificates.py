"""
Multi-College Isolation, Delivery Modes, Exam Security Controls,
Randomization, Result Visibility, Certificates, REST API & CSRF Tests
"""

import hashlib
import hmac
import json
from werkzeug.security import generate_password_hash
from app import create_app
from database import get_db_connection


def _login(client, username, password):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=True)


def test_three_portal_architecture_and_admin_quality_access(client, temp_db):
    """The app exposes Admin, Teacher, and Student portals only."""
    _login(client, "admin", "admin123")
    assert client.get("/admin/dashboard").status_code == 200
    quality = client.get("/admin/quality/dashboard")
    assert quality.status_code == 200
    assert b"Quality &amp; Reliability" in quality.data
    assert client.get("/super-admin/dashboard").status_code == 404

    conn = get_db_connection(temp_db)
    roles = {row["role"] for row in conn.execute("SELECT DISTINCT role FROM users").fetchall()}
    conn.close()
    assert "super_admin" not in roles
    assert "college_admin" not in roles


def test_exam_config_limits_randomization_and_result_hiding(client, temp_db):
    """Tests password protection, question subset limit, randomization, attempt limit, and unpublished results."""
    _login(client, "teacher", "teacher123")
    client.post("/teacher/quizzes/create", data={
        "title": "Protected Randomized Exam",
        "duration": "20",
        "class_id": "1",
        "shuffle_questions": "1",
        "randomize_answers": "1",
        "question_count_limit": "2",
        "max_attempts": "1",
        "access_password": "secret99"
        # results_published unchecked -> 0!
        # show_correct_answers unchecked -> 0!
    })
    conn = get_db_connection(temp_db)
    qid = conn.execute("SELECT id FROM quizzes WHERE title = 'Protected Randomized Exam'").fetchone()["id"]
    conn.close()

    # Add 3 questions (subset limit = 2 will draw 2)
    for i in range(1, 4):
        client.post(f"/teacher/quizzes/{qid}/questions", data={
            "question_type": "mcq",
            "question": f"Randomized Q{i}",
            "option_a": "Alpha", "option_b": "Beta", "option_c": "Gamma", "option_d": "Delta",
            "correct_answer": "A"
        })

    client.get("/logout")
    _login(client, "student", "student123")

    # Wrong password rejected
    bad_pw = client.post(f"/student/quizzes/{qid}/start", data={"access_password": "wrong"}, follow_redirects=True)
    assert b"Incorrect examination password" in bad_pw.data

    # Correct password starts attempt with 2 drawn questions
    good_pw = client.post(f"/student/quizzes/{qid}/start", data={"access_password": "secret99"}, follow_redirects=True)
    assert good_pw.status_code == 200
    assert b"Taking Quiz: Protected Randomized Exam" in good_pw.data

    conn = get_db_connection(temp_db)
    att = conn.execute("SELECT id, total_questions FROM quiz_attempts WHERE user_id = 2 AND quiz_id = ?", (qid,)).fetchone()
    conn.close()
    assert att["total_questions"] == 2

    # Submit attempt -> result should be hidden because results_published = 0
    res_resp = client.post(f"/student/attempts/{att['id']}/submit", data={}, follow_redirects=True)
    assert b"Results Pending Publication" in res_resp.data
    assert b"Alpha" not in res_resp.data  # Keys & breakdown hidden!

    # Second attempt blocked by max_attempts = 1
    retry_resp = client.post(f"/student/quizzes/{qid}/start", data={"access_password": "secret99"}, follow_redirects=True)
    assert b"Maximum attempt limit" in retry_resp.data


def test_link_delivery_guest_mode_and_certificate_verification(client, temp_db):
    """Tests public link & guest exam taking without exposing private student records, plus certificate verification."""
    _login(client, "teacher", "teacher123")
    client.post("/teacher/quizzes/create", data={
        "title": "Public Workshop Quiz",
        "duration": "15",
        "passing_marks": "50",
        "access_mode": "link",
        "allow_guest": "1",
        "allow_embed": "1",
        "results_published": "1"
    })
    conn = get_db_connection(temp_db)
    qz = conn.execute("SELECT id, access_token FROM quizzes WHERE title = 'Public Workshop Quiz'").fetchone()
    conn.close()

    client.post(f"/teacher/quizzes/{qz['id']}/questions", data={
        "question_type": "true_false", "question": "Flask is a Python framework.", "tf_answer": "A"
    })
    client.get("/logout")

    # Guest opens link
    link_url = f"/exam/link/{qz['access_token']}"
    entry = client.get(link_url)
    assert entry.status_code == 200
    assert b"Public Workshop Quiz" in entry.data

    # Start as Guest
    take = client.post(link_url, data={"guest_name": "External Guest", "guest_email": "guest@ext.org"}, follow_redirects=True)
    assert take.status_code == 200
    html = take.data.decode("utf-8")
    assert "Alex Student" not in html  # No registered student PII leaked!
    assert "tf_answer" not in html

    conn = get_db_connection(temp_db)
    guest_att = conn.execute("SELECT id FROM quiz_attempts WHERE quiz_id = ? AND is_guest = 1", (qz["id"],)).fetchone()
    q_id = conn.execute("SELECT id FROM questions WHERE quiz_id = ?", (qz["id"],)).fetchone()["id"]
    conn.close()

    # Submit guest attempt -> passes 100% -> certificate issued!
    sub = client.post(f"/exam/link/{qz['access_token']}/submit/{guest_att['id']}", data={f"question_{q_id}": "A"}, follow_redirects=True)
    assert sub.status_code == 200
    assert b"100.0%" in sub.data

    conn = get_db_connection(temp_db)
    cert = conn.execute("SELECT certificate_code FROM certificates WHERE attempt_id = ?", (guest_att["id"],)).fetchone()
    conn.close()
    assert cert is not None

    # Public certificate verification page
    ver = client.get(f"/verify-certificate/{cert['certificate_code']}")
    assert ver.status_code == 200
    assert b"Verified Authentic Credential" in ver.data
    assert b"External Guest" in ver.data


def test_rest_api_key_scoping_and_csrf_protection(temp_db):
    """Verifies REST API key enforcement and strict CSRF blocking when WTF_CSRF_ENABLED is True."""
    app_csrf = create_app({
        "TESTING": True,
        "DATABASE_PATH": temp_db,
        "SECRET_KEY": "csrf-test-key",
        "WTF_CSRF_ENABLED": True
    })
    csrf_client = app_csrf.test_client()

    # POST without csrf_token must fail with 403
    bad_post = csrf_client.post("/login", data={"username": "admin", "password": "admin123"})
    assert bad_post.status_code == 403

    # POST with valid session CSRF token from login page succeeds
    login_page = csrf_client.get("/login")
    html = login_page.data.decode("utf-8")
    import re
    m = re.search(r'name="csrf-token"\s+content="([^"]+)"', html)
    assert m is not None
    token = m.group(1)

    ok_login = csrf_client.post("/login", data={
        "username": "admin", "password": "admin123", "csrf_token": token
    }, follow_redirects=True)
    assert ok_login.status_code == 200

    # Admin generates API key via settings endpoint
    csrf_client.post("/admin/settings", data={
        "action": "create_token",
        "token_name": "CI Test Key",
        "csrf_token": token
    })
    # Read new token via direct helper & verify /api/v1/quizzes rejects unauthorized and serves authorized
    no_key = csrf_client.get("/api/v1/quizzes")
    assert no_key.status_code == 401

    from routes.api import create_api_token
    raw_key = create_api_token(college_id=1, user_id=1, name="Direct Key", db_path=temp_db)
    with_key = csrf_client.get("/api/v1/quizzes", headers={"X-API-Key": raw_key})
    assert with_key.status_code == 200
    data = json.loads(with_key.data)
    assert data["college_id"] == 1
    assert len(data["quizzes"]) >= 2


def test_webhook_delivery_is_hmac_signed(temp_db, monkeypatch):
    """Outbound LMS webhooks carry a verifiable timestamped HMAC signature."""
    from routes.api import dispatch_webhook_event, sign_webhook_payload

    secret = "verification-secret"
    conn = get_db_connection(temp_db)
    conn.execute("""
        INSERT INTO webhooks (college_id, created_by, name, target_url, event_type, secret)
        VALUES (1, 1, 'Verification Hook', 'https://lms.example.edu/events', 'attempt.submitted', ?)
    """, (secret,))
    conn.commit()
    hook_id = conn.execute("SELECT id FROM webhooks WHERE name = 'Verification Hook'").fetchone()["id"]
    conn.close()

    captured = {}

    class FakeResponse:
        status = 204

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

    def fake_urlopen(req, timeout):
        captured["body"] = req.data
        captured["timestamp"] = req.get_header("X-quizmaster-timestamp")
        captured["signature"] = req.get_header("X-quizmaster-signature")
        captured["event"] = req.get_header("X-quizmaster-event")
        assert timeout == 2.0
        return FakeResponse()

    monkeypatch.setattr("routes.api.urllib_request.urlopen", fake_urlopen)
    dispatch_webhook_event(1, "attempt.submitted", {"attempt_id": 42}, db_path=temp_db)

    assert captured["event"] == "attempt.submitted"
    assert captured["signature"] == sign_webhook_payload(secret, captured["timestamp"], captured["body"])
    assert hmac.compare_digest(
        captured["signature"],
        "sha256=" + hmac.new(
            secret.encode("utf-8"),
            captured["timestamp"].encode("utf-8") + b"." + captured["body"],
            hashlib.sha256
        ).hexdigest()
    )

    conn = get_db_connection(temp_db)
    status = conn.execute("SELECT last_status FROM webhooks WHERE id = ?", (hook_id,)).fetchone()["last_status"]
    conn.close()
    assert status == "HTTP 204"
