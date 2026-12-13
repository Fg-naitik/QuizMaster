"""
Quiz & Question Management CRUD Automated Tests
"""

def test_admin_create_quiz(client_admin):
    """Verifies that an administrator can create a new quiz."""
    resp = client_admin.post("/admin/quizzes/create", data={
        "title": "Statistical Quality Control Exam",
        "description": "Assessment of Shewhart control charts and p-charts.",
        "duration": 20,
        "is_published": "1"
    }, follow_redirects=True)

    assert resp.status_code == 200
    assert b"created successfully" in resp.data
    assert b"Statistical Quality Control Exam" in resp.data


def test_admin_edit_quiz(client_admin):
    """Verifies that an administrator can update quiz details."""
    resp = client_admin.post("/admin/quizzes/1/edit", data={
        "title": "Quality Engineering Advanced Concepts",
        "description": "Updated assessment description.",
        "duration": 25,
        "is_published": "1"
    }, follow_redirects=True)

    assert resp.status_code == 200
    assert b"Quiz updated successfully" in resp.data
    assert b"Quality Engineering Advanced Concepts" in resp.data


def test_admin_toggle_publish_quiz(client_admin):
    """Verifies toggling quiz published status."""
    resp = client_admin.post("/admin/quizzes/1/toggle-publish", follow_redirects=True)
    assert resp.status_code == 200
    assert b"successfully unpublished" in resp.data or b"Draft (Hidden)" in resp.data

    # Toggle back to published
    resp2 = client_admin.post("/admin/quizzes/1/toggle-publish", follow_redirects=True)
    assert resp2.status_code == 200
    assert b"successfully published" in resp2.data


def test_admin_delete_quiz(client_admin):
    """Verifies deleting a quiz."""
    # Create quiz to delete
    client_admin.post("/admin/quizzes/create", data={
        "title": "Disposable Quiz",
        "duration": 5,
        "is_published": "1"
    })

    # Delete quiz 3 (since seeds created 1 and 2)
    resp = client_admin.post("/admin/quizzes/3/delete", follow_redirects=True)
    assert resp.status_code == 200
    assert b"deleted successfully" in resp.data


def test_admin_add_question_to_quiz(client_admin):
    """Verifies adding a valid MCQ to a quiz."""
    resp = client_admin.post("/admin/quizzes/1/questions/add", data={
        "question": "What is the primary objective of Six Sigma methodology?",
        "option_a": "Increase production volume",
        "option_b": "Reduce process variation to 3.4 defects per million opportunities",
        "option_c": "Eliminate all administrative documentation",
        "option_d": "Replace customer feedback with internal metrics",
        "correct_answer": "B",
        "explanation": "Six Sigma aims for virtually defect-free output (3.4 DPMO).",
        "action": "save"
    }, follow_redirects=True)

    assert resp.status_code == 200
    assert b"Question added successfully" in resp.data
    assert b"Six Sigma" in resp.data


def test_question_validation_missing_options(client_admin):
    """Verifies that an MCQ cannot be created with missing options."""
    resp = client_admin.post("/admin/quizzes/1/questions/add", data={
        "question": "Incomplete Question?",
        "option_a": "Option A only",
        "option_b": "",
        "option_c": "",
        "option_d": "",
        "correct_answer": "A",
        "action": "save"
    }, follow_redirects=True)

    assert b"All four options" in resp.data


def test_question_validation_invalid_correct_answer(client_admin):
    """Verifies that correct_answer must be A, B, C, or D."""
    resp = client_admin.post("/admin/quizzes/1/questions/add", data={
        "question": "Valid Question?",
        "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D",
        "correct_answer": "Z",
        "action": "save"
    }, follow_redirects=True)

    assert b"must be one of: A, B, C, or D" in resp.data

