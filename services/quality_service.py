"""Admin-only quality and reliability business rules."""

from database import get_db_connection


ISSUE_STATUSES = ("Open", "Under Review", "In Progress", "Resolved", "Verified", "Closed")
RISK_STATUSES = ("Proposed", "Open", "Mitigating", "Accepted", "Closed")
IMPROVEMENT_STAGES = ("Plan", "Do", "Check", "Act")


def _clean_score(value, label):
    try:
        score = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a whole number from 1 to 10.")
    if not 1 <= score <= 10:
        raise ValueError(f"{label} must be between 1 and 10.")
    return score


def get_quality_summary(db_path=None):
    """Returns measured internal indicators, with ``None`` for unavailable data."""
    conn = get_db_connection(db_path)
    attempts = conn.execute("""
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed,
               SUM(CASE WHEN status IN ('completed', 'timed_out') THEN 1 ELSE 0 END) AS finalized,
               AVG(CASE WHEN submission_latency_ms > 0 THEN submission_latency_ms END) AS avg_latency,
               MAX(CASE WHEN submission_latency_ms > 0 THEN submission_latency_ms END) AS max_latency
        FROM quiz_attempts
    """).fetchone()
    issues = conn.execute("""
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN status NOT IN ('Resolved', 'Verified', 'Closed') THEN 1 ELSE 0 END) AS unresolved,
               SUM(CASE WHEN severity IN ('Critical', 'High') THEN 1 ELSE 0 END) AS high_priority
        FROM defect_logs
        WHERE record_origin = 'observed'
    """).fetchone()
    risks = conn.execute("""
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN severity * occurrence * detection >= 200 OR severity >= 9 THEN 1 ELSE 0 END) AS elevated
        FROM quality_risks
        WHERE status NOT IN ('Closed')
    """).fetchone()
    distribution = conn.execute("""
        SELECT category, SUM(occurrence_count) AS count
        FROM defect_logs
        WHERE record_origin = 'observed'
        GROUP BY category
        ORDER BY count DESC, category ASC
    """).fetchall()
    feedback = conn.execute("""
        SELECT COUNT(*) AS total, AVG(rating) AS average_rating
        FROM exam_feedback
    """).fetchone()
    resolution = conn.execute("""
        SELECT COUNT(*) AS resolved,
               AVG((julianday(resolved_at) - julianday(created_at)) * 24.0) AS average_resolution_hours
        FROM defect_logs
        WHERE record_origin = 'observed' AND status IN ('Resolved', 'Verified', 'Closed')
          AND resolved_at IS NOT NULL
    """).fetchone()
    conn.close()

    total_attempts = attempts["total"] or 0
    finalized = attempts["finalized"] or 0
    completed = attempts["completed"] or 0
    return {
        "attempts": total_attempts,
        "completion_rate": round((completed / finalized) * 100, 1) if finalized else None,
        "submission_success_rate": round((completed / total_attempts) * 100, 1) if total_attempts else None,
        "average_latency_ms": round(float(attempts["avg_latency"]), 1) if attempts["avg_latency"] is not None else None,
        "max_latency_ms": round(float(attempts["max_latency"]), 1) if attempts["max_latency"] is not None else None,
        "unresolved_issues": issues["unresolved"] or 0,
        "high_priority_issues": issues["high_priority"] or 0,
        "open_risks": risks["total"] or 0,
        "elevated_risks": risks["elevated"] or 0,
        "issue_distribution": distribution,
        "feedback_count": feedback["total"] or 0,
        "average_feedback_rating": round(float(feedback["average_rating"]), 1) if feedback["average_rating"] is not None else None,
        "resolved_issues": resolution["resolved"] or 0,
        "average_resolution_hours": round(float(resolution["average_resolution_hours"]), 1) if resolution["average_resolution_hours"] is not None else None,
        # The application has no independently verified grading-error,
        # duplicate-incident, or report-success telemetry.  Return None so
        # callers present those measures honestly rather than estimating them.
        "grading_error_rate": None,
        "duplicate_record_incidents": None,
        "report_generation_success_rate": None,
    }


def list_issues(category=None, status=None, db_path=None):
    conn = get_db_connection(db_path)
    clauses = ["record_origin = 'observed'"]
    params = []
    if category:
        clauses.append("category = ?")
        params.append(category)
    if status:
        clauses.append("status = ?")
        params.append(status)
    rows = conn.execute(
        "SELECT * FROM defect_logs WHERE " + " AND ".join(clauses) + " ORDER BY id DESC",
        params,
    ).fetchall()
    categories = conn.execute("""
        SELECT DISTINCT category FROM defect_logs
        WHERE record_origin = 'observed' ORDER BY category
    """).fetchall()
    conn.close()
    return rows, [row["category"] for row in categories]


