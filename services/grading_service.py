"""
Core Automatic Grading Service & Performance Optimization Engine

Responsibilities:
- Fast, atomic server-side answer evaluation across all 8 question formats
- Partial-credit scoring for Multiple-Answer, Fill-in-the-Blank, and Matching items
- Configurable negative marking & case-sensitivity
- Manual evaluation queueing for Descriptive, Essay, File Upload, and Rubric Short Answer items
- Percentage calculation based on total possible marks (not raw question count)
- Prevention of duplicate final submissions (race condition guarded)
- High-precision latency telemetry recording (in milliseconds)
- Automatic certificate generation when passing criteria are satisfied
"""

import json
import time
from datetime import datetime, timezone
from database import get_db_connection
from services.certificate_service import issue_certificate_if_eligible


class DuplicateSubmissionError(Exception):
    """Raised when an attempt that is already completed is submitted again."""
    pass


class AttemptNotFoundError(Exception):
    """Raised when the specified attempt ID does not exist."""
    pass


def _clean_score(val):
    rounded = round(float(val), 2)
    return int(rounded) if rounded.is_integer() else rounded


def _parse_json_or_list(raw):
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return list(raw)
    text = str(raw).strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            data = json.loads(text)
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return [x.strip() for x in text.split(",") if x.strip()]


