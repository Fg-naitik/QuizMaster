"""
Question Banks, All 8 Question Types, Partial Credit Grading, & Media Upload Validation Tests
"""

import io
import json
from werkzeug.security import generate_password_hash
from database import get_db_connection
from services.grading_service import grade_attempt
from services.quiz_service import start_quiz_attempt
from services.media_service import sanitize_embed_url
from services.question_bank_service import import_bank_from_csv, export_bank_to_csv


def _login(client, username, password):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=True)


def test_question_bank_crud_csv_and_reuse(client, temp_db):
    _login(client, "teacher", "teacher123")

    # Create a question bank
    resp = client.post("/teacher/question-banks", data={
        "action": "create_bank",
        "title": "Algorithms Master Pool",
        "subject": "Algorithms",
        "category": "Core CS",
        "is_shared": "1"
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b"Algorithms Master Pool" in resp.data

    conn = get_db_connection(temp_db)
    bank_id = conn.execute("SELECT id FROM question_banks WHERE title = 'Algorithms Master Pool'").fetchone()["id"]
    conn.close()

    # CSV Import into bank
    csv_payload = (
        "question,question_type,option_a,option_b,option_c,option_d,correct_answer,marks,difficulty,topic\n"
        "What is binary search time complexity?,mcq,O(n),O(log n),O(n^2),O(1),B,2,easy,Searching\n"
        "Merge sort is stable.,true_false,,,,,B,1,medium,Sorting\n"
    )
    imported, errs = import_bank_from_csv(bank_id, csv_payload, teacher_id=3, college_id=1, db_path=temp_db)
    assert imported == 2
    assert errs == []

    # Export CSV
    exported = export_bank_to_csv(bank_id, teacher_id=3, college_id=1, db_path=temp_db)
    assert "binary search" in exported
    assert "Merge sort is stable" in exported

    # Search filter check in UI
    search_resp = client.get(f"/teacher/question-banks/{bank_id}?difficulty=easy")
    assert b"binary search" in search_resp.data
    assert b"Merge sort is stable" not in search_resp.data

    # Create target quiz & push bank items to it
    client.post("/teacher/quizzes/create", data={"title": "Algo Quiz", "duration": "20"})
    conn = get_db_connection(temp_db)
    quiz_id = conn.execute("SELECT id FROM quizzes WHERE title = 'Algo Quiz'").fetchone()["id"]
    item_ids = [str(r["id"]) for r in conn.execute("SELECT id FROM question_bank_items WHERE bank_id = ?", (bank_id,)).fetchall()]
    conn.close()

    push_resp = client.post(f"/teacher/question-banks/{bank_id}", data={
        "action": "push_to_quiz",
        "target_quiz_id": str(quiz_id),
        "item_ids": item_ids
    }, follow_redirects=True)
    assert b"Added 2 question(s)" in push_resp.data


def test_all_eight_question_types_and_partial_credit_grading(client, temp_db):
    """Creates and auto/manually grades all 8 question formats accurately."""
    _login(client, "teacher", "teacher123")
    client.post("/teacher/quizzes/create", data={
        "title": "Comprehensive Format Exam",
        "duration": "45",
        "negative_marking": "1",
        "results_published": "1"
    })
    conn = get_db_connection(temp_db)
    qid = conn.execute("SELECT id FROM quizzes WHERE title = 'Comprehensive Format Exam'").fetchone()["id"]
    conn.close()

    # 1. MCQ (2 marks, -0.5 penalty)
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "question_type": "mcq", "question": "HTTP success code?", "marks": "2", "negative_marks": "0.5",
        "option_a": "200", "option_b": "404", "option_c": "500", "option_d": "302", "correct_answer": "A"
    })
    # 2. True/False (1 mark)
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "question_type": "true_false", "question": "TCP is connection-oriented.", "marks": "1", "tf_answer": "A"
    })
    # 3. Multiple-Answer with Partial Credit (4 marks; correct: A, C)
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "question_type": "multiple_answer", "question": "Select ACID properties shown:", "marks": "4",
        "option_a": "Atomicity", "option_b": "Latency", "option_c": "Durability", "option_d": "Volatility",
        "multi_correct": ["A", "C"], "partial_credit": "1"
    })
    # 4. Short Answer auto-graded (2 marks)
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "question_type": "short_answer", "question": "Name the SQLite mode for concurrent reads.", "marks": "2",
        "accepted_answers": "WAL, Write-Ahead Logging"
    })
    # 5. Fill in the Blank with 2 blanks & partial credit (4 marks)
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "question_type": "fill_blank", "question": "[___] is used for caching and [___] for port 443.", "marks": "4",
        "accepted_answers": "Redis | HTTPS", "partial_credit": "1"
    })
    # 6. Matching Pairs with partial credit (3 marks; 3 pairs)
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "question_type": "matching", "question": "Match protocols:", "marks": "3",
        "matching_pairs_raw": "HTTP -> 80\nHTTPS -> 443\nSSH -> 22", "partial_credit": "1"
    })
    # 7. Descriptive (5 marks)
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "question_type": "descriptive", "question": "Explain normalization.", "marks": "5", "desc_rubric": "1NF, 2NF, 3NF"
    })
    # 8. File Upload (4 marks)
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "question_type": "file_upload", "question": "Upload your architecture diagram.", "marks": "4", "desc_rubric": "Valid diagram"
    })

    conn = get_db_connection(temp_db)
    qrows = conn.execute("SELECT id, question_type FROM questions WHERE quiz_id = ? ORDER BY id ASC", (qid,)).fetchall()
    conn.close()
    assert len(qrows) == 8

    # Start attempt as student and submit partial/full answers + file upload
    client.get("/logout")
    _login(client, "student", "student123")
    client.post(f"/student/quizzes/{qid}/start", follow_redirects=True)

    conn = get_db_connection(temp_db)
    att_id = conn.execute("SELECT id FROM quiz_attempts WHERE user_id = 2 AND quiz_id = ?", (qid,)).fetchone()["id"]
    conn.close()

    qmap = {r["question_type"]: r["id"] for r in qrows}
    resp = client.post(f"/student/attempts/{att_id}/submit", data={
        f"question_{qmap['mcq']}": "B",  # wrong => -0.5 penalty
        f"question_{qmap['true_false']}": "A",  # right => +1.0
        f"question_multi_{qmap['multiple_answer']}": ["A"],  # 1 of 2 correct => partial credit +2.0
        f"question_{qmap['short_answer']}": "wal",  # case-insensitive match => +2.0
        f"question_{qmap['fill_blank']}_blank_0": "Redis",  # 1 of 2 blanks right => +2.0
        f"question_{qmap['fill_blank']}_blank_1": "FTP",
        f"question_{qmap['matching']}_match_0": "80",  # 1 of 3 pairs right => +1.0
        f"question_{qmap['matching']}_match_1": "22",
        f"question_{qmap['matching']}_match_2": "443",
        f"question_{qmap['descriptive']}": "Normalization reduces data redundancy.",
        f"file_question_{qmap['file_upload']}": (io.BytesIO(b"diagram content"), "diagram.txt")
    }, content_type="multipart/form-data", follow_redirects=True)

    assert resp.status_code == 200

    # Expected auto score: -0.5 + 1.0 + 2.0 + 2.0 + 2.0 + 1.0 = 7.5 out of 25.0 total max_marks!
    conn = get_db_connection(temp_db)
    att = conn.execute("SELECT score, max_marks, needs_manual_evaluation FROM quiz_attempts WHERE id = ?", (att_id,)).fetchone()
    up_ans = conn.execute("SELECT uploaded_file_name FROM answers WHERE attempt_id = ? AND question_id = ?", (att_id, qmap["file_upload"])).fetchone()
    conn.close()

    assert att["score"] == 7.5
    assert att["max_marks"] == 25.0
    assert att["needs_manual_evaluation"] == 1
    assert up_ans["uploaded_file_name"] == "diagram.txt"