def create_issue(payload, db_path=None):
    required = {key: (payload.get(key) or "").strip() for key in ("defect_code", "category", "title")}
    if not all(required.values()):
        raise ValueError("Issue ID, category, and title are required.")
    status = payload.get("status", "Open")
    if status not in ISSUE_STATUSES:
        raise ValueError("Select a valid issue status.")
    try:
        occurrence_count = max(1, int(payload.get("occurrence_count", 1)))
    except (TypeError, ValueError):
        raise ValueError("Occurrence count must be a positive whole number.")
    severity = payload.get("severity", "Medium")
    if severity not in ("Low", "Medium", "High", "Critical"):
        raise ValueError("Select a valid severity.")
    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute("""
            INSERT INTO defect_logs (
                defect_code, category, title, description, severity, occurrence_count,
                status, root_cause, corrective_action, preventive_action, assigned_to, record_origin
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'observed')
        """, (
            required["defect_code"], required["category"], required["title"],
            (payload.get("description") or "").strip(), severity, occurrence_count, status,
            (payload.get("root_cause") or "").strip(), (payload.get("corrective_action") or "").strip(),
            (payload.get("preventive_action") or "").strip(), (payload.get("assigned_to") or "").strip(),
        ))
        conn.execute("""
            INSERT INTO quality_issue_history (issue_id, status, action_note, changed_by)
            VALUES (?, ?, ?, ?)
        """, (cursor.lastrowid, status, "Issue recorded", (payload.get("changed_by") or "").strip() or None))
        conn.commit()
        return cursor.lastrowid
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_issue_status(issue_id, status, action_note="", changed_by=None, db_path=None):
    if status not in ISSUE_STATUSES:
        raise ValueError("Select a valid issue status.")
    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute("""
            UPDATE defect_logs
            SET status = ?, corrective_action = COALESCE(NULLIF(?, ''), corrective_action),
                resolved_at = CASE WHEN ? IN ('Resolved', 'Verified', 'Closed') THEN CURRENT_TIMESTAMP ELSE resolved_at END
            WHERE id = ? AND record_origin = 'observed'
        """, (status, action_note.strip(), status, issue_id))
        if cursor.rowcount != 1:
            raise ValueError("Issue not found.")
        conn.execute("""
            INSERT INTO quality_issue_history (issue_id, status, action_note, changed_by)
            VALUES (?, ?, ?, ?)
        """, (issue_id, status, action_note.strip() or None, (changed_by or "").strip() or None))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_issue_history(issue_id, db_path=None):
    """Return an observed issue and its recorded status-change history."""
    conn = get_db_connection(db_path)
    issue = conn.execute(
        "SELECT * FROM defect_logs WHERE id = ? AND record_origin = 'observed'", (issue_id,)
    ).fetchone()
    history = conn.execute("""
        SELECT * FROM quality_issue_history WHERE issue_id = ?
        ORDER BY created_at DESC, id DESC
    """, (issue_id,)).fetchall()
    conn.close()
    if not issue:
        raise ValueError("Issue not found.")
    return dict(issue), [dict(row) for row in history]


def list_risks(status=None, module=None, min_priority=None, db_path=None):
    """Return filtered risk records with their current, evidence-backed RPN."""
    if min_priority not in (None, ""):
        try:
            min_priority = int(min_priority)
        except (TypeError, ValueError):
            raise ValueError("Minimum Risk Priority Score must be a whole number.")
        if min_priority < 1 or min_priority > 1000:
            raise ValueError("Minimum Risk Priority Score must be between 1 and 1000.")
    conn = get_db_connection(db_path)
    clauses = []
    params = []
    if status:
        if status not in RISK_STATUSES:
            raise ValueError("Select a valid risk status.")
        clauses.append("status = ?")
        params.append(status)
    if module:
        clauses.append("module = ?")
        params.append(module)
    if min_priority:
        clauses.append("severity * occurrence * detection >= ?")
        params.append(min_priority)
    sql = """
        SELECT *, severity * occurrence * detection AS priority_score,
               CASE WHEN residual_severity IS NOT NULL AND residual_occurrence IS NOT NULL AND residual_detection IS NOT NULL
                    THEN residual_severity * residual_occurrence * residual_detection END AS residual_priority_score,
               (SELECT COUNT(*) FROM risk_reassessments rr WHERE rr.risk_id = quality_risks.id) AS reassessment_count
        FROM quality_risks
    """
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY priority_score DESC, severity DESC, id ASC"
    rows = conn.execute(sql, params).fetchall()
    modules = conn.execute("SELECT DISTINCT module FROM quality_risks WHERE TRIM(module) <> '' ORDER BY module").fetchall()
    conn.close()
    return [dict(row) for row in rows], [row["module"] for row in modules]


