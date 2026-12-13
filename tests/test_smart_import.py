"""Regression coverage for private Smart Question Import workflows."""

import io
import json
from pathlib import Path

import pymupdf as fitz
import pytest
from PIL import Image
from werkzeug.security import generate_password_hash

from database import get_db_connection
from services import smart_import_service
from services.smart_import_service import (
    OcrUnavailableError,
    SmartImportError,
    commit_smart_import,
    parse_exam_text,
)
from services.question_types import normalize_question_payload


def _login(client, username="teacher", password="teacher123"):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=True)


def _digital_pdf(text):
    document = fitz.open()
    page = document.new_page()
    page.insert_textbox(fitz.Rect(48, 48, 550, 760), text, fontsize=12, lineheight=1.35)
    payload = document.tobytes()
    document.close()
    return payload


def _blank_png():
    image = Image.new("RGB", (160, 90), color="white")
    payload = io.BytesIO()
    image.save(payload, format="PNG")
    return payload.getvalue()


def _create_quiz(client, temp_db, title="Imported Assessment"):
    client.post("/teacher/quizzes/create", data={"title": title, "duration": "30", "save_draft": "1"})
    conn = get_db_connection(temp_db)
    quiz_id = conn.execute("SELECT id FROM quizzes WHERE title = ?", (title,)).fetchone()["id"]
    conn.close()
    return quiz_id


def _review_form(rows, action, destination_choice):
    form = {"action": action, "destination_choice": destination_choice, "skip_duplicates": "1"}
    for row in rows:
        item_id = row["id"]
        form.update({
            f"selected_{item_id}": "1" if row["selected"] else "",
            f"position_{item_id}": str(row["position"]),
            f"question_text_{item_id}": row["question_text"],
            f"question_type_{item_id}": row["question_type"],
            f"option_a_{item_id}": row["option_a"] or "",
            f"option_b_{item_id}": row["option_b"] or "",
            f"option_c_{item_id}": row["option_c"] or "",
            f"option_d_{item_id}": row["option_d"] or "",
            f"correct_answer_{item_id}": row["correct_answer"] or "",
            f"accepted_answers_{item_id}": row["accepted_answers"] or "",
            f"matching_pairs_json_{item_id}": row["matching_pairs_json"] or "",
            f"explanation_{item_id}": row["explanation"] or "",
            f"rubric_{item_id}": row["rubric"] or "",
            f"marks_{item_id}": str(row["marks"]),
            f"negative_marks_{item_id}": str(row["negative_marks"]),
            f"partial_credit_{item_id}": str(row["partial_credit"]),
            f"case_sensitive_{item_id}": str(row["case_sensitive"]),
            f"topic_{item_id}": row["topic"] or "",
            f"category_{item_id}": row["category"] or "",
            f"difficulty_{item_id}": row["difficulty"] or "medium",
        })
    return form


@pytest.fixture
def private_import_root(tmp_path, monkeypatch):
    root = tmp_path / "private-smart-imports"
    monkeypatch.setattr(smart_import_service, "SMART_IMPORT_FOLDER", str(root))
    return root


def test_parser_recognizes_numbering_options_marks_and_answer_key():
    candidates = parse_exam_text("""Section A
Question 1 Select the primary key. (2 marks)
(a) id
(b) name
(c) email
(d) date

Q2. TCP is connection-oriented. (1 mark)
A. True
B. False

Answer Key
1. A
2. A
""")

    assert len(candidates) == 2
    assert candidates[0]["question_type"] == "mcq"
    assert candidates[0]["options"]["A"] == "id"
    assert candidates[0]["correct_answer"] == "A"
    assert candidates[0]["marks"] == 2.0
    assert candidates[1]["question_type"] == "true_false"
    assert candidates[1]["correct_answer"] == "A"


def test_inline_answer_metadata_does_not_contaminate_option_or_guess_invalid_keys():
    candidates = parse_exam_text("""1. Pick the correct answer.
A. Alpha
B. Beta
C. Gamma
D. Delta
Answer: D

2. Do not guess this answer.
A. One
B. Two
C. Three
D. Four
Answer: not an option
""")

    assert candidates[0]["correct_answer"] == "D"
    assert candidates[0]["options"]["D"] == "Delta"
    assert candidates[1]["correct_answer"] == ""
    assert candidates[1]["options"]["D"] == "Four"
    assert any("did not contain a valid option key" in warning for warning in candidates[1]["warnings"])