def test_file_upload_and_embed_security_validation(client, temp_db):
    """Blocks executable file uploads and unsafe script/XSS embed URLs."""
    # 1. Embed URL sanitization tests
    assert sanitize_embed_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "https://www.youtube.com/embed/dQw4w9WgXcQ"
    assert sanitize_embed_url("https://vimeo.com/12345678") == "https://player.vimeo.com/video/12345678"

    for bad_url in [
        "javascript:alert(1)",
        "<script>alert(1)</script>",
        "https://evil.example.com/embed/payload",
    ]:
        try:
            sanitize_embed_url(bad_url)
            assert False, f"Unsafe embed URL was not rejected: {bad_url}"
        except ValueError:
            pass

    # 2. Block disallowed executable upload in teacher question creation
    _login(client, "teacher", "teacher123")
    client.post("/teacher/quizzes/create", data={"title": "Security Upload Check", "duration": "10"})
    conn = get_db_connection(temp_db)
    qid = conn.execute("SELECT id FROM quizzes WHERE title = 'Security Upload Check'").fetchone()["id"]
    conn.close()

    resp = client.post(f"/teacher/quizzes/{qid}/questions", data={
        "question_type": "mcq", "question": "Test upload block",
        "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D", "correct_answer": "A",
        "media_file": (io.BytesIO(b"#!/bin/sh\nrm -rf /"), "payload.sh")
    }, content_type="multipart/form-data", follow_redirects=True)
    assert b"Unsupported file type" in resp.data


