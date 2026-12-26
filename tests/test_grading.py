"""
Core Automatic Grading & Latency Performance Automated Tests
"""

import time
import pytest
from services.grading_service import grade_attempt
from services.quiz_service import start_quiz_attempt
from database import get_db_connection


@pytest.mark.parametrize('threshold, expected_pass', [(0, True), (40, False)])
def test_passing_threshold_and_certificate_for_zero_score(temp_db, threshold, expected_pass):
    conn = get_db_connection(temp_db)
    conn.execute('UPDATE quizzes SET passing_marks = ?, results_published = 1 WHERE id = 1', (threshold,))
    conn.commit()
    conn.close()
    attempt_id, _, _ = start_quiz_attempt(user_id=2, quiz_id=1, db_path=temp_db)
    result = grade_attempt(attempt_id, {}, user_id=2, db_path=temp_db)
    conn = get_db_connection(temp_db)
    persisted = conn.execute('SELECT passed FROM quiz_attempts WHERE id = ?', (attempt_id,)).fetchone()
    certificate = conn.execute('SELECT id FROM certificates WHERE attempt_id = ?', (attempt_id,)).fetchone()
    conn.close()
    assert result['percentage'] == 0
    assert bool(persisted['passed']) is expected_pass
    assert bool(certificate) is expected_pass


def test_grading_service_all_correct(temp_db):
    """Verifies that an attempt with all correct answers scores 100%."""
    conn = get_db_connection(temp_db)
    # Quiz 1 has 5 questions with correct answers: B, C, B, B, B
    questions = conn.execute("SELECT id, correct_answer FROM questions WHERE quiz_id = 1 ORDER BY id ASC").fetchall()
    conn.close()

    attempt_id, is_new, quiz = start_quiz_attempt(user_id=2, quiz_id=1, db_path=temp_db)

    # Prepare answers matching correct keys
    user_answers = {q["id"]: q["correct_answer"] for q in questions}

    result = grade_attempt(attempt_id, user_answers, user_id=2, db_path=temp_db)

    assert result["score"] == len(questions)
    assert result["total_questions"] == len(questions)
    assert result["percentage"] == 100.0
    assert result["correct_count"] == len(questions)
    assert result["incorrect_count"] == 0
    assert result["blank_count"] == 0
    assert result["status"] == "completed"
    assert result["latency_ms"] > 0.0
    assert result["latency_ms"] < 300.0  # Must satisfy CTQ latency target!


def test_grading_service_all_incorrect(temp_db):
    """Verifies that an attempt with wrong answers scores 0%."""
    conn = get_db_connection(temp_db)
    questions = conn.execute("SELECT id, correct_answer FROM questions WHERE quiz_id = 1 ORDER BY id ASC").fetchall()
    conn.close()

    attempt_id, is_new, quiz = start_quiz_attempt(user_id=2, quiz_id=1, db_path=temp_db)

    # Intentionally submit incorrect keys
    user_answers = {}
    for q in questions:
        # choose an option that is not correct
        wrong = "A" if q["correct_answer"] != "A" else "D"
        user_answers[q["id"]] = wrong

    result = grade_attempt(attempt_id, user_answers, user_id=2, db_path=temp_db)

    assert result["score"] == 0
    assert result["percentage"] == 0.0
    assert result["correct_count"] == 0
    assert result["incorrect_count"] == len(questions)


def test_grading_service_blank_answers(temp_db):
    """Verifies that blank or omitted questions score 0 and are tracked as blanks."""
    conn = get_db_connection(temp_db)
    questions = conn.execute("SELECT id FROM questions WHERE quiz_id = 1 ORDER BY id ASC").fetchall()
    conn.close()

    attempt_id, is_new, quiz = start_quiz_attempt(user_id=2, quiz_id=1, db_path=temp_db)

    # Submit only 1 answer, omit the other 4
    first_q = questions[0]
    user_answers = {first_q["id"]: "B"}  # B is correct for question 1

    result = grade_attempt(attempt_id, user_answers, user_id=2, db_path=temp_db)

    assert result["score"] == 1
    assert result["correct_count"] == 1
    assert result["blank_count"] == len(questions) - 1
    assert result["percentage"] == 20.0


def test_grading_service_whitespace_and_case_normalization(temp_db):
    """Verifies that lowercase letters and untrimmed spaces are normalized correctly."""
    conn = get_db_connection(temp_db)
    questions = conn.execute("SELECT id, correct_answer FROM questions WHERE quiz_id = 1 ORDER BY id ASC").fetchall()
    conn.close()

    attempt_id, is_new, quiz = start_quiz_attempt(user_id=2, quiz_id=1, db_path=temp_db)

    # Send lowercase letters with whitespace
    user_answers = {q["id"]: f"  {q['correct_answer'].lower()}  " for q in questions}

    result = grade_attempt(attempt_id, user_answers, user_id=2, db_path=temp_db)

    assert result["score"] == len(questions)
    assert result["percentage"] == 100.0


