"""
Question Bank Management & Reuse Service
QuizMaster — Online Examination Management System

Features:
- Question Bank CRUD with college isolation & peer sharing (is_shared)
- Question Bank Item CRUD supporting all 8 question types
- Search and filter by subject, category, difficulty, topic, and question type
- Bulk CSV import & export
- Reuse bank questions in quizzes and archive quiz questions to banks
"""

import csv
import io
import json
from database import get_db_connection
from services.question_types import normalize_question_payload
from services.quiz_service import log_audit


# ==============================================================================
# QUESTION BANK CRUD
# ==============================================================================
def list_question_banks(teacher_id, college_id, include_shared=True, db_path=None):
    """Lists question banks owned by the teacher (and shared college banks if enabled)."""
    conn = get_db_connection(db_path)
    if include_shared:
        banks = conn.execute("""
            SELECT qb.*, u.username AS owner_username, u.full_name AS owner_name,
                   (SELECT COUNT(*) FROM question_bank_items qbi WHERE qbi.bank_id = qb.id) AS item_count
            FROM question_banks qb
            JOIN users u ON u.id = qb.created_by
            WHERE qb.college_id = ? AND (qb.created_by = ? OR qb.is_shared = 1)
            ORDER BY qb.id DESC
        """, (college_id, teacher_id)).fetchall()
    else:
        banks = conn.execute("""
            SELECT qb.*, u.username AS owner_username, u.full_name AS owner_name,
                   (SELECT COUNT(*) FROM question_bank_items qbi WHERE qbi.bank_id = qb.id) AS item_count
            FROM question_banks qb
            JOIN users u ON u.id = qb.created_by
            WHERE qb.college_id = ? AND qb.created_by = ?
            ORDER BY qb.id DESC
        """, (college_id, teacher_id)).fetchall()
    conn.close()
    return [dict(b) for b in banks]


def get_question_bank(bank_id, teacher_id, college_id, require_owner=False, db_path=None):
    """Retrieves a question bank verifying college isolation and access rights."""
    conn = get_db_connection(db_path)
    bank = conn.execute("""
        SELECT qb.*, u.username AS owner_username, u.full_name AS owner_name
        FROM question_banks qb
        JOIN users u ON u.id = qb.created_by
        WHERE qb.id = ? AND qb.college_id = ?
    """, (bank_id, college_id)).fetchone()
    conn.close()

    if not bank:
        return None
    if require_owner and bank["created_by"] != teacher_id:
        return None
    if bank["created_by"] != teacher_id and not bank["is_shared"]:
        return None
    return dict(bank)


def create_question_bank(college_id, created_by, title, subject="", category="General",
                         description="", is_shared=0, db_path=None):
    """Creates a new question bank."""
    title = (title or "").strip()
    if not title:
        raise ValueError("Question bank title is required.")

    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO question_banks (college_id, created_by, title, subject, category, description, is_shared)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        college_id,
        created_by,
        title,
        (subject or "").strip(),
        (category or "General").strip(),
        (description or "").strip(),
        1 if is_shared else 0
    ))
    bank_id = cursor.lastrowid
    conn.commit()
    conn.close()

    log_audit(created_by, f"User #{created_by}", "CREATE_QUESTION_BANK", "question_banks", bank_id,
              f"Created question bank '{title}'", db_path=db_path)
    return bank_id


def update_question_bank(bank_id, teacher_id, college_id, title, subject="", category="General",
                         description="", is_shared=0, db_path=None):
    """Updates an existing question bank owned by the teacher."""
    bank = get_question_bank(bank_id, teacher_id, college_id, require_owner=True, db_path=db_path)
    if not bank:
        raise PermissionError("Question bank not found or access denied.")

    title = (title or "").strip()
    if not title:
        raise ValueError("Question bank title is required.")

    conn = get_db_connection(db_path)
    conn.execute("""
        UPDATE question_banks
        SET title = ?, subject = ?, category = ?, description = ?, is_shared = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ? AND college_id = ? AND created_by = ?
    """, (
        title, (subject or "").strip(), (category or "General").strip(),
        (description or "").strip(), 1 if is_shared else 0,
        bank_id, college_id, teacher_id
    ))
    conn.commit()
    conn.close()


def delete_question_bank(bank_id, teacher_id, college_id, db_path=None):
    """Deletes a question bank owned by the teacher."""
    bank = get_question_bank(bank_id, teacher_id, college_id, require_owner=True, db_path=db_path)
    if not bank:
        raise PermissionError("Question bank not found or access denied.")

    conn = get_db_connection(db_path)
    conn.execute("DELETE FROM question_banks WHERE id = ? AND college_id = ?", (bank_id, college_id))
    conn.commit()
    conn.close()
    log_audit(teacher_id, f"User #{teacher_id}", "DELETE_QUESTION_BANK", "question_banks", bank_id,
              f"Deleted question bank '{bank['title']}'", db_path=db_path)


