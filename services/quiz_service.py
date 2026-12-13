"""
Quiz & Question Management Service

Provides modular business logic for:
- Quiz CRUD, status toggling, scheduling, and tenant/class filtering
- Question CRUD across all supported question types
- Secure student exam session initialization (hiding answer keys, shuffling, attempt limits)
- Auto-save drafts, bookmarking, and integrity event logging
- Full attempt history retrieval and review generation (respecting result visibility)
- Audit logging for administrative actions
"""

import json
import random
from datetime import datetime, timezone
from werkzeug.security import check_password_hash
from database import get_db_connection
from services.question_types import normalize_question_payload


# ==============================================================================
# AUDIT LOGGING HELPER
# ==============================================================================
def log_audit(user_id, username, action, entity_type=None, entity_id=None, details=None, ip_address=None, db_path=None):
    """Logs system and administrative actions for accountability and traceability."""
    try:
        conn = get_db_connection(db_path)
        conn.execute("""
            INSERT INTO audit_logs (user_id, username, action, entity_type, entity_id, details, ip_address)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (user_id, username, action, entity_type, entity_id, details, ip_address))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[Audit Log Warning] {e}")


def _parse_dt(val):
    if not val:
        return None
    txt = str(val).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(txt[:19], fmt)
        except ValueError:
            continue
    return None


# ==============================================================================
# QUIZ OPERATIONS
# ==============================================================================
def get_available_quizzes(search_query=None, published_only=True, college_id=None,
                          user_id=None, class_id=None, db_path=None):
    """
    Returns quizzes matching criteria with question count, attempt count, and schedule info.
    When college_id/user_id are provided (Student Portal), enforces tenant isolation
    and class/student assignment rules.
    """
    conn = get_db_connection(db_path)
    sql = """
        SELECT
            q.*,
            cl.name AS class_name,
            cl.section AS class_section,
            COUNT(DISTINCT quest.id) AS question_count,
            COUNT(DISTINCT qa.id) AS attempt_count
        FROM quizzes q
        LEFT JOIN classes cl ON cl.id = q.class_id
        LEFT JOIN questions quest ON quest.quiz_id = q.id
        LEFT JOIN quiz_attempts qa ON qa.quiz_id = q.id
    """
    conditions = []
    params = []

    if published_only:
        conditions.append("q.is_published = 1")

    if college_id is not None:
        conditions.append("q.college_id = ?")
        params.append(college_id)

    if user_id is not None and published_only:
        # Exclude link-only exams from public catalog unless explicitly assigned to student/class
        if class_id is not None:
            conditions.append("""
                (
                    (COALESCE(q.access_mode, 'registered') != 'link' AND (q.class_id IS NULL OR q.class_id = ?))
                    OR EXISTS (
                        SELECT 1 FROM quiz_assignments qas
                        WHERE qas.quiz_id = q.id AND (qas.student_id = ? OR qas.class_id = ?)
                    )
                )
            """)
            params.extend([class_id, user_id, class_id])
        else:
            conditions.append("""
                (
                    (COALESCE(q.access_mode, 'registered') != 'link' AND q.class_id IS NULL)
                    OR EXISTS (
                        SELECT 1 FROM quiz_assignments qas
                        WHERE qas.quiz_id = q.id AND qas.student_id = ?
                    )
                )
            """)
            params.append(user_id)

    if search_query and search_query.strip():
        conditions.append("(q.title LIKE ? OR q.description LIKE ? OR COALESCE(q.subject, '') LIKE ?)")
        term = f"%{search_query.strip()}%"
        params.extend([term, term, term])

    if conditions:
        sql += " WHERE " + " AND ".join(conditions)

    sql += " GROUP BY q.id ORDER BY q.created_at DESC, q.id DESC"

    quizzes = conn.execute(sql, params).fetchall()
    conn.close()
    return quizzes


def get_quiz_by_id(quiz_id, college_id=None, db_path=None):
    """Fetches a single quiz by ID, optionally scoped to a college."""
    conn = get_db_connection(db_path)
    if college_id is not None:
        quiz = conn.execute("SELECT * FROM quizzes WHERE id = ? AND college_id = ?", (quiz_id, college_id)).fetchone()
    else:
        quiz = conn.execute("SELECT * FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
    conn.close()
    return quiz


def get_quiz_by_token(access_token, db_path=None):
    """Fetches a quiz by its secure external access token."""
    if not access_token:
        return None
    conn = get_db_connection(db_path)
    quiz = conn.execute("""
        SELECT q.*, c.name AS college_name, COUNT(qst.id) AS question_count
        FROM quizzes q
        LEFT JOIN colleges c ON c.id = q.college_id
        LEFT JOIN questions qst ON qst.quiz_id = q.id
        WHERE q.access_token = ?
        GROUP BY q.id
    """, (access_token.strip(),)).fetchone()
    conn.close()
    return quiz


def create_quiz(title, description, duration, is_published=1, user_id=None, username=None,
                college_id=1, db_path=None):
    """Creates a new quiz record and logs the action."""
    title = title.strip()
    if not title:
        raise ValueError("Quiz title cannot be empty.")
    if duration is None or int(duration) < 1:
        raise ValueError("Duration must be at least 1 minute.")

    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO quizzes (title, description, duration, is_published, college_id, created_by)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (title, description.strip() if description else "", int(duration), int(is_published),
          college_id or 1, user_id or 1))
    quiz_id = cursor.lastrowid
    conn.commit()
    conn.close()

    log_audit(user_id, username, "CREATE_QUIZ", "quizzes", quiz_id, f"Created quiz: '{title}' ({duration} mins)", db_path=db_path)
    return quiz_id


def update_quiz(quiz_id, title, description, duration, is_published, user_id=None, username=None,
                college_id=None, db_path=None):
    """Updates an existing quiz record and logs the action."""
    title = title.strip()
    if not title:
        raise ValueError("Quiz title cannot be empty.")
    if duration is None or int(duration) < 1:
        raise ValueError("Duration must be at least 1 minute.")

    conn = get_db_connection(db_path)
    if college_id is not None:
        conn.execute("""
            UPDATE quizzes
            SET title = ?, description = ?, duration = ?, is_published = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND college_id = ?
        """, (title, description.strip() if description else "", int(duration), int(is_published), quiz_id, college_id))
    else:
        conn.execute("""
            UPDATE quizzes
            SET title = ?, description = ?, duration = ?, is_published = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (title, description.strip() if description else "", int(duration), int(is_published), quiz_id))
    conn.commit()
    conn.close()

    log_audit(user_id, username, "UPDATE_QUIZ", "quizzes", quiz_id, f"Updated quiz: '{title}'", db_path=db_path)