def test_duplicate_submission_prevention(temp_db):
    """Verifies that submitting an already finalized attempt returns existing result without duplicating."""
    attempt_id, is_new, quiz = start_quiz_attempt(user_id=2, quiz_id=1, db_path=temp_db)

    # Initial submission
    res1 = grade_attempt(attempt_id, {1: "B", 2: "C"}, user_id=2, db_path=temp_db)
    assert res1["is_duplicate"] is False

    # Second submission with different answers
    res2 = grade_attempt(attempt_id, {1: "A", 2: "A"}, user_id=2, db_path=temp_db)
    assert res2["is_duplicate"] is True
    assert res2["score"] == res1["score"]  # Original score was preserved!

    # Check answers table has no duplicates
    conn = get_db_connection(temp_db)
    ans_count = conn.execute("SELECT COUNT(*) AS c FROM answers WHERE attempt_id = ?", (attempt_id,)).fetchone()["c"]
    conn.close()
    assert ans_count == 5  # Exactly 1 answer row per question in quiz 1


def test_student_take_quiz_and_submit_workflow(client_student, temp_db):
    """End-to-end HTTP workflow: student starts quiz, answers, and reviews result."""
    # 1. Start Quiz 2 (Python Architecture)
    start_resp = client_student.post("/student/quizzes/2/start", follow_redirects=True)
    assert start_resp.status_code == 200
    assert b"Taking Quiz" in start_resp.data

    # Extract attempt ID from response or database
    conn = get_db_connection(temp_db)
    attempt = conn.execute("SELECT id FROM quiz_attempts WHERE user_id = 2 AND quiz_id = 2 ORDER BY id DESC LIMIT 1").fetchone()
    attempt_id = attempt["id"]

    # Retrieve question IDs for Quiz 2
    questions = conn.execute("SELECT id, correct_answer FROM questions WHERE quiz_id = 2 ORDER BY id ASC").fetchall()
    conn.close()

    # Form payload
    form_data = {f"question_{q['id']}": q["correct_answer"] for q in questions}
    form_data["is_timeout"] = "0"

    # 2. Submit quiz
    submit_resp = client_student.post(f"/student/attempts/{attempt_id}/submit", data=form_data, follow_redirects=True)
    assert submit_resp.status_code == 200
    assert b"Assessment Results" in submit_resp.data
    assert b"100.0%" in submit_resp.data or b"100%" in submit_resp.data
    assert b"Grade:" in submit_resp.data
    assert b"Detailed Answer Review" in submit_resp.data


def test_timeout_submission_workflow(client_student, temp_db):
    """Verifies that an automatic timeout submission sets the status to timed_out."""
    client_student.post("/student/quizzes/2/start", follow_redirects=True)

    conn = get_db_connection(temp_db)
    attempt = conn.execute("SELECT id FROM quiz_attempts WHERE user_id = 2 AND quiz_id = 2 ORDER BY id DESC LIMIT 1").fetchone()
    attempt_id = attempt["id"]
    conn.close()

    # Submit with is_timeout=1
    submit_resp = client_student.post(f"/student/attempts/{attempt_id}/submit", data={"is_timeout": "1"}, follow_redirects=True)
    assert submit_resp.status_code == 200

    conn = get_db_connection(temp_db)
    final_attempt = conn.execute("SELECT status FROM quiz_attempts WHERE id = ?", (attempt_id,)).fetchone()
    conn.close()

    assert final_attempt["status"] == "timed_out"


def test_server_marks_late_submission_as_timed_out(temp_db):
    """The persisted start time, not a browser flag, enforces the exam deadline."""
    attempt_id, _, _ = start_quiz_attempt(user_id=2, quiz_id=2, db_path=temp_db)

    conn = get_db_connection(temp_db)
    # Quiz 2 is a 30-minute exam.  Backdate the persisted start to simulate
    # submission from a stale browser form after the deadline.
    conn.execute(
        "UPDATE quiz_attempts SET started_at = datetime('now', '-31 minutes') WHERE id = ?",
        (attempt_id,)
    )
    conn.commit()
    conn.close()

    result = grade_attempt(attempt_id, {}, user_id=2, is_timeout=False, db_path=temp_db)
    assert result["status"] == "timed_out"