def test_submission_download_requires_teacher_grading_access(client, temp_db):
    """Private answer files are downloadable only by the owning/grading teacher."""
    _login(client, "teacher", "teacher123")
    client.post("/teacher/quizzes/create", data={"title": "Private Upload Exam", "duration": "10"})

    conn = get_db_connection(temp_db)
    quiz_id = conn.execute("SELECT id FROM quizzes WHERE title = 'Private Upload Exam'").fetchone()["id"]
    conn.close()

    client.post(f"/teacher/quizzes/{quiz_id}/questions", data={
        "question_type": "file_upload", "question": "Upload your design.", "desc_rubric": "Assess design quality"
    })
    client.get("/logout")
    _login(client, "student", "student123")
    client.post(f"/student/quizzes/{quiz_id}/start")

    conn = get_db_connection(temp_db)
    attempt_id = conn.execute(
        "SELECT id FROM quiz_attempts WHERE user_id = 2 AND quiz_id = ?", (quiz_id,)
    ).fetchone()["id"]
    question_id = conn.execute("SELECT id FROM questions WHERE quiz_id = ?", (quiz_id,)).fetchone()["id"]
    conn.close()

    client.post(
        f"/student/attempts/{attempt_id}/submit",
        data={f"file_question_{question_id}": (io.BytesIO(b"private response"), "response.txt")},
        content_type="multipart/form-data"
    )
    conn = get_db_connection(temp_db)
    private_path = conn.execute(
        "SELECT uploaded_file_path FROM answers WHERE attempt_id = ? AND question_id = ?",
        (attempt_id, question_id)
    ).fetchone()["uploaded_file_path"]
    conn.execute("""
        INSERT INTO users (username, email, password, role, college_id, full_name, status)
        VALUES ('upload_teacher_b', 'upload_teacher_b@apex.edu', ?, 'teacher', 1, 'Teacher B', 'active')
    """, (generate_password_hash("pass1234"),))
    conn.commit()
    conn.close()

    client.get("/logout")
    _login(client, "teacher", "teacher123")
    allowed = client.get(f"/teacher/submissions/{private_path}")
    assert allowed.status_code == 200
    assert allowed.data == b"private response"
    assert "attachment" in allowed.headers["Content-Disposition"]

    client.get("/logout")
    _login(client, "upload_teacher_b", "pass1234")
    denied = client.get(f"/teacher/submissions/{private_path}", follow_redirects=True)
    assert b"Access denied" in denied.data