def delete_quiz(quiz_id, user_id=None, username=None, college_id=None, db_path=None):
    """Deletes a quiz and safely cascades related questions and attempts."""
    conn = get_db_connection(db_path)
    if college_id is not None:
        quiz = conn.execute("SELECT title FROM quizzes WHERE id = ? AND college_id = ?", (quiz_id, college_id)).fetchone()
    else:
        quiz = conn.execute("SELECT title FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()

    if not quiz:
        conn.close()
        raise ValueError("Quiz not found.")

    conn.execute("DELETE FROM quizzes WHERE id = ?", (quiz_id,))
    conn.commit()
    conn.close()

    log_audit(user_id, username, "DELETE_QUIZ", "quizzes", quiz_id, f"Deleted quiz: '{quiz['title']}'", db_path=db_path)


def toggle_quiz_publish(quiz_id, user_id=None, username=None, college_id=None, db_path=None):
    """Toggles published status of a quiz."""
    conn = get_db_connection(db_path)
    if college_id is not None:
        quiz = conn.execute("SELECT id, title, is_published FROM quizzes WHERE id = ? AND college_id = ?",
                            (quiz_id, college_id)).fetchone()
    else:
        quiz = conn.execute("SELECT id, title, is_published FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()

    if not quiz:
        conn.close()
        raise ValueError("Quiz not found.")

    new_status = 0 if quiz["is_published"] == 1 else 1
    conn.execute("UPDATE quizzes SET is_published = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (new_status, quiz_id))
    conn.commit()
    conn.close()

    action_name = "PUBLISH_QUIZ" if new_status == 1 else "UNPUBLISH_QUIZ"
    log_audit(user_id, username, action_name, "quizzes", quiz_id, f"Status set to {new_status}", db_path=db_path)
    return new_status


# ==============================================================================
# QUESTION OPERATIONS
# ==============================================================================
def get_questions_for_student(quiz_id, attempt_id=None, db_path=None):
    """
    CRITICAL SECURITY FUNCTION:
    Fetches questions for taking a quiz.
    Intentionally omits `correct_answer`, `accepted_answers`, `rubric`, and `explanation`
    to prevent cheating.
    Respects attempt-level question randomization/selection and option randomization.
    """
    conn = get_db_connection(db_path)
    raw_rows = conn.execute("""
        SELECT id, quiz_id, question, option_a, option_b, option_c, option_d,
               COALESCE(question_type, 'mcq') AS question_type,
               COALESCE(marks, 1.0) AS marks,
               COALESCE(negative_marks, 0.0) AS negative_marks,
               matching_pairs_json, accepted_answers,
               media_path, media_type, embed_url
        FROM questions
        WHERE quiz_id = ?
        ORDER BY id ASC
    """, (quiz_id,)).fetchall()

    attempt_order = None
    option_orders = {}
    if attempt_id is not None:
        att = conn.execute("""
            SELECT question_order_json, option_order_json
            FROM quiz_attempts WHERE id = ?
        """, (attempt_id,)).fetchone()
        if att:
            if att["question_order_json"]:
                try:
                    attempt_order = [int(x) for x in json.loads(att["question_order_json"])]
                except Exception:
                    attempt_order = None
            if att["option_order_json"]:
                try:
                    option_orders = json.loads(att["option_order_json"])
                except Exception:
                    option_orders = {}

    conn.close()

    # Order questions per attempt_order if set
    if attempt_order:
        row_map = {r["id"]: r for r in raw_rows}
        ordered_rows = [row_map[qid] for qid in attempt_order if qid in row_map]
    else:
        ordered_rows = list(raw_rows)

    questions = []
    for r in ordered_rows:
        q_dict = dict(r)
        q_type = (q_dict.get("question_type") or "mcq").lower()

        # Strip secret accepted_answers while retaining ONLY blank_count for fill_blank UI
        blank_count = 1
        if q_type == "fill_blank" and q_dict.get("accepted_answers"):
            try:
                blanks = json.loads(q_dict["accepted_answers"])
                if isinstance(blanks, list) and blanks:
                    blank_count = len(blanks)
            except Exception:
                blank_count = 1
        q_dict.pop("accepted_answers", None)
        q_dict["blank_count"] = blank_count

        # For matching: expose left prompts and a shuffled pool of right choices without exposing pairing
        matching_lefts = []
        matching_rights = []
        if q_type == "matching" and q_dict.get("matching_pairs_json"):
            try:
                pairs = json.loads(q_dict["matching_pairs_json"])
                matching_lefts = [p["left"] for p in pairs]
                matching_rights = [p["right"] for p in pairs]
                random.shuffle(matching_rights)
            except Exception:
                pass
        q_dict.pop("matching_pairs_json", None)
        q_dict["matching_lefts"] = matching_lefts
        q_dict["matching_rights"] = matching_rights

        # Build ordered option tuples [(key, text), ...] respecting option randomization
        opts_map = {
            "A": q_dict.get("option_a") or "",
            "B": q_dict.get("option_b") or "",
            "C": q_dict.get("option_c") or "",
            "D": q_dict.get("option_d") or "",
        }
        custom_order = option_orders.get(str(q_dict["id"]))
        if custom_order and isinstance(custom_order, list):
            ordered_opts = [(k, opts_map[k]) for k in custom_order if opts_map.get(k)]
        else:
            ordered_opts = [(k, opts_map[k]) for k in ("A", "B", "C", "D") if opts_map.get(k)]
        q_dict["ordered_options"] = ordered_opts

        questions.append(q_dict)

    return questions


def get_questions_for_admin(quiz_id, db_path=None):
    """Fetches all questions for a quiz including answer keys, rubrics, and media."""
    conn = get_db_connection(db_path)
    questions = conn.execute("""
        SELECT *
        FROM questions
        WHERE quiz_id = ?
        ORDER BY id ASC
    """, (quiz_id,)).fetchall()
    conn.close()
    return questions


def add_question(quiz_id, question, option_a, option_b, option_c, option_d, correct_answer,
                 explanation="", user_id=None, username=None, question_type="mcq",
                 marks=1.0, negative_marks=0.0, accepted_answers="", matching_pairs_raw="",
                 rubric="", topic="", difficulty="medium", partial_credit=1, case_sensitive=0,
                 media_path=None, media_type=None, embed_url=None, db_path=None):
    """Adds a new question to a quiz with uniform validation across all 8 types."""
    norm = normalize_question_payload(
        question_text=question,
        question_type=question_type,
        marks=marks,
        negative_marks=negative_marks,
        option_a=option_a,
        option_b=option_b,
        option_c=option_c,
        option_d=option_d,
        correct_answer=correct_answer,
        accepted_answers=accepted_answers,
        matching_pairs_raw=matching_pairs_raw,
        explanation=explanation,
        rubric=rubric,
        topic=topic,
        difficulty=difficulty,
        partial_credit=partial_credit,
        case_sensitive=case_sensitive,
        media_path=media_path,
        media_type=media_type,
        embed_url=embed_url,
    )

    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO questions (
            quiz_id, question, option_a, option_b, option_c, option_d,
            correct_answer, explanation, question_type, marks, negative_marks,
            topic, difficulty, rubric, accepted_answers, matching_pairs_json,
            media_path, media_type, embed_url, partial_credit, case_sensitive
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        quiz_id, norm["question"], norm["option_a"], norm["option_b"], norm["option_c"], norm["option_d"],
        norm["correct_answer"], norm["explanation"], norm["question_type"], norm["marks"], norm["negative_marks"],
        norm["topic"], norm["difficulty"], norm["rubric"], norm["accepted_answers"], norm["matching_pairs_json"],
        norm["media_path"], norm["media_type"], norm["embed_url"], norm["partial_credit"], norm["case_sensitive"]
    ))
    q_id = cursor.lastrowid
    conn.commit()
    conn.close()

    log_audit(user_id, username, "ADD_QUESTION", "questions", q_id, f"Added {norm['question_type']} question to quiz #{quiz_id}", db_path=db_path)
    return q_id


def get_question_by_id(question_id, db_path=None):
    """Fetches a single question by ID."""
    conn = get_db_connection(db_path)
    q = conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
    conn.close()
    return q


def update_question(question_id, question, option_a, option_b, option_c, option_d, correct_answer,
                    explanation="", user_id=None, username=None, question_type="mcq",
                    marks=1.0, negative_marks=0.0, accepted_answers="", matching_pairs_raw="",
                    rubric="", topic="", difficulty="medium", partial_credit=1, case_sensitive=0,
                    media_path=None, media_type=None, embed_url=None, keep_existing_media=True, db_path=None):
    """Updates an existing question across all 8 types."""
    existing = get_question_by_id(question_id, db_path=db_path)
    if not existing:
        raise ValueError("Question not found.")

    if keep_existing_media and media_path is None:
        media_path = existing["media_path"] if "media_path" in existing.keys() else None
        media_type = existing["media_type"] if "media_type" in existing.keys() else None

    norm = normalize_question_payload(
        question_text=question,
        question_type=question_type,
        marks=marks,
        negative_marks=negative_marks,
        option_a=option_a,
        option_b=option_b,
        option_c=option_c,
        option_d=option_d,
        correct_answer=correct_answer,
        accepted_answers=accepted_answers,
        matching_pairs_raw=matching_pairs_raw,
        explanation=explanation,
        rubric=rubric,
        topic=topic,
        difficulty=difficulty,
        partial_credit=partial_credit,
        case_sensitive=case_sensitive,
        media_path=media_path,
        media_type=media_type,
        embed_url=embed_url,
    )

    conn = get_db_connection(db_path)
    conn.execute("""
        UPDATE questions
        SET question = ?, option_a = ?, option_b = ?, option_c = ?, option_d = ?,
            correct_answer = ?, explanation = ?, question_type = ?, marks = ?, negative_marks = ?,
            topic = ?, difficulty = ?, rubric = ?, accepted_answers = ?, matching_pairs_json = ?,
            media_path = ?, media_type = ?, embed_url = ?, partial_credit = ?, case_sensitive = ?
        WHERE id = ?
    """, (
        norm["question"], norm["option_a"], norm["option_b"], norm["option_c"], norm["option_d"],
        norm["correct_answer"], norm["explanation"], norm["question_type"], norm["marks"], norm["negative_marks"],
        norm["topic"], norm["difficulty"], norm["rubric"], norm["accepted_answers"], norm["matching_pairs_json"],
        norm["media_path"], norm["media_type"], norm["embed_url"], norm["partial_credit"], norm["case_sensitive"],
        question_id
    ))
    conn.commit()
    conn.close()

    log_audit(user_id, username, "UPDATE_QUESTION", "questions", question_id, f"Updated question #{question_id}", db_path=db_path)


def delete_question(question_id, user_id=None, username=None, db_path=None):
    """Deletes a question."""
    conn = get_db_connection(db_path)
    conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
    conn.commit()
    conn.close()

    log_audit(user_id, username, "DELETE_QUESTION", "questions", question_id, f"Deleted question #{question_id}", db_path=db_path)


# ==============================================================================
# ATTEMPT & EXAM LIFECYCLE
# ==============================================================================
def start_quiz_attempt(user_id, quiz_id, ip_address=None, access_password=None,
                       bypass_checks=False, is_guest=False, guest_name=None,
                       guest_email=None, guest_token=None, db_path=None):
    """
    Initializes a new attempt record or resumes an active in_progress attempt.
    Enforces schedule windows, IP allowlists, password gates, attempt limits,
    and generates shuffled question/option orderings.
    Returns: (attempt_id, is_new_attempt, quiz_dict)
    """
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    quiz = cursor.execute("""
        SELECT q.*, COUNT(qst.id) AS question_count
        FROM quizzes q
        LEFT JOIN questions qst ON qst.quiz_id = q.id
        WHERE q.id = ?
        GROUP BY q.id
    """, (quiz_id,)).fetchone()

    if not quiz:
        conn.close()
        raise ValueError("Quiz not found.")

    if quiz["question_count"] == 0:
        conn.close()
        raise ValueError("This quiz does not have any questions yet.")

    q_keys = quiz.keys()

    # Check existing in-progress attempt first (allows resuming safely)
    if is_guest and guest_token:
        existing = cursor.execute("""
            SELECT id, started_at
            FROM quiz_attempts
            WHERE quiz_id = ? AND guest_token = ? AND status = 'in_progress'
            ORDER BY id DESC LIMIT 1
        """, (quiz_id, guest_token)).fetchone()
    else:
        existing = cursor.execute("""
            SELECT id, started_at
            FROM quiz_attempts
            WHERE user_id = ? AND quiz_id = ? AND status = 'in_progress'
            ORDER BY id DESC LIMIT 1
        """, (user_id, quiz_id)).fetchone()

    if existing:
        conn.close()
        return existing["id"], False, dict(quiz)

    if not bypass_checks:
        if not quiz["is_published"]:
            conn.close()
            raise ValueError("This examination is currently unpublished / in draft state.")

        # Schedule window checks
        now_local = datetime.now()
        start_dt = _parse_dt(quiz["start_time"] if "start_time" in q_keys else None)
        end_dt = _parse_dt(quiz["end_time"] if "end_time" in q_keys else None)
        if start_dt and now_local < start_dt:
            conn.close()
            raise ValueError(f"This examination opens at {start_dt.strftime('%Y-%m-%d %H:%M')}.")
        if end_dt and now_local > end_dt:
            conn.close()
            raise ValueError(f"This examination closed at {end_dt.strftime('%Y-%m-%d %H:%M')}.")

        # IP allowlist check
        allowed_ips = (quiz["allowed_ips"] or "").strip() if "allowed_ips" in q_keys else ""
        if allowed_ips and ip_address:
            allowed_list = [ip.strip() for ip in allowed_ips.split(",") if ip.strip()]
            if allowed_list and ip_address not in allowed_list:
                conn.close()
                raise PermissionError("Access denied: Your IP address is not authorized for this examination.")

        # Password check
        stored_pw = quiz["access_password"] if "access_password" in q_keys else None
        if stored_pw:
            if not access_password:
                conn.close()
                raise PermissionError("Password required to start this examination.")
            if stored_pw.startswith(("scrypt:", "pbkdf2:")):
                valid_pw = check_password_hash(stored_pw, access_password)
            else:
                valid_pw = (access_password == stored_pw)
            if not valid_pw:
                conn.close()
                raise PermissionError("Incorrect examination password.")

        # Attempt & Re-sit limits for registered students
        if not is_guest:
            prior = cursor.execute("""
                SELECT COUNT(*) AS cnt, MAX(COALESCE(passed, 0)) AS ever_passed
                FROM quiz_attempts
                WHERE user_id = ? AND quiz_id = ? AND status IN ('completed', 'timed_out')
            """, (user_id, quiz_id)).fetchone()
            prior_cnt = prior["cnt"] if prior else 0
            ever_passed = bool(prior["ever_passed"]) if prior else False

            max_att = int(quiz["max_attempts"] or 0) if "max_attempts" in q_keys else 0
            allow_resit = int(quiz["allow_resit"]) if "allow_resit" in q_keys and quiz["allow_resit"] is not None else 1
            resit_only_if_failed = int(quiz["resit_only_if_failed"] or 0) if "resit_only_if_failed" in q_keys else 0

            if max_att > 0 and prior_cnt >= max_att:
                conn.close()
                raise ValueError(f"Maximum attempt limit ({max_att}) reached for this examination.")
            if allow_resit == 0 and prior_cnt >= 1:
                conn.close()
                raise ValueError("Re-attempts are disabled for this examination. You have already submitted it.")
            if resit_only_if_failed and ever_passed and prior_cnt >= 1:
                conn.close()
                raise ValueError("You have already passed this examination; re-sits are limited to unsuccessful attempts.")

    # Select and order questions for this attempt
    q_rows = cursor.execute("""
        SELECT id, COALESCE(question_type, 'mcq') AS question_type,
               COALESCE(marks, 1.0) AS marks,
               option_a, option_b, option_c, option_d
        FROM questions
        WHERE quiz_id = ?
        ORDER BY id ASC
    """, (quiz_id,)).fetchall()

    selected_rows = list(q_rows)
    if ("shuffle_questions" in q_keys and quiz["shuffle_questions"]) or (
        "question_count_limit" in q_keys and int(quiz["question_count_limit"] or 0) > 0
    ):
        if quiz["shuffle_questions"]:
            random.shuffle(selected_rows)
        limit = int(quiz["question_count_limit"] or 0) if "question_count_limit" in q_keys else 0
        if limit > 0 and limit < len(selected_rows):
            selected_rows = selected_rows[:limit]

    q_order_ids = [r["id"] for r in selected_rows]
    total_q = len(selected_rows)
    max_marks = sum(float(r["marks"] or 1.0) for r in selected_rows)

    # Option randomization mapping
    opt_orders = {}
    if "randomize_answers" in q_keys and quiz["randomize_answers"]:
        for r in selected_rows:
            qt = (r["question_type"] or "mcq").lower()
            if qt in ("mcq", "multiple_answer"):
                keys = [k for k in ("A", "B", "C", "D") if (r[f"option_{k.lower()}"] or "").strip()]
                random.shuffle(keys)
                opt_orders[str(r["id"])] = keys

    college_id = quiz["college_id"] if "college_id" in q_keys and quiz["college_id"] else 1

    cursor.execute("""
        INSERT INTO quiz_attempts (
            user_id, quiz_id, status, started_at, total_questions, max_marks,
            college_id, question_order_json, option_order_json,
            is_guest, guest_name, guest_email, guest_token, ip_address
        ) VALUES (?, ?, 'in_progress', CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        user_id, quiz_id, total_q, max_marks, college_id,
        json.dumps(q_order_ids), json.dumps(opt_orders) if opt_orders else None,
        1 if is_guest else 0, guest_name, guest_email, guest_token, ip_address
    ))
    attempt_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return attempt_id, True, dict(quiz)


def save_attempt_autosave(attempt_id, user_id, draft_answers, bookmarks=None,
                          guest_token=None, db_path=None):
    """Persists draft answers and bookmarked question IDs while an attempt is in progress."""
    conn = get_db_connection(db_path)
    att = conn.execute("""
        SELECT id, user_id, status, guest_token
        FROM quiz_attempts WHERE id = ?
    """, (attempt_id,)).fetchone()

    if not att:
        conn.close()
        raise ValueError("Attempt not found.")
    if guest_token and att["guest_token"] != guest_token:
        conn.close()
        raise PermissionError("Unauthorized attempt.")
    elif not guest_token and user_id is not None and att["user_id"] != user_id:
        conn.close()
        raise PermissionError("Unauthorized attempt.")
    if att["status"] != "in_progress":
        conn.close()
        return False

    if bookmarks is not None:
        conn.execute("""
            UPDATE quiz_attempts
            SET draft_answers_json = ?, bookmarks_json = ?
            WHERE id = ?
        """, (json.dumps(draft_answers or {}), json.dumps(list(bookmarks)), attempt_id))
    else:
        conn.execute("""
            UPDATE quiz_attempts
            SET draft_answers_json = ?
            WHERE id = ?
        """, (json.dumps(draft_answers or {}), attempt_id))

    conn.commit()
    conn.close()
    return True


def log_integrity_event(attempt_id, event_type, details="", ip_address=None, user_id=None, db_path=None):
    """Records examination integrity events (e.g., tab_switch, window_blur) into audit log."""
    conn = get_db_connection(db_path)
    att = conn.execute("SELECT id, quiz_id, user_id FROM quiz_attempts WHERE id = ?", (attempt_id,)).fetchone()
    if not att:
        conn.close()
        return False

    conn.execute("""
        INSERT INTO exam_integrity_logs (attempt_id, quiz_id, user_id, event_type, details, ip_address)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (attempt_id, att["quiz_id"], user_id or att["user_id"], event_type[:64], (details or "")[:500], ip_address))

    if event_type in ("tab_switch", "window_blur"):
        conn.execute("""
            UPDATE quiz_attempts SET tab_switch_count = COALESCE(tab_switch_count, 0) + 1 WHERE id = ?
        """, (attempt_id,))

    conn.commit()
    conn.close()
    return True


def get_attempt_detail(attempt_id, user_id=None, is_admin=False, guest_token=None, db_path=None):
    """
    Retrieves full attempt record with question breakdown and student answers.
    Enforces authorization check unless admin.
    Respects BOTH results_published and show_correct_answers flags to prevent answer leaks.
    """
    conn = get_db_connection(db_path)
    attempt = conn.execute("""
        SELECT qa.*, q.title AS quiz_title, q.description AS quiz_description,
               q.duration AS quiz_duration,
               COALESCE(q.results_published, 1) AS results_published,
               COALESCE(q.show_correct_answers, 1) AS show_correct_answers,
               COALESCE(q.passing_marks, 40.0) AS passing_marks,
               COALESCE(q.allow_bookmark, 1) AS allow_bookmark,
               COALESCE(q.tab_switch_warning, 1) AS tab_switch_warning,
               q.instructions,
               u.username, u.email, u.full_name
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        JOIN users u ON u.id = qa.user_id
        WHERE qa.id = ?
    """, (attempt_id,)).fetchone()

    if not attempt:
        conn.close()
        return None

    if not is_admin:
        if guest_token:
            if attempt["guest_token"] != guest_token:
                conn.close()
                raise PermissionError("Access denied to this attempt.")
        elif user_id is not None and attempt["user_id"] != user_id:
            conn.close()
            raise PermissionError("Access denied to this attempt.")

    # Retrieve answers joined with question details
    review_rows = conn.execute("""
        SELECT
            qst.id AS question_id,
            qst.question,
            qst.option_a,
            qst.option_b,
            qst.option_c,
            qst.option_d,
            qst.correct_answer,
            qst.accepted_answers,
            qst.matching_pairs_json,
            qst.explanation,
            qst.rubric,
            COALESCE(qst.question_type, 'mcq') AS question_type,
            COALESCE(qst.marks, 1.0) AS marks,
            ans.selected_answer,
            ans.descriptive_answer,
            ans.response_json,
            ans.uploaded_file_path,
            ans.uploaded_file_name,
            COALESCE(ans.is_correct, 0) AS is_correct,
            ans.awarded_marks,
            ans.feedback
        FROM questions qst
        LEFT JOIN answers ans
            ON ans.question_id = qst.id AND ans.attempt_id = ?
        WHERE qst.quiz_id = ?
        ORDER BY qst.id ASC
    """, (attempt_id, attempt["quiz_id"])).fetchall()

    cert_row = conn.execute("""
        SELECT certificate_code FROM certificates WHERE attempt_id = ? AND revoked = 0
    """, (attempt_id,)).fetchone()

    conn.close()

    # Filter review items if attempt only selected a subset of quiz questions
    selected_order = None
    if attempt["question_order_json"]:
        try:
            selected_order = [int(x) for x in json.loads(attempt["question_order_json"])]
        except Exception:
            selected_order = None

    if selected_order:
        rmap = {r["question_id"]: r for r in review_rows}
        ordered_review = [rmap[qid] for qid in selected_order if qid in rmap]
    else:
        ordered_review = list(review_rows)

    parsed_review = []
    results_hidden = (not is_admin) and (attempt["results_published"] == 0)
    keys_hidden = (not is_admin) and (attempt["results_published"] == 0 or attempt["show_correct_answers"] == 0)

    for r in ordered_review:
        row_dict = dict(r)
        if results_hidden:
            row_dict["is_correct"] = None
            row_dict["awarded_marks"] = None
            row_dict["feedback"] = None
        if keys_hidden:
            row_dict["correct_answer"] = "Hidden until published"
            row_dict["accepted_answers"] = None
            row_dict["matching_pairs_json"] = None
            row_dict["explanation"] = ""
            row_dict["rubric"] = ""
        parsed_review.append(row_dict)

    attempt_dict = dict(attempt)
    attempt_dict["certificate_code"] = cert_row["certificate_code"] if cert_row else None

    return {
        "attempt": attempt_dict,
        "review": parsed_review
    }


def get_student_attempts(user_id, db_path=None):
    """Returns history of attempts made by a specific student."""
    conn = get_db_connection(db_path)
    attempts = conn.execute("""
        SELECT qa.*, q.title AS quiz_title, q.duration AS quiz_duration,
               COALESCE(q.results_published, 1) AS results_published,
               (SELECT cert.certificate_code FROM certificates cert WHERE cert.attempt_id = qa.id AND cert.revoked = 0) AS certificate_code
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        WHERE qa.user_id = ? AND COALESCE(qa.is_guest, 0) = 0
        ORDER BY qa.id DESC
    """, (user_id,)).fetchall()
    conn.close()
    return attempts


def get_all_attempts_for_admin(
    quiz_id=None, user_id=None, college_id=None, department_id=None, class_id=None,
    subject=None, start_date=None, end_date=None, db_path=None,
):
    """Returns quiz attempts for administrative reporting, scoped by college_id when provided."""
    conn = get_db_connection(db_path)
    sql = """
        SELECT qa.*, q.title AS quiz_title, u.username, u.email
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        JOIN users u ON u.id = qa.user_id
        LEFT JOIN classes cl ON cl.id = q.class_id
        LEFT JOIN courses co ON co.id = cl.course_id
        LEFT JOIN departments d ON d.id = co.department_id
    """
    conditions = []
    params = []

    if college_id is not None:
        conditions.append("q.college_id = ?")
        params.append(college_id)

    if quiz_id:
        conditions.append("qa.quiz_id = ?")
        params.append(quiz_id)

    if user_id:
        conditions.append("qa.user_id = ?")
        params.append(user_id)

    if department_id:
        conditions.append("d.id = ?")
        params.append(department_id)

    if class_id:
        conditions.append("q.class_id = ?")
        params.append(class_id)

    if subject:
        conditions.append("q.subject = ?")
        params.append(subject)

    if start_date:
        conditions.append("date(qa.submitted_at) >= date(?)")
        params.append(start_date)

    if end_date:
        conditions.append("date(qa.submitted_at) <= date(?)")
        params.append(end_date)

    if conditions:
        sql += " WHERE " + " AND ".join(conditions)

    sql += " ORDER BY qa.id DESC"

    attempts = conn.execute(sql, params).fetchall()
    conn.close()
    return attempts