def grade_attempt(attempt_id, user_answers, user_id=None, is_timeout=False, uploaded_files=None, db_path=None):
    """
    Grades a quiz attempt server-side in a single atomic transaction.

    Args:
        attempt_id (int): ID of the quiz_attempt.
        user_answers (dict): Mapping of question_id (int or str) -> submitted answer (str, list, or dict).
        user_id (int, optional): Logged-in user's ID for ownership validation.
        is_timeout (bool): True if submission was triggered by server/client timeout.
        uploaded_files (dict, optional): Mapping of question_id -> {'path': str, 'name': str}.
        db_path (str, optional): Optional override for test databases.
    """
    start_time = time.perf_counter()
    uploaded_files = uploaded_files or {}
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    try:
        # 1. Fetch and lock attempt record
        cursor.execute("""
            SELECT qa.id, qa.user_id, qa.quiz_id, qa.status, qa.started_at,
                   qa.question_order_json, qa.is_guest, qa.college_id,
                   q.duration AS quiz_duration, q.title AS quiz_title,
                   COALESCE(q.passing_marks, 40.0) AS passing_marks,
                   COALESCE(q.negative_marking, 0) AS quiz_negative_marking,
                   COALESCE(q.results_published, 1) AS results_published
            FROM quiz_attempts qa
            JOIN quizzes q ON q.id = qa.quiz_id
            WHERE qa.id = ?
        """, (attempt_id,))
        attempt = cursor.fetchone()

        if not attempt:
            raise AttemptNotFoundError(f"Attempt with ID {attempt_id} was not found.")

        # Ownership guard (allow guest attempt ownership bypass only when user_id matches)
        if user_id is not None and attempt["user_id"] != user_id:
            raise PermissionError("Access denied: Attempt does not belong to the current user.")

        # Duplicate submission guard
        if attempt["status"] in ("completed", "timed_out"):
            cursor.execute("""
                SELECT score, max_marks, total_questions, percentage, submission_latency_ms,
                       duration_taken_seconds, status, needs_manual_evaluation
                FROM quiz_attempts
                WHERE id = ?
            """, (attempt_id,))
            existing = cursor.fetchone()
            conn.close()
            return {
                "attempt_id": attempt_id,
                "score": existing["score"],
                "max_marks": existing["max_marks"],
                "total_questions": existing["total_questions"],
                "percentage": existing["percentage"],
                "latency_ms": existing["submission_latency_ms"],
                "duration_seconds": existing["duration_taken_seconds"],
                "status": existing["status"],
                "needs_manual_evaluation": bool(existing["needs_manual_evaluation"]),
                "is_duplicate": True
            }

        quiz_id = attempt["quiz_id"]
        passing_marks = float(attempt["passing_marks"] or 40.0)
        quiz_neg_enabled = bool(attempt["quiz_negative_marking"])

        # The timer is authoritative on the server.  A student can submit a
        # stale form after the browser countdown reaches zero, so derive the
        # timeout condition from the persisted start time rather than trusting
        # only the client-side ``is_timeout`` flag.
        if attempt["started_at"] and attempt["quiz_duration"] is not None:
            try:
                started_at = datetime.strptime(
                    str(attempt["started_at"]).split(".")[0], "%Y-%m-%d %H:%M:%S"
                )
                now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
                elapsed_seconds = max(0, int((now_utc - started_at).total_seconds()))
                if elapsed_seconds >= int(attempt["quiz_duration"]) * 60:
                    is_timeout = True
            except (TypeError, ValueError):
                # Keep grading functional for legacy/imported records with an
                # unparsable timestamp; their timeout state remains explicit.
                pass

        # 2. Fetch questions for this quiz (respecting attempt question_order_json if subset/shuffled)
        cursor.execute("""
            SELECT id, correct_answer,
                   COALESCE(question_type, 'mcq') AS question_type,
                   COALESCE(marks, 1.0) AS marks,
                   COALESCE(negative_marks, 0.0) AS negative_marks,
                   accepted_answers, matching_pairs_json,
                   COALESCE(partial_credit, 1) AS partial_credit,
                   COALESCE(case_sensitive, 0) AS case_sensitive
            FROM questions
            WHERE quiz_id = ?
            ORDER BY id ASC
        """, (quiz_id,))
        all_questions = cursor.fetchall()

        selected_order = []
        if attempt["question_order_json"]:
            try:
                selected_order = [int(qid) for qid in json.loads(attempt["question_order_json"])]
            except Exception:
                selected_order = []

        if selected_order:
            q_map = {q["id"]: q for q in all_questions}
            questions = [q_map[qid] for qid in selected_order if qid in q_map]
        else:
            questions = list(all_questions)

        total_questions = len(questions)

        score = 0.0
        correct_count = 0
        incorrect_count = 0
        blank_count = 0
        needs_manual = False
        answer_records = []

        # Normalize user_answers keys to int
        raw_user_answers = {}
        for k, v in (user_answers or {}).items():
            try:
                raw_user_answers[int(k)] = v
            except (ValueError, TypeError):
                continue

        # 3. Evaluate each question uniformly by type
        total_max_marks = 0.0
        for q in questions:
            q_id = q["id"]
            q_type = (q["question_type"] or "mcq").lower()
            q_marks = float(q["marks"]) if q["marks"] is not None else 1.0
            q_neg = float(q["negative_marks"]) if q["negative_marks"] is not None else 0.0
            if not quiz_neg_enabled and q_neg == 0:
                q_neg = 0.0
            use_partial = bool(q["partial_credit"])
            case_sens = bool(q["case_sensitive"])
            total_max_marks += q_marks

            user_val = raw_user_answers.get(q_id)
            selected_str = None
            desc_str = None
            resp_json = None
            up_path = None
            up_name = None
            is_correct = 0
            awarded_marks = 0.0

            if q_type in ("mcq", "true_false"):
                correct_ans = (q["correct_answer"] or "").strip().upper()
                selected_ans = user_val.strip().upper() if isinstance(user_val, str) and user_val.strip() else None
                # Accept TRUE/FALSE aliases for true_false
                if q_type == "true_false" and selected_ans in ("TRUE", "FALSE"):
                    selected_ans = "A" if selected_ans == "TRUE" else "B"
                selected_str = selected_ans

                if not selected_ans:
                    blank_count += 1
                elif selected_ans == correct_ans:
                    is_correct = 1
                    awarded_marks = q_marks
                    score += awarded_marks
                    correct_count += 1
                else:
                    awarded_marks = -q_neg if q_neg > 0 else 0.0
                    score += awarded_marks
                    incorrect_count += 1

            elif q_type == "multiple_answer":
                correct_set = set(str(x).strip().upper() for x in _parse_json_or_list(q["accepted_answers"] or q["correct_answer"]))
                selected_list = [str(x).strip().upper() for x in _parse_json_or_list(user_val)]
                selected_set = set(x for x in selected_list if x in ("A", "B", "C", "D"))
                selected_str = ",".join(sorted(selected_set)) if selected_set else None
                resp_json = json.dumps(sorted(selected_set))

                if not selected_set:
                    blank_count += 1
                elif selected_set == correct_set:
                    is_correct = 1
                    awarded_marks = q_marks
                    score += awarded_marks
                    correct_count += 1
                elif use_partial and correct_set:
                    hits = len(selected_set & correct_set)
                    misses = len(selected_set - correct_set)
                    net_ratio = max(0.0, (hits - misses) / float(len(correct_set)))
                    awarded_marks = round(net_ratio * q_marks, 2)
                    if awarded_marks > 0:
                        score += awarded_marks
                        is_correct = 1 if awarded_marks == q_marks else 0
                    else:
                        if q_neg > 0:
                            awarded_marks = -q_neg
                            score += awarded_marks
                        incorrect_count += 1
                else:
                    awarded_marks = -q_neg if q_neg > 0 else 0.0
                    score += awarded_marks
                    incorrect_count += 1

            elif q_type == "short_answer":
                text_ans = str(user_val).strip() if user_val is not None else ""
                desc_str = text_ans
                selected_str = text_ans[:200] if text_ans else None
                accepted_list = _parse_json_or_list(q["accepted_answers"])

                if not accepted_list:
                    # Manual rubric evaluation required
                    needs_manual = True
                    if not text_ans:
                        blank_count += 1
                else:
                    if not text_ans:
                        blank_count += 1
                    else:
                        norm_user = text_ans if case_sens else text_ans.lower()
                        matched = any(
                            norm_user == (str(acc).strip() if case_sens else str(acc).strip().lower())
                            for acc in accepted_list
                        )
                        if matched:
                            is_correct = 1
                            awarded_marks = q_marks
                            score += awarded_marks
                            correct_count += 1
                        else:
                            awarded_marks = -q_neg if q_neg > 0 else 0.0
                            score += awarded_marks
                            incorrect_count += 1

            elif q_type == "fill_blank":
                expected_blanks = _parse_json_or_list(q["accepted_answers"] or q["correct_answer"])
                if isinstance(user_val, list):
                    submitted_blanks = [str(x).strip() for x in user_val]
                elif isinstance(user_val, str) and user_val.strip().startswith("["):
                    submitted_blanks = [str(x).strip() for x in _parse_json_or_list(user_val)]
                elif isinstance(user_val, str):
                    submitted_blanks = [x.strip() for x in user_val.split("|")] if "|" in user_val else [user_val.strip()]
                else:
                    submitted_blanks = []

                resp_json = json.dumps(submitted_blanks)
                selected_str = " | ".join(submitted_blanks) if any(submitted_blanks) else None

                if not any(submitted_blanks):
                    blank_count += 1
                elif expected_blanks:
                    matched_blanks = 0
                    for idx, exp_spec in enumerate(expected_blanks):
                        sub_val = submitted_blanks[idx] if idx < len(submitted_blanks) else ""
                        # Alternatives for a single blank may be comma-separated
                        alts = [a.strip() for a in str(exp_spec).split(",") if a.strip()]
                        norm_sub = sub_val if case_sens else sub_val.lower()
                        if any(norm_sub == (a if case_sens else a.lower()) for a in alts):
                            matched_blanks += 1

                    if matched_blanks == len(expected_blanks):
                        is_correct = 1
                        awarded_marks = q_marks
                        score += awarded_marks
                        correct_count += 1
                    elif use_partial and matched_blanks > 0:
                        awarded_marks = round((matched_blanks / float(len(expected_blanks))) * q_marks, 2)
                        score += awarded_marks
                    else:
                        awarded_marks = -q_neg if q_neg > 0 else 0.0
                        score += awarded_marks
                        incorrect_count += 1

            elif q_type == "matching":
                pairs = []
                if q["matching_pairs_json"]:
                    try:
                        pairs = json.loads(q["matching_pairs_json"])
                    except Exception:
                        pairs = []

                sub_map = {}
                if isinstance(user_val, dict):
                    sub_map = {str(k).strip(): str(v).strip() for k, v in user_val.items()}
                elif isinstance(user_val, str) and user_val.strip().startswith("{"):
                    try:
                        loaded = json.loads(user_val)
                        sub_map = {str(k).strip(): str(v).strip() for k, v in loaded.items()}
                    except Exception:
                        sub_map = {}

                resp_json = json.dumps(sub_map)
                selected_str = f"{len(sub_map)} matched" if any(sub_map.values()) else None

                if not any(sub_map.values()):
                    blank_count += 1
                elif pairs:
                    matched_pairs = 0
                    for idx, p in enumerate(pairs):
                        left_key = str(p["left"]).strip()
                        expected_right = str(p["right"]).strip().lower()
                        chosen = (sub_map.get(str(idx)) or sub_map.get(left_key) or "").strip().lower()
                        if chosen and chosen == expected_right:
                            matched_pairs += 1

                    if matched_pairs == len(pairs):
                        is_correct = 1
                        awarded_marks = q_marks
                        score += awarded_marks
                        correct_count += 1
                    elif use_partial and matched_pairs > 0:
                        awarded_marks = round((matched_pairs / float(len(pairs))) * q_marks, 2)
                        score += awarded_marks
                    else:
                        awarded_marks = -q_neg if q_neg > 0 else 0.0
                        score += awarded_marks
                        incorrect_count += 1

            elif q_type == "descriptive":
                needs_manual = True
                desc_str = str(user_val).strip() if user_val is not None else ""
                if not desc_str:
                    blank_count += 1

            elif q_type == "file_upload":
                needs_manual = True
                file_info = uploaded_files.get(q_id) or uploaded_files.get(str(q_id))
                if file_info:
                    up_path = file_info.get("path")
                    up_name = file_info.get("name")
                    selected_str = up_name
                else:
                    blank_count += 1

            answer_records.append((
                attempt_id, q_id, selected_str, desc_str, is_correct,
                awarded_marks, q_marks, resp_json, up_path, up_name
            ))

        score = _clean_score(score)
        denom = total_max_marks if total_max_marks > 0 else float(total_questions)
        percentage = round((max(0.0, float(score)) / denom) * 100.0, 2) if denom > 0 else 0.0
        passed = 1 if (not needs_manual and percentage >= passing_marks) else 0

        # Calculate time taken
        duration_seconds = 0
        if attempt["started_at"]:
            try:
                start_dt = datetime.strptime(str(attempt["started_at"]).split(".")[0], "%Y-%m-%d %H:%M:%S")
                now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
                duration_seconds = max(0, int((now_utc - start_dt).total_seconds()))
            except Exception:
                duration_seconds = 0

        final_status = "timed_out" if is_timeout else "completed"

        # 4. Atomic Database Writes
        cursor.execute("DELETE FROM answers WHERE attempt_id = ?", (attempt_id,))

        cursor.executemany("""
            INSERT INTO answers (
                attempt_id, question_id, selected_answer, descriptive_answer,
                is_correct, awarded_marks, max_marks, response_json,
                uploaded_file_path, uploaded_file_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, answer_records)

        latency_ms = round((time.perf_counter() - start_time) * 1000.0, 2)

        cursor.execute("""
            UPDATE quiz_attempts
            SET score = ?,
                max_marks = ?,
                total_questions = ?,
                percentage = ?,
                status = ?,
                submitted_at = CURRENT_TIMESTAMP,
                duration_taken_seconds = ?,
                submission_latency_ms = ?,
                needs_manual_evaluation = ?,
                passed = ?
            WHERE id = ?
        """, (
            score, denom, total_questions, percentage, final_status,
            duration_seconds, latency_ms, 1 if needs_manual else 0, passed, attempt_id
        ))

        cursor.execute("""
            INSERT INTO quality_metrics (metric_name, metric_value, target_value, unit, status, notes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            "Live Submission Latency",
            latency_ms,
            300.0,
            "ms",
            "PASS" if latency_ms <= 300.0 else "EXCEEDED",
            f"Attempt #{attempt_id} ({total_questions} questions) graded in {latency_ms}ms"
        ))

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    # Post-commit certificate issuance (non-blocking if ineligible)
    certificate = issue_certificate_if_eligible(attempt_id, db_path=db_path)

    # Optional integrations run only after the grading transaction commits, so
    # an unreachable LMS cannot roll back a student's submitted attempt.
    try:
        from routes.api import dispatch_webhook_event

        event_payload = {
            "attempt_id": attempt_id,
            "quiz_id": quiz_id,
            "status": final_status,
            "score": score,
            "max_marks": denom,
            "percentage": percentage,
            "needs_manual_evaluation": needs_manual,
        }
        college_id = attempt["college_id"] or 1
        dispatch_webhook_event(college_id, "attempt.submitted", event_payload, db_path=db_path)
        if certificate:
            dispatch_webhook_event(
                college_id,
                "certificate.issued",
                {"attempt_id": attempt_id, "certificate_code": certificate["certificate_code"]},
                db_path=db_path
            )
    except Exception:
        # The delivery helper records its own failures. Grading remains
        # available even if optional integration configuration is malformed.
        pass

    return {
        "attempt_id": attempt_id,
        "score": score,
        "max_marks": denom,
        "total_questions": total_questions,
        "percentage": percentage,
        "latency_ms": latency_ms,
        "duration_seconds": duration_seconds,
        "correct_count": correct_count,
        "incorrect_count": incorrect_count,
        "blank_count": blank_count,
        "status": final_status,
        "needs_manual_evaluation": needs_manual,
        "passed": bool(passed),
        "certificate_code": certificate["certificate_code"] if certificate else None,
        "is_duplicate": False
    }
