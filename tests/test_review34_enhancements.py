"""Regression tests for the College Review 3/4 completion work."""

import pytest

from database import get_db_connection
from services.analytics_service import get_admin_academic_analytics, get_student_performance_analytics
from services.quality_service import create_issue, create_risk, get_issue_history, get_risk, reassess_risk, update_issue_status
from services.teacher_service import get_class_analytics


def _login(client, username, password):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=True)


def _academic_fixture(db_path, attempts=10):
    """Add one isolated subject/class result set without changing default fixtures."""
    conn = get_db_connection(db_path)
    department_id = conn.execute("INSERT INTO departments (college_id, name, code) VALUES (1, 'Review Engineering', 'REV')").lastrowid
    course_id = conn.execute("INSERT INTO courses (college_id, department_id, name, code) VALUES (1, ?, 'Review Course', 'REV101')", (department_id,)).lastrowid
    class_id = conn.execute("INSERT INTO classes (college_id, course_id, name, section) VALUES (1, ?, 'Review Class', 'A')", (course_id,)).lastrowid
    quiz_id = conn.execute("""
        INSERT INTO quizzes (title, description, duration, is_published, college_id, created_by, class_id, subject, passing_marks, results_published)
        VALUES ('Review Analytics Exam', 'isolated analytics fixture', 30, 1, 1, 3, ?, 'Review Subject', 40, 1)
    """, (class_id,)).lastrowid
    question_id = conn.execute("""
        INSERT INTO questions (quiz_id, question, option_a, option_b, option_c, option_d, correct_answer, marks, topic)
        VALUES (?, 'Review question', 'A', 'B', 'C', 'D', 'A', 1, 'Review Topic')
    """, (quiz_id,)).lastrowid
    for index in range(attempts):
        percentage = 90.0 if index >= attempts // 2 else 20.0
        attempt_id = conn.execute("""
            INSERT INTO quiz_attempts (user_id, quiz_id, score, total_questions, percentage, status, submitted_at,
                                       duration_taken_seconds, college_id, max_marks, passed)
            VALUES (2, ?, ?, 1, ?, 'completed', '2026-12-01 10:00:00', 600, 1, 1, ?)
        """, (quiz_id, int(percentage / 100), percentage, int(percentage >= 40))).lastrowid
        # High-scoring records answer correctly; low-scoring records do not.
        conn.execute("""
            INSERT INTO answers (attempt_id, question_id, selected_answer, is_correct, awarded_marks, max_marks)
            VALUES (?, ?, ?, ?, ?, 1)
        """, (attempt_id, question_id, 'A' if percentage >= 40 else 'B', int(percentage >= 40), int(percentage >= 40)))
    conn.commit()
    conn.close()
    return {"department_id": department_id, "class_id": class_id, "quiz_id": quiz_id}


def test_admin_filters_apply_to_analytics_reports_and_exports(client, temp_db):
    fixture = _academic_fixture(temp_db)
    _login(client, "admin", "admin123")
    query = f"subject=Review+Subject&class_id={fixture['class_id']}&start_date=2026-12-01&end_date=2026-12-01"
    analytics = client.get(f"/admin/analytics?{query}")
    assert analytics.status_code == 200
    assert b"Review Analytics Exam" in analytics.data
    assert b"Finalized attempts" in analytics.data
    reports = client.get(f"/admin/reports?{query}")
    assert reports.status_code == 200
    assert b"10 matching records" in reports.data
    export = client.get(f"/admin/reports/export/csv?{query}")
    assert export.status_code == 200
    assert export.data.count(b"Review Analytics Exam") == 10


def test_admin_filter_validation_rejects_reversed_dates(temp_db):
    with pytest.raises(ValueError, match="Start date"):
        get_admin_academic_analytics(1, {"start_date": "2026-12-10", "end_date": "2026-12-01"}, temp_db)


def test_teacher_question_diagnostics_and_student_trends_use_real_rows(temp_db):
    fixture = _academic_fixture(temp_db)
    teacher = get_class_analytics(3, 1, class_id=fixture["class_id"], db_path=temp_db)
    diagnostic = teacher["question_diagnostics"][0]
    assert diagnostic["answered_count"] == 10
    assert diagnostic["unanswered_count"] == 0
    assert diagnostic["discrimination_index"] == 1.0
    assert teacher["timing"]["average_completion_seconds"] == 600.0

    student = get_student_performance_analytics(2, 1, temp_db)
    assert student["summary"]["attempts"] >= 10
    assert any(row["label"] == "Review Subject" for row in student["subjects"])
    assert any(row["label"] == "Review Topic" for row in student["weak_topics"])


def test_risk_reassessment_requires_action_and_verification_and_preserves_history(temp_db):
    create_risk({
        "risk_code": "RISK-REASSESS", "module": "Reporting", "process": "Export",
        "potential_failure": "An export is incomplete", "severity": "8", "occurrence": "5", "detection": "5",
    }, temp_db)
    conn = get_db_connection(temp_db)
    risk_id = conn.execute("SELECT id FROM quality_risks WHERE risk_code = 'RISK-REASSESS'").fetchone()["id"]
    conn.close()
    try:
        reassess_risk(risk_id, {"severity": "4", "occurrence": "2", "detection": "3"}, db_path=temp_db)
        assert False, "A reassessment without evidence must be rejected"
    except ValueError as exc:
        assert "corrective action" in str(exc).lower()
    reassess_risk(risk_id, {
        "severity": "4", "occurrence": "2", "detection": "3", "status": "Mitigating",
        "corrective_action": "Add export comparison test", "evidence_notes": "Test case RPT-01",
        "verification_notes": "Administrator verified the generated files.",
    }, reviewed_by="admin", db_path=temp_db)
    risk, history = get_risk(risk_id, temp_db)
    assert risk["priority_score"] == 200
    assert risk["residual_priority_score"] == 24
    assert len(history) == 1
    assert history[0]["verification_notes"].startswith("Administrator")


def test_issue_status_updates_are_retained_in_history(temp_db):
    issue_id = create_issue({
        "defect_code": "ISS-HISTORY", "category": "Reporting", "title": "Review issue",
        "severity": "Medium", "occurrence_count": "1", "changed_by": "admin",
    }, temp_db)
    update_issue_status(issue_id, "Verified", "Export test passed", changed_by="admin", db_path=temp_db)
    issue, history = get_issue_history(issue_id, temp_db)
    assert issue["status"] == "Verified"
    assert [entry["status"] for entry in history] == ["Verified", "Open"]


def test_admin_quality_detail_routes_render_persisted_history(client, temp_db):
    create_risk({
        "risk_code": "RISK-DETAIL", "module": "Quality", "process": "Review",
        "potential_failure": "History is not visible", "severity": "5", "occurrence": "2", "detection": "4",
    }, temp_db)
    issue_id = create_issue({
        "defect_code": "ISS-DETAIL", "category": "Quality", "title": "History detail",
        "severity": "Low", "occurrence_count": "1",
    }, temp_db)
    conn = get_db_connection(temp_db)
    risk_id = conn.execute("SELECT id FROM quality_risks WHERE risk_code = 'RISK-DETAIL'").fetchone()["id"]
    conn.close()
    _login(client, "admin", "admin123")
    risk_page = client.get(f"/admin/quality/risk-register/{risk_id}")
    issue_page = client.get(f"/admin/quality/issues/{issue_id}")
    assert risk_page.status_code == 200
    assert b"Record verified reassessment" in risk_page.data
    assert issue_page.status_code == 200
    assert b"Issue history" in issue_page.data