def test_structured_parent_letter_exam_preserves_leaf_labels_and_cross_page_context():
    candidates = parse_exam_text("""<<PAGE:1>>
PART-A (10 Marks)
1
A
Define a scheduler.
L1
CO-I
[1M]
B
State one scheduling goal.
L1
CO-I
[1M]
PART-B (50 Marks)
SECTION-II
4
Suppose the following processes arrive for execution.
Process
Arrival Time
P1
1
P2
2
[1]. What is the average turnaround time?
L4
CO-II
[10M]
<<PAGE:2>>
[2]. Compare shared-memory and message-passing systems.
OR
5 A Explain process states.
L3
CO-II
[5M]
B
Explain shell types.
L2
CO-II
[5M]
""", "structured.pdf - PDF pages 1-2")

    assert len(candidates) == 6
    assert [candidate["source_ref"].split(" - Q")[-1] for candidate in candidates] == [
        "1A", "1B", "4[1]", "4[2]", "5A", "5B",
    ]
    assert all(candidate["question_type"] == "descriptive" for candidate in candidates)
    q4_first, q4_second = candidates[2:4]
    assert q4_first["marks"] == q4_second["marks"] == 1.0
    assert "P1" in q4_first["raw_text"] and "Arrival Time" in q4_second["raw_text"]
    assert any("shared 10-mark total" in warning for warning in q4_first["warnings"])
    assert candidates[4]["marks"] == candidates[5]["marks"] == 5.0


def test_review_marks_match_the_half_mark_backend_rule():
    for mark in ("0.5", "1", "1.0", "1.5"):
        normalized = normalize_question_payload(
            question_text="Select one.", question_type="mcq", marks=mark,
            option_a="A", option_b="B", option_c="C", option_d="D", correct_answer="A",
        )
        assert normalized["marks"] == float(mark)
    with pytest.raises(ValueError, match="increments of 0.5"):
        normalize_question_payload(
            question_text="Select one.", question_type="mcq", marks="0.6",
            option_a="A", option_b="B", option_c="C", option_d="D", correct_answer="A",
        )
    review_template = Path("templates/teacher/smart_import_review.html").read_text(encoding="utf-8")
    assert 'min="0.5" step="0.5" name="marks_' in review_template


