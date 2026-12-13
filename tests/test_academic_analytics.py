"""End-to-end route coverage for role-scoped academic analytics."""

from database import get_db_connection


def _seed_published_attempt(db_path):
    conn = get_db_connection(db_path)
    conn.execute("""
        UPDATE quizzes SET created_by = 3, class_id = 1, subject = 'Algorithms',
            passing_marks = 40, results_published = 1 WHERE id = 1
    """)
    conn.execute("UPDATE questions SET topic = 'Graph Theory', marks = 1 WHERE id = 1")
    cursor = conn.execute("""
        INSERT INTO quiz_attempts (user_id, quiz_id, score, total_questions, percentage, status, college_id, max_marks, passed)
        VALUES (2, 1, 8, 10, 80, 'completed', 1, 10, 1)
    """)
    conn.execute("""
        INSERT INTO answers (attempt_id, question_id, is_correct, awarded_marks, max_marks)
        VALUES (?, 1, 1, 1, 1)
    """, (cursor.lastrowid,))
    conn.commit()
    conn.close()


def test_admin_and_student_analytics_render_real_authorized_data(client, temp_db):
    _seed_published_attempt(temp_db)

    client.post("/login", data={"username": "admin", "password": "admin123"})
    admin_response = client.get("/admin/analytics")
    assert admin_response.status_code == 200
    assert b"Academic Analytics" in admin_response.data
    assert b"Algorithms" in admin_response.data
    assert b"80.0%" in admin_response.data

    client.get("/logout")
    client.post("/login", data={"username": "student", "password": "student123"})
    student_response = client.get("/student/performance")
    assert student_response.status_code == 200
    assert b"My Performance" in student_response.data
    assert b"Algorithms" in student_response.data
    assert b"Graph Theory" in student_response.data


def test_student_cannot_access_institutional_analytics(client_student):
    response = client_student.get("/admin/analytics", follow_redirects=True)
    assert response.status_code == 200
    assert b"Access denied" in response.data
