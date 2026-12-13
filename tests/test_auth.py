"""
Authentication & Authorization Automated Tests
"""

def test_student_registration_success(client):
    """Verifies that a new student can successfully register."""
    resp = client.post("/register", data={
        "username": "alex_student",
        "email": "alex@college.edu",
        "password": "securepassword123",
        "confirm_password": "securepassword123"
    }, follow_redirects=True)

    assert resp.status_code == 200
    assert b"Registration successful" in resp.data


def test_registration_duplicate_username(client):
    """Verifies that duplicate usernames are rejected."""
    # Register first
    client.post("/register", data={
        "username": "unique_user",
        "email": "user1@college.edu",
        "password": "password123",
        "confirm_password": "password123"
    })

    # Attempt duplicate username with different email
    resp = client.post("/register", data={
        "username": "unique_user",
        "email": "user2@college.edu",
        "password": "password123",
        "confirm_password": "password123"
    }, follow_redirects=True)

    assert b"already taken" in resp.data or b"already exists" in resp.data


def test_registration_duplicate_email(client):
    """Verifies that duplicate emails are rejected."""
    client.post("/register", data={
        "username": "user_a",
        "email": "shared@college.edu",
        "password": "password123",
        "confirm_password": "password123"
    })

    resp = client.post("/register", data={
        "username": "user_b",
        "email": "shared@college.edu",
        "password": "password123",
        "confirm_password": "password123"
    }, follow_redirects=True)

    assert b"already exists" in resp.data


def test_registration_password_too_short(client):
    """Verifies password length constraint (< 6 characters)."""
    resp = client.post("/register", data={
        "username": "short_pw_user",
        "email": "short@college.edu",
        "password": "123",
        "confirm_password": "123"
    }, follow_redirects=True)

    assert b"at least 6 characters" in resp.data


def test_registration_password_mismatch(client):
    """Verifies password confirmation match."""
    resp = client.post("/register", data={
        "username": "mismatch_user",
        "email": "mismatch@college.edu",
        "password": "password123",
        "confirm_password": "different123"
    }, follow_redirects=True)

    assert b"Passwords do not match" in resp.data


def test_login_student_success(client):
    """Verifies student login routes to student dashboard."""
    resp = client.post("/login", data={
        "username": "student",
        "password": "student123"
    }, follow_redirects=True)

    assert resp.status_code == 200
    assert b"Welcome back, student" in resp.data or b"Student Portal" in resp.data


def test_login_admin_success(client):
    """Verifies administrator login routes to admin dashboard."""
    resp = client.post("/login", data={
        "username": "admin",
        "password": "admin123"
    }, follow_redirects=True)

    assert resp.status_code == 200
    assert b"Administrative Overview" in resp.data or b"Admin Dashboard" in resp.data


def test_login_invalid_password(client):
    """Verifies rejection of invalid passwords."""
    resp = client.post("/login", data={
        "username": "student",
        "password": "wrongpassword"
    }, follow_redirects=True)

    assert b"Invalid username/email or password" in resp.data


def test_login_nonexistent_user(client):
    """Verifies rejection of non-existent accounts."""
    resp = client.post("/login", data={
        "username": "nonexistent_person",
        "password": "anypassword"
    }, follow_redirects=True)

    assert b"Invalid username/email or password" in resp.data


def test_logout(client_student):
    """Verifies user logout and session invalidation."""
    resp = client_student.get("/logout", follow_redirects=True)
    assert resp.status_code == 200
    assert b"safely logged out" in resp.data