def get_risk(risk_id, db_path=None):
    """Return one risk and its immutable reassessment history for Admin review."""
    conn = get_db_connection(db_path)
    risk = conn.execute("""
        SELECT *, severity * occurrence * detection AS priority_score,
               CASE WHEN residual_severity IS NOT NULL AND residual_occurrence IS NOT NULL AND residual_detection IS NOT NULL
                    THEN residual_severity * residual_occurrence * residual_detection END AS residual_priority_score
        FROM quality_risks WHERE id = ?
    """, (risk_id,)).fetchone()
    history = conn.execute("""
        SELECT *, severity * occurrence * detection AS priority_score
        FROM risk_reassessments WHERE risk_id = ? ORDER BY created_at DESC, id DESC
    """, (risk_id,)).fetchall()
    conn.close()
    if not risk:
        raise ValueError("Risk record not found.")
    return dict(risk), [dict(row) for row in history]


def reassess_risk(risk_id, payload, reviewed_by=None, db_path=None):
    """Record a verified residual RPN; reduced scores are never inferred."""
    scores = [_clean_score(payload.get(name), label) for name, label in (
        ("severity", "Revised severity"), ("occurrence", "Revised occurrence"),
        ("detection", "Revised detection"),
    )]
    corrective_action = (payload.get("corrective_action") or "").strip()
    verification_notes = (payload.get("verification_notes") or "").strip()
    evidence_notes = (payload.get("evidence_notes") or "").strip()
    status = (payload.get("status") or "Mitigating").strip()
    if not corrective_action:
        raise ValueError("Document the corrective action before recording a revised Risk Priority Score.")
    if not verification_notes:
        raise ValueError("Document verification notes before recording a revised Risk Priority Score.")
    if status not in RISK_STATUSES:
        raise ValueError("Select a valid risk status.")
    conn = get_db_connection(db_path)
    try:
        risk = conn.execute("SELECT id FROM quality_risks WHERE id = ?", (risk_id,)).fetchone()
        if not risk:
            raise ValueError("Risk record not found.")
        conn.execute("""
            INSERT INTO risk_reassessments (
                risk_id, severity, occurrence, detection, corrective_action,
                evidence_notes, verification_notes, reviewed_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (*[risk_id, *scores], corrective_action, evidence_notes or None, verification_notes,
              (reviewed_by or "").strip() or None))
        conn.execute("""
            UPDATE quality_risks
            SET residual_severity = ?, residual_occurrence = ?, residual_detection = ?,
                recommended_action = ?, status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (*scores, corrective_action, status, risk_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_risk(payload, db_path=None):
    required = {key: (payload.get(key) or "").strip() for key in ("risk_code", "module", "process", "potential_failure")}
    if not all(required.values()):
        raise ValueError("Risk ID, module, process, and potential failure are required.")
    status = payload.get("status", "Open")
    if status not in RISK_STATUSES:
        raise ValueError("Select a valid risk status.")
    scores = [_clean_score(payload.get(name), label) for name, label in (
        ("severity", "Severity"), ("occurrence", "Occurrence"), ("detection", "Detection"),
    )]
    conn = get_db_connection(db_path)
    try:
        conn.execute("""
            INSERT INTO quality_risks (
                risk_code, module, process, potential_failure, potential_effect, potential_cause,
                existing_controls, severity, occurrence, detection, responsible_person,
                recommended_action, target_date, status, review_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            required["risk_code"], required["module"], required["process"], required["potential_failure"],
            (payload.get("potential_effect") or "").strip(), (payload.get("potential_cause") or "").strip(),
            (payload.get("existing_controls") or "").strip(), *scores,
            (payload.get("responsible_person") or "").strip(), (payload.get("recommended_action") or "").strip(),
            (payload.get("target_date") or "").strip() or None, status,
            (payload.get("review_date") or "").strip() or None,
        ))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def list_improvements(db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute("SELECT * FROM continuous_improvements ORDER BY review_date IS NULL, review_date, id DESC").fetchall()
    conn.close()
    return rows


def create_improvement(payload, db_path=None):
    title = (payload.get("title") or "").strip()
    problem = (payload.get("identified_problem") or "").strip()
    stage = payload.get("stage", "Plan")
    if not title or not problem:
        raise ValueError("Title and identified problem are required.")
    if stage not in IMPROVEMENT_STAGES:
        raise ValueError("Select a valid improvement stage.")
    conn = get_db_connection(db_path)
    try:
        conn.execute("""
            INSERT INTO continuous_improvements (
                title, identified_problem, related_module, baseline_measurement, objective,
                planned_action, responsible_person, stage, implementation_status,
                verification_method, measured_outcome, follow_up_action, review_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            title, problem, (payload.get("related_module") or "").strip(),
            (payload.get("baseline_measurement") or "").strip(), (payload.get("objective") or "").strip(),
            (payload.get("planned_action") or "").strip(), (payload.get("responsible_person") or "").strip(),
            stage, (payload.get("implementation_status") or "Open").strip(),
            (payload.get("verification_method") or "").strip(), (payload.get("measured_outcome") or "").strip(),
            (payload.get("follow_up_action") or "").strip(), (payload.get("review_date") or "").strip() or None,
        ))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def list_stakeholders(college_id, db_path=None):
    """Returns internal stakeholder records for the active administrator scope."""
    conn = get_db_connection(db_path)
    rows = conn.execute(
        "SELECT * FROM quality_stakeholders WHERE college_id = ? ORDER BY stakeholder_group, name",
        (college_id,),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def create_stakeholder(college_id, payload, db_path=None):
    name = (payload.get("name") or "").strip()
    group = (payload.get("stakeholder_group") or "").strip()
    needs = (payload.get("needs") or "").strip()
    influence = (payload.get("influence") or "Medium").strip()
    if not name or not group or not needs:
        raise ValueError("Name, group, and needs are required.")
    if len(name) > 160 or len(group) > 120 or len(needs) > 2000:
        raise ValueError("Stakeholder fields are too long.")
    if influence not in ("Low", "Medium", "High"):
        raise ValueError("Select a valid influence level.")
    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute(
            """INSERT INTO quality_stakeholders
               (college_id, name, stakeholder_group, needs, influence, engagement_plan)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (college_id, name, group, needs, influence, (payload.get("engagement_plan") or "").strip()),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def list_requirements(college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT qr.*, qs.name AS stakeholder_name, qs.stakeholder_group
           FROM quality_requirements qr
           LEFT JOIN quality_stakeholders qs ON qs.id = qr.stakeholder_id
           WHERE qr.college_id = ?
           ORDER BY qr.priority DESC, qr.requirement_code""",
        (college_id,),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def create_requirement(college_id, payload, db_path=None):
    code = (payload.get("requirement_code") or "").strip().upper()
    text = (payload.get("requirement_text") or "").strip()
    response = (payload.get("technical_response") or "").strip()
    status = (payload.get("status") or "Planned").strip()
    stakeholder_id = payload.get("stakeholder_id")
    if not code or not text:
        raise ValueError("Requirement ID and requirement are required.")
    if len(code) > 40 or len(text) > 2000 or len(response) > 2000:
        raise ValueError("Requirement fields are too long.")
    try:
        priority = int(payload.get("priority", 3))
    except (TypeError, ValueError):
        raise ValueError("Priority must be a number from 1 to 5.")
    if priority not in range(1, 6):
        raise ValueError("Priority must be a number from 1 to 5.")
    if status not in ("Planned", "In progress", "Implemented", "Verified"):
        raise ValueError("Select a valid requirement status.")
    conn = get_db_connection(db_path)
    try:
        stakeholder = None
        if stakeholder_id:
            try:
                stakeholder_id = int(stakeholder_id)
            except (TypeError, ValueError):
                raise ValueError("Select a valid stakeholder.")
            stakeholder = conn.execute(
                "SELECT id FROM quality_stakeholders WHERE id = ? AND college_id = ?",
                (stakeholder_id, college_id),
            ).fetchone()
            if not stakeholder:
                raise ValueError("Selected stakeholder is not available.")
        cursor = conn.execute(
            """INSERT INTO quality_requirements
               (college_id, stakeholder_id, requirement_code, requirement_text, priority, technical_response, status)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (college_id, stakeholder_id if stakeholder else None, code, text, priority, response, status),
        )
        conn.commit()
        return cursor.lastrowid
    except Exception as exc:
        if "UNIQUE" in str(exc).upper():
            raise ValueError("A requirement with this ID already exists.")
        raise
    finally:
        conn.close()


def get_issue_distribution(db_path=None):
    """Calculates a Pareto-style issue distribution from observed issue data."""
    conn = get_db_connection(db_path)
    rows = conn.execute(
        """SELECT category, SUM(occurrence_count) AS occurrence_count
           FROM defect_logs WHERE record_origin = 'observed'
           GROUP BY category ORDER BY occurrence_count DESC, category"""
    ).fetchall()
    conn.close()
    total = sum(int(row["occurrence_count"] or 0) for row in rows)
    running = 0
    result = []
    for row in rows:
        count = int(row["occurrence_count"] or 0)
        percentage = round((count / total) * 100, 1) if total else 0.0
        running += percentage
        result.append({
            "category": row["category"], "occurrence_count": count,
            "percentage": percentage, "cumulative_percentage": round(min(running, 100.0), 1),
        })
    return {"total": total, "rows": result}
