"""
Security & Role-Based Authorization Automated Tests
"""

def test_student_cannot_access_admin_dashboard(client_student):
    """Verifies that a student cannot access the admin dashboard."""
    resp = client_student.get("/admin/dashboard", follow_redirects=True)
    assert b"Access denied" in resp.data or b"Student Portal" in resp.data


def test_student_cannot_access_admin_quiz_creation(client_student):
    """Verifies that a student cannot access quiz creation."""
    resp = client_student.get("/admin/quizzes/create", follow_redirects=True)
    assert b"Access denied" in resp.data or b"Student Portal" in resp.data


def test_student_cannot_access_quality_dashboard(client_student):
    """Verifies that a student cannot access internal quality operations."""
    resp = client_student.get("/admin/quality/dashboard", follow_redirects=True)
    assert b"Access denied" in resp.data or b"Student Portal" in resp.data


def test_unauthenticated_cannot_access_student_dashboard(client):
    """Verifies that unauthenticated visitors are redirected to login."""
    resp = client.get("/student/dashboard", follow_redirects=True)
    assert resp.status_code == 200
    assert b"Please log in" in resp.data or b"Sign In" in resp.data


def test_student_cannot_view_another_students_result(client, temp_db):
    """Verifies that student A cannot inspect student B's exam attempt."""
    # Create User B
    client.post("/register", data={
        "username": "student_b",
        "email": "student_b@college.edu",
        "password": "password123",
        "confirm_password": "password123"
    })

    # Log in as student B and start Quiz 1
    client.post("/login", data={"username": "student_b", "password": "password123"})
    client.post("/student/quizzes/1/start")

    # Logout student B and login as student A
    client.get("/logout")
    client.post("/login", data={"username": "student", "password": "student123"})

    # Attempt to view attempt 1 (which belongs to student B)
    resp = client.get("/student/attempts/1/result", follow_redirects=True)
    assert b"unauthorized" in resp.data.lower() or b"not found" in resp.data.lower()


def test_correct_answers_not_in_exam_taking_html(client_student):
    """
    CRITICAL ANTI-CHEATING TEST:
    Verifies that correct answer keys and explanations are NEVER exposed in the HTML
    while a student is taking an examination.
    """
    client_student.post("/student/quizzes/1/start", follow_redirects=True)

    resp = client_student.get("/student/attempts/1/take")
    assert resp.status_code == 200

    html = resp.data.decode("utf-8")

    # Ensure correct_answer values and explanations are completely absent
    assert "correct_answer" not in html
    assert "W. Edwards Deming popularized the Deming Cycle" not in html
    assert "Option B (Correct)" not in html


def test_destructive_actions_require_post(client_admin):
    """Verifies that destructive actions reject GET requests (HTTP 405)."""
    resp = client_admin.get("/admin/quizzes/1/delete")
    assert resp.status_code == 405