# ==============================================================================
# QUESTION BANK ITEMS CRUD & SEARCH
# ==============================================================================
def list_bank_items(bank_id, college_id, search="", difficulty="", question_type="", topic="", db_path=None):
    """Lists items in a question bank with optional filters."""
    conn = get_db_connection(db_path)
    sql = "SELECT * FROM question_bank_items WHERE bank_id = ? AND college_id = ?"
    params = [bank_id, college_id]

    if search and search.strip():
        sql += " AND (question LIKE ? OR topic LIKE ? OR category LIKE ?)"
        term = f"%{search.strip()}%"
        params.extend([term, term, term])
    if difficulty and difficulty.strip():
        sql += " AND difficulty = ?"
        params.append(difficulty.strip().lower())
    if question_type and question_type.strip():
        sql += " AND question_type = ?"
        params.append(question_type.strip().lower())
    if topic and topic.strip():
        sql += " AND topic LIKE ?"
        params.append(f"%{topic.strip()}%")

    sql += " ORDER BY id DESC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def add_bank_item(bank_id, teacher_id, college_id, payload_kwargs, db_path=None):
    """Adds a question item into a bank owned by the teacher."""
    bank = get_question_bank(bank_id, teacher_id, college_id, require_owner=True, db_path=db_path)
    if not bank:
        raise PermissionError("You do not have edit permissions on this question bank.")

    norm = normalize_question_payload(**payload_kwargs)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO question_bank_items (
            bank_id, college_id, created_by, question, question_type,
            option_a, option_b, option_c, option_d, correct_answer,
            accepted_answers, matching_pairs_json, explanation, rubric,
            marks, negative_marks, partial_credit, case_sensitive,
            topic, category, difficulty, media_path, media_type, embed_url
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        bank_id, college_id, teacher_id, norm["question"], norm["question_type"],
        norm["option_a"], norm["option_b"], norm["option_c"], norm["option_d"], norm["correct_answer"],
        norm["accepted_answers"], norm["matching_pairs_json"], norm["explanation"], norm["rubric"],
        norm["marks"], norm["negative_marks"], norm["partial_credit"], norm["case_sensitive"],
        norm["topic"], bank.get("category", "General"), norm["difficulty"],
        norm["media_path"], norm["media_type"], norm["embed_url"]
    ))
    item_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return item_id


def delete_bank_item(item_id, bank_id, teacher_id, college_id, db_path=None):
    """Deletes an item from a question bank owned by the teacher."""
    bank = get_question_bank(bank_id, teacher_id, college_id, require_owner=True, db_path=db_path)
    if not bank:
        raise PermissionError("You do not have edit permissions on this question bank.")

    conn = get_db_connection(db_path)
    conn.execute("DELETE FROM question_bank_items WHERE id = ? AND bank_id = ? AND college_id = ?",
                 (item_id, bank_id, college_id))
    conn.commit()
    conn.close()