def test_digital_pdf_review_and_confirmed_quiz_import(client, temp_db, private_import_root):
    _login(client)
    quiz_id = _create_quiz(client, temp_db)
    paper = _digital_pdf("""Section A
1. What is 2 + 2? (2 marks)
A. 3
B. 4
C. 5
D. 6

2) TCP is connection-oriented. (1 mark)
A. True
B. False

Answer Key
1. B
2. A
""")

    response = client.post(
        f"/teacher/smart-import?quiz_id={quiz_id}",
        data={"source_files": (io.BytesIO(paper), "midterm.pdf")},
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert f"quiz_id={quiz_id}" in response.headers["Location"]

    conn = get_db_connection(temp_db)
    job = conn.execute("SELECT * FROM smart_imports").fetchone()
    rows = conn.execute("SELECT * FROM smart_import_questions WHERE import_id = ? ORDER BY position", (job["id"],)).fetchall()
    source_data = json.loads(job["source_files_json"])
    conn.close()
    assert job["status"] == "review"
    assert len(rows) == 2
    assert rows[0]["correct_answer"] == "B"
    assert rows[1]["question_type"] == "true_false"

    history = client.get("/teacher/smart-import")
    assert history.status_code == 200
    assert b"Import History" in history.data
    assert b"Teacher" in history.data

    review = client.get(f"/teacher/smart-import/{job['id']}/review?quiz_id={quiz_id}")
    assert review.status_code == 200
    assert b"currently valid" in review.data
    assert b"Select all" in review.data
    assert b'type="radio"' in review.data
    assert b"Option A" in review.data

    added = client.post(
        f"/teacher/smart-import/{job['id']}/review?quiz_id={quiz_id}",
        data={"action": "add_blank"},
        follow_redirects=True,
    )
    assert b"Added a blank question card" in added.data
    conn = get_db_connection(temp_db)
    review_rows = [dict(row) for row in conn.execute(
        "SELECT * FROM smart_import_questions WHERE import_id = ? ORDER BY position", (job["id"],)
    ).fetchall()]
    conn.close()
    assert len(review_rows) == 3
    assert review_rows[-1]["source_ref"] == "Teacher-added review card"

    review_rows[0]["question_text"] = "What is 2 + 2? (reviewed)"
    saved = client.post(
        f"/teacher/smart-import/{job['id']}/review?quiz_id={quiz_id}",
        data=_review_form(review_rows, "save_review", f"quiz:{quiz_id}"),
        follow_redirects=True,
    )
    assert saved.status_code == 200
    assert b"Review edits saved" in saved.data
    conn = get_db_connection(temp_db)
    review_rows = [dict(row) for row in conn.execute(
        "SELECT * FROM smart_import_questions WHERE import_id = ? ORDER BY position", (job["id"],)
    ).fetchall()]
    conn.close()
    assert review_rows[0]["question_text"] == "What is 2 + 2? (reviewed)"
    review_rows[-1]["selected"] = 0  # Selectively leave the unfinished card out of the final import.

    response = client.post(
        f"/teacher/smart-import/{job['id']}/review?quiz_id={quiz_id}",
        data=_review_form(review_rows, "commit", f"quiz:{quiz_id}"),
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Imported 2 question(s)" in response.data

    conn = get_db_connection(temp_db)
    imported = conn.execute("SELECT question, correct_answer FROM questions WHERE quiz_id = ? ORDER BY id", (quiz_id,)).fetchall()
    completed = conn.execute("SELECT status, imported_count, source_files_json FROM smart_imports WHERE id = ?", (job["id"],)).fetchone()
    conn.close()
    assert [row["correct_answer"] for row in imported] == ["B", "A"]
    assert completed["status"] == "completed"
    assert completed["imported_count"] == 2
    assert json.loads(completed["source_files_json"]) == []
    assert not (private_import_root / source_data[0]["path"]).exists()

    # Acceptance-path check: published imported items are delivered and graded
    # through the ordinary student examination workflow.
    client.post(f"/teacher/quizzes/{quiz_id}/toggle-publish")
    client.get("/logout")
    _login(client, "student", "student123")
    started = client.post(f"/student/quizzes/{quiz_id}/start", follow_redirects=True)
    assert started.status_code == 200
    conn = get_db_connection(temp_db)
    attempt_id = conn.execute(
        "SELECT id FROM quiz_attempts WHERE quiz_id = ? AND user_id = 2", (quiz_id,)
    ).fetchone()["id"]
    student_questions = conn.execute("SELECT id, correct_answer FROM questions WHERE quiz_id = ? ORDER BY id", (quiz_id,)).fetchall()
    conn.close()
    submitted = client.post(
        f"/student/attempts/{attempt_id}/submit",
        data={f"question_{question['id']}": question["correct_answer"] for question in student_questions},
        follow_redirects=True,
    )
    assert submitted.status_code == 200
    conn = get_db_connection(temp_db)
    attempt = conn.execute("SELECT score, max_marks, status FROM quiz_attempts WHERE id = ?", (attempt_id,)).fetchone()
    conn.close()
    assert (attempt["score"], attempt["max_marks"], attempt["status"]) == (3.0, 3.0, "completed")


def test_missing_answer_remains_review_only_and_is_not_committed(client, temp_db, private_import_root):
    _login(client)
    quiz_id = _create_quiz(client, temp_db, "Missing Key Quiz")
    paper = _digital_pdf("""1. Which option is correct?
A. First
B. Second
C. Third
D. Fourth
""")
    client.post(
        "/teacher/smart-import",
        data={"source_files": (io.BytesIO(paper), "missing-key.pdf")},
        content_type="multipart/form-data",
    )
    conn = get_db_connection(temp_db)
    job_id = conn.execute("SELECT id FROM smart_imports").fetchone()["id"]
    conn.close()

    with pytest.raises(SmartImportError, match="Correct selected review items"):
        commit_smart_import(job_id, 3, 1, "quiz", quiz_id, db_path=temp_db)

    conn = get_db_connection(temp_db)
    assert conn.execute("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", (quiz_id,)).fetchone()[0] == 0
    assert conn.execute("SELECT status FROM smart_imports WHERE id = ?", (job_id,)).fetchone()["status"] == "review"
    conn.close()


def test_scanned_pdf_uses_local_ocr_path_when_available(client, temp_db, private_import_root, monkeypatch):
    _login(client)

    def fake_ocr(_image, _language, _deadline):
        return "1. OCR question?\nA. One\nB. Two\nC. Three\nD. Four\nAnswer Key\n1. B", 87.5

    monkeypatch.setattr(smart_import_service, "_ocr_image", fake_ocr)
    scanned = _digital_pdf("")
    response = client.post(
        "/teacher/smart-import",
        data={"source_files": (io.BytesIO(scanned), "scan.pdf")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"Extraction is ready for review" in response.data

    conn = get_db_connection(temp_db)
    question = conn.execute("SELECT ocr_confidence, correct_answer FROM smart_import_questions").fetchone()
    conn.close()
    assert question["ocr_confidence"] == 87.5
    assert question["correct_answer"] == "B"


def test_multiple_images_and_missing_ocr_dependency_fail_gracefully(client, temp_db, private_import_root, monkeypatch):
    _login(client)

    def unavailable(_language):
        raise OcrUnavailableError("Tesseract OCR unavailable for this test")

    monkeypatch.setattr(smart_import_service, "_ensure_ocr", unavailable)
    response = client.post(
        "/teacher/smart-import",
        data={
            "source_files": [
                (io.BytesIO(_blank_png()), "page-one.png"),
                (io.BytesIO(_blank_png()), "page-two.png"),
            ]
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"Tesseract OCR unavailable for this test" in response.data

    conn = get_db_connection(temp_db)
    failed = conn.execute("SELECT status, source_files_json FROM smart_imports").fetchone()
    conn.close()
    assert failed["status"] == "failed"
    assert json.loads(failed["source_files_json"]) == []
    if private_import_root.exists():
        assert not list(Path(private_import_root).rglob("*"))


def test_multiple_images_create_a_reviewable_image_import(client, temp_db, private_import_root, monkeypatch):
    _login(client)

    def fake_ocr(_image, _language, _deadline):
        return "1. Image import?\nA. Yes\nB. No\nC. Maybe\nD. Never\nAnswer Key\n1. A", 91.0

    monkeypatch.setattr(smart_import_service, "_ocr_image", fake_ocr)
    response = client.post(
        "/teacher/smart-import",
        data={
            "source_files": [
                (io.BytesIO(_blank_png()), "page-one.png"),
                (io.BytesIO(_blank_png()), "page-two.png"),
            ]
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"Extraction is ready for review" in response.data

    conn = get_db_connection(temp_db)
    job = conn.execute("SELECT id, source_type, status, detected_count FROM smart_imports").fetchone()
    duplicates = conn.execute(
        "SELECT duplicate_status FROM smart_import_questions WHERE import_id = ? ORDER BY position", (job["id"],)
    ).fetchall()
    conn.close()
    assert job["source_type"] == "image"
    assert job["status"] == "review"
    assert job["detected_count"] == 2
    assert duplicates[1]["duplicate_status"] == "exact"


def test_invalid_file_and_other_teacher_cannot_access_pending_import(client, temp_db, private_import_root):
    _login(client)
    invalid = client.post(
        "/teacher/smart-import",
        data={"source_files": (io.BytesIO(b"not a document"), "notes.txt")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"Supported import files" in invalid.data

    paper = _digital_pdf("""1. Secure import question?
A. yes
B. no
C. maybe
D. never
Answer Key
1. A""")
    client.post(
        "/teacher/smart-import",
        data={"source_files": (io.BytesIO(paper), "private.pdf")},
        content_type="multipart/form-data",
    )
    conn = get_db_connection(temp_db)
    job_id = conn.execute(
        "SELECT id FROM smart_imports WHERE original_filename = 'private.pdf'"
    ).fetchone()["id"]
    conn.execute(
        "INSERT INTO colleges (name, code, status, plan_id) VALUES (?, ?, 'active', 1)",
        ("Other College", "OTHER-COLLEGE"),
    )
    conn.execute(
        "INSERT INTO users (username, email, password, role, college_id, full_name, status) VALUES (?, ?, ?, 'teacher', 2, ?, 'active')",
        ("second_import_teacher", "second-import@example.test", generate_password_hash("otherpass"), "Other Teacher"),
    )
    conn.commit()
    conn.close()

    client.get("/logout")
    _login(client, "second_import_teacher", "otherpass")
    denied = client.get(f"/teacher/smart-import/{job_id}/review", follow_redirects=True)
    assert b"Import not found or access denied" in denied.data
