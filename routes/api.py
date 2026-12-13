"""
REST API & Webhook Integration Blueprint
QuizMaster — Online Examination Management System

Provides:
- Versioned API endpoints (/api/v1/health, /api/v1/quizzes, /api/v1/quizzes/<id>/results)
- SHA-256 API key authentication scoped strictly to college_id
- Extensible outbound webhook dispatcher
"""

import hashlib
import hmac
import json
import secrets
import time
from functools import wraps
from urllib import request as urllib_request
from flask import Blueprint, jsonify, request
from database import get_db_connection


api_bp = Blueprint("api", __name__, url_prefix="/api/v1")


def _hash_token(raw_token):
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def sign_webhook_payload(secret, timestamp, payload):
    """Creates the HMAC signature receivers use to verify a webhook payload."""
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    signed_payload = str(timestamp).encode("utf-8") + b"." + payload
    digest = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def create_api_token(college_id, user_id, name, db_path=None):
    """Generates a new API token, storing only its SHA-256 hash in the database."""
    raw = f"qm_live_{secrets.token_urlsafe(24)}"
    token_hash = _hash_token(raw)
    prefix = raw[:14]

    conn = get_db_connection(db_path)
    conn.execute("""
        INSERT INTO api_tokens (college_id, user_id, name, token_hash, token_prefix)
        VALUES (?, ?, ?, ?, ?)
    """, (college_id, user_id, name.strip(), token_hash, prefix))
    conn.commit()
    conn.close()
    return raw


def api_key_required(f):
    """Validates X-API-Key header and attaches college_id to request context."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        raw_key = request.headers.get("X-API-Key") or request.args.get("api_key")
        if not raw_key:
            return jsonify({"error": "Missing X-API-Key header"}), 401

        t_hash = _hash_token(raw_key.strip())
        conn = get_db_connection()
        row = conn.execute("""
            SELECT id, college_id, user_id, is_active
            FROM api_tokens WHERE token_hash = ?
        """, (t_hash,)).fetchone()
        if not row or not row["is_active"]:
            conn.close()
            return jsonify({"error": "Invalid or revoked API key"}), 403

        conn.execute("UPDATE api_tokens SET last_used_at = CURRENT_TIMESTAMP WHERE id = ?", (row["id"],))
        conn.commit()
        conn.close()

        request.api_college_id = row["college_id"]
        request.api_user_id = row["user_id"]
        return f(*args, **kwargs)
    return wrapper


@api_bp.route("/health")
def health():
    """Public platform health check endpoint."""
    return jsonify({"status": "ok", "service": "QuizMaster API v1"})


@api_bp.route("/quizzes")
@api_key_required
def list_college_quizzes():
    """Returns quizzes belonging strictly to the authenticated college."""
    college_id = request.api_college_id
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT q.id, q.title, q.subject, q.duration, q.is_published, q.passing_marks,
               q.access_mode, q.access_token, q.created_at,
               (SELECT COUNT(*) FROM questions qst WHERE qst.quiz_id = q.id) AS question_count
        FROM quizzes q
        WHERE q.college_id = ?
        ORDER BY q.id DESC
    """, (college_id,)).fetchall()
    conn.close()
    return jsonify({"college_id": college_id, "quizzes": [dict(r) for r in rows]})


@api_bp.route("/quizzes/<int:quiz_id>/results")
@api_key_required
def get_quiz_results_api(quiz_id):
    """Returns completed attempt scores for a quiz belonging to the authenticated college."""
    college_id = request.api_college_id
    conn = get_db_connection()
    quiz = conn.execute("SELECT id, title FROM quizzes WHERE id = ? AND college_id = ?", (quiz_id, college_id)).fetchone()
    if not quiz:
        conn.close()
        return jsonify({"error": "Quiz not found for your institution"}), 404

    attempts = conn.execute("""
        SELECT qa.id AS attempt_id, u.username, u.email, qa.score, qa.max_marks,
               qa.percentage, qa.status, qa.passed, qa.submitted_at
        FROM quiz_attempts qa
        JOIN users u ON u.id = qa.user_id
        WHERE qa.quiz_id = ? AND qa.college_id = ?
        ORDER BY qa.id DESC
    """, (quiz_id, college_id)).fetchall()
    conn.close()

    return jsonify({
        "quiz_id": quiz["id"],
        "quiz_title": quiz["title"],
        "results": [dict(a) for a in attempts]
    })


def dispatch_webhook_event(college_id, event_type, payload, db_path=None):
    """Dispatches signed active webhooks for an event and records delivery outcome."""
    conn = get_db_connection(db_path)
    hooks = conn.execute("""
        SELECT id, target_url, secret FROM webhooks
        WHERE college_id = ? AND event_type = ? AND is_active = 1
    """, (college_id, event_type)).fetchall()

    for h in hooks:
        status_label = "failed"
        try:
            if not h["secret"]:
                status_label = "Error: webhook signing secret is missing"
                conn.execute("UPDATE webhooks SET last_status = ? WHERE id = ?", (status_label, h["id"]))
                continue

            data = json.dumps(
                {"event": event_type, "data": payload},
                separators=(",", ":"), sort_keys=True
            ).encode("utf-8")
            timestamp = str(int(time.time()))
            req = urllib_request.Request(
                h["target_url"],
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "X-QuizMaster-Event": event_type,
                    "X-QuizMaster-Timestamp": timestamp,
                    "X-QuizMaster-Signature": sign_webhook_payload(h["secret"], timestamp, data),
                },
                method="POST"
            )
            with urllib_request.urlopen(req, timeout=2.0) as resp:
                status_label = f"HTTP {resp.status}"
        except Exception as exc:
            status_label = f"Error: {str(exc)[:60]}"
        conn.execute("UPDATE webhooks SET last_status = ? WHERE id = ?", (status_label, h["id"]))

    conn.commit()
    conn.close()