# ==============================================================================
# QUIZ <-> QUESTION BANK INTEGRATION
# ==============================================================================
def add_bank_items_to_quiz(bank_id, item_ids, quiz_id, teacher_id, college_id, db_path=None):
    """Copies selected bank items into a target quiz owned/editable by the teacher."""
    bank = get_question_bank(bank_id, teacher_id, college_id, require_owner=False, db_path=db_path)
    if not bank:
        raise PermissionError("Question bank not accessible.")

    conn = get_db_connection(db_path)
    quiz = conn.execute("""
        SELECT q.id FROM quizzes q
        LEFT JOIN quiz_collaborators qc ON qc.quiz_id = q.id AND qc.teacher_id = ?
        WHERE q.id = ? AND q.college_id = ?
          AND (q.created_by = ? OR qc.permission = 'edit')
    """, (teacher_id, quiz_id, college_id, teacher_id)).fetchone()

    if not quiz:
        conn.close()
        raise PermissionError("Target quiz not found or you lack edit access.")

    if not item_ids:
        conn.close()
        return 0

    placeholders = ",".join("?" for _ in item_ids)
    items = conn.execute(f"""
        SELECT * FROM question_bank_items
        WHERE bank_id = ? AND college_id = ? AND id IN ({placeholders})
    """, [bank_id, college_id] + [int(i) for i in item_ids]).fetchall()

    cursor = conn.cursor()
    inserted = 0
    for it in items:
        cursor.execute("""
            INSERT INTO questions (
                quiz_id, question, option_a, option_b, option_c, option_d,
                correct_answer, explanation, question_type, marks, negative_marks,
                topic, difficulty, bank_id, source_bank_item_id, rubric,
                accepted_answers, matching_pairs_json, media_path, media_type,
                embed_url, partial_credit, case_sensitive
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            quiz_id, it["question"], it["option_a"], it["option_b"], it["option_c"], it["option_d"],
            it["correct_answer"], it["explanation"], it["question_type"], it["marks"], it["negative_marks"],
            it["topic"], it["difficulty"], bank_id, it["id"], it["rubric"],
            it["accepted_answers"], it["matching_pairs_json"], it["media_path"], it["media_type"],
            it["embed_url"], it["partial_credit"], it["case_sensitive"]
        ))
        inserted += 1

    conn.commit()
    conn.close()
    return inserted


def save_quiz_question_to_bank(question_id, bank_id, teacher_id, college_id, db_path=None):
    """Archives an existing quiz question into a teacher's question bank."""
    bank = get_question_bank(bank_id, teacher_id, college_id, require_owner=True, db_path=db_path)
    if not bank:
        raise PermissionError("Target question bank not owned by you.")

    conn = get_db_connection(db_path)
    q = conn.execute("""
        SELECT qst.* FROM questions qst
        JOIN quizzes q ON q.id = qst.quiz_id
        WHERE qst.id = ? AND q.college_id = ?
    """, (question_id, college_id)).fetchone()

    if not q:
        conn.close()
        raise ValueError("Question not found.")

    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO question_bank_items (
            bank_id, college_id, created_by, question, question_type,
            option_a, option_b, option_c, option_d, correct_answer,
            accepted_answers, matching_pairs_json, explanation, rubric,
            marks, negative_marks, partial_credit, case_sensitive,
            topic, category, difficulty, media_path, media_type, embed_url
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        bank_id, college_id, teacher_id, q["question"], q["question_type"],
        q["option_a"], q["option_b"], q["option_c"], q["option_d"], q["correct_answer"],
        q["accepted_answers"], q["matching_pairs_json"], q["explanation"], q["rubric"],
        q["marks"], q["negative_marks"], q["partial_credit"], q["case_sensitive"],
        q["topic"] or "", bank.get("category", "General"), q["difficulty"] or "medium",
        q["media_path"], q["media_type"], q["embed_url"]
    ))
    new_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return new_id


# ==============================================================================
# CSV IMPORT & EXPORT
# ==============================================================================
def export_bank_to_csv(bank_id, teacher_id, college_id, db_path=None):
    """Exports all items in a question bank to CSV format."""
    bank = get_question_bank(bank_id, teacher_id, college_id, require_owner=False, db_path=db_path)
    if not bank:
        raise PermissionError("Question bank not accessible.")

    items = list_bank_items(bank_id, college_id, db_path=db_path)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "question", "question_type", "option_a", "option_b", "option_c", "option_d",
        "correct_answer", "accepted_answers", "matching_pairs_json", "marks",
        "negative_marks", "difficulty", "topic", "explanation", "rubric"
    ])
    for it in items:
        writer.writerow([
            it["question"], it["question_type"], it["option_a"], it["option_b"],
            it["option_c"], it["option_d"], it["correct_answer"], it["accepted_answers"] or "",
            it["matching_pairs_json"] or "", it["marks"], it["negative_marks"],
            it["difficulty"], it["topic"] or "", it["explanation"] or "", it["rubric"] or ""
        ])
    return output.getvalue()


def import_bank_from_csv(bank_id, csv_text, teacher_id, college_id, db_path=None):
    """
    Imports question items from CSV text into a question bank.
    Returns (imported_count, errors_list).
    """
    bank = get_question_bank(bank_id, teacher_id, college_id, require_owner=True, db_path=db_path)
    if not bank:
        raise PermissionError("You do not have edit permissions on this question bank.")

    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames or "question" not in [f.strip().lower() for f in reader.fieldnames]:
        raise ValueError("CSV must include a header row with at least a 'question' column.")

    imported = 0
    errors = []
    for idx, row in enumerate(reader, start=2):
        # Normalize keys lowercased
        clean = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        try:
            q_type = clean.get("question_type") or "mcq"
            payload = {
                "question_text": clean.get("question", ""),
                "question_type": q_type,
                "option_a": clean.get("option_a", ""),
                "option_b": clean.get("option_b", ""),
                "option_c": clean.get("option_c", ""),
                "option_d": clean.get("option_d", ""),
                "correct_answer": clean.get("correct_answer", ""),
                "accepted_answers": clean.get("accepted_answers", ""),
                "matching_pairs_raw": clean.get("matching_pairs_json", "") or clean.get("matching_pairs", ""),
                "marks": clean.get("marks") or 1.0,
                "negative_marks": clean.get("negative_marks") or 0.0,
                "difficulty": clean.get("difficulty") or "medium",
                "topic": clean.get("topic", ""),
                "explanation": clean.get("explanation", ""),
                "rubric": clean.get("rubric", ""),
            }
            add_bank_item(bank_id, teacher_id, college_id, payload, db_path=db_path)
            imported += 1
        except Exception as exc:
            errors.append(f"Row {idx}: {str(exc)}")

    return imported, errors
