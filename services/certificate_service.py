"""
Certificate Generation & Verification Service
QuizMaster — Online Examination Management System

Handles:
- Automatic issuance upon passing a published & fully evaluated quiz
- Unique tamper-resistant Certificate IDs (e.g. QM-2026-A1B2C3D4)
- Public verification and institutional branding support
"""

import uuid
from datetime import datetime
from database import get_db_connection


def issue_certificate_if_eligible(attempt_id, db_path=None):
    """
    Evaluates whether an attempt qualifies for a certificate and generates one idempotently.
    Eligibility criteria:
    - Attempt status in ('completed', 'timed_out')
    - needs_manual_evaluation == 0
    - Quiz results_published == 1
    - Not a guest attempt (or registered user) -> actually registered users get persistent certificates;
      guests can also receive certificate if they supplied a name!
    - percentage >= passing_marks
    Returns certificate dict or None.
    """
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    existing = cursor.execute("""
        SELECT * FROM certificates WHERE attempt_id = ?
    """, (attempt_id,)).fetchone()
    if existing:
        conn.close()
        return dict(existing)

    row = cursor.execute("""
        SELECT qa.id AS attempt_id, qa.user_id, qa.quiz_id, qa.score, qa.max_marks,
               qa.total_questions, qa.percentage, qa.status, qa.needs_manual_evaluation,
               qa.is_guest, qa.guest_name, qa.college_id,
               q.title AS quiz_title, COALESCE(q.passing_marks, 40.0) AS passing_marks,
               COALESCE(q.results_published, 1) AS results_published,
               u.username, u.full_name
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        JOIN users u ON u.id = qa.user_id
        WHERE qa.id = ?
    """, (attempt_id,)).fetchone()

    if not row:
        conn.close()
        return None

    if row["status"] not in ("completed", "timed_out"):
        conn.close()
        return None
    if row["needs_manual_evaluation"]:
        conn.close()
        return None
    if row["results_published"] == 0:
        conn.close()
        return None

    passing_marks = float(row["passing_marks"] or 40.0)
    pct = float(row["percentage"] or 0.0)
    if pct < passing_marks:
        conn.close()
        return None

    recipient_name = (
        row["guest_name"] if row["is_guest"] and row["guest_name"]
        else (row["full_name"] or row["username"])
    )
    max_marks = float(row["max_marks"]) if row["max_marks"] and float(row["max_marks"]) > 0 else float(row["total_questions"] or 1)
    cert_code = f"QM-{datetime.now().year}-{uuid.uuid4().hex[:8].upper()}"
    college_id = row["college_id"] or 1

    cursor.execute("""
        INSERT INTO certificates (
            certificate_code, college_id, quiz_id, attempt_id, user_id,
            recipient_name, quiz_title, score, max_marks, percentage
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        cert_code, college_id, row["quiz_id"], attempt_id, row["user_id"],
        recipient_name, row["quiz_title"], float(row["score"]), max_marks, pct
    ))
    cert_id = cursor.lastrowid
    conn.commit()
    cert = cursor.execute("SELECT * FROM certificates WHERE id = ?", (cert_id,)).fetchone()
    conn.close()
    return dict(cert) if cert else None


def get_student_certificates(user_id, db_path=None):
    """Returns all valid certificates earned by a registered student."""
    conn = get_db_connection(db_path)
    certs = conn.execute("""
        SELECT cert.*, c.name AS college_name, c.certificate_title, c.certificate_subtitle, c.certificate_signatory
        FROM certificates cert
        JOIN colleges c ON c.id = cert.college_id
        WHERE cert.user_id = ? AND cert.revoked = 0
        ORDER BY cert.issued_at DESC, cert.id DESC
    """, (user_id,)).fetchall()
    conn.close()
    return [dict(c) for c in certs]


def get_certificate_by_code(cert_code, db_path=None):
    """Retrieves certificate + institutional branding by public verification code."""
    conn = get_db_connection(db_path)
    cert = conn.execute("""
        SELECT cert.*, c.name AS college_name, c.code AS college_code,
               c.certificate_title, c.certificate_subtitle, c.certificate_signatory, c.brand_color
        FROM certificates cert
        JOIN colleges c ON c.id = cert.college_id
        WHERE cert.certificate_code = ?
    """, (cert_code.strip().upper(),)).fetchone()
    conn.close()
    return dict(cert) if cert else None
