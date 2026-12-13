"""End-to-end coverage for the repaired portal engagement and reporting chains."""

import zipfile
from io import BytesIO

from database import get_db_connection


def _seed_final_attempt(db_path):
    conn = get_db_connection(db_path)
    conn.execute("UPDATE quizzes SET created_by = 3, class_id = 1, subject = 'Algorithms', results_published = 1 WHERE id = 1")
    conn.execute("UPDATE questions SET topic = 'Graph Theory', marks = 1 WHERE id = 1")
    attempt = conn.execute(
        """INSERT INTO quiz_attempts (user_id, quiz_id, score, total_questions, percentage, status, college_id, max_marks, passed)
           VALUES (2, 1, 8, 10, 80, 'completed', 1, 10, 1)"""
    )
    conn.execute(
        "INSERT INTO answers (attempt_id, question_id, is_correct, awarded_marks, max_marks) VALUES (?, 1, 1, 1, 1)",
        (attempt.lastrowid,),
    )
    conn.commit()
    conn.close()
    return attempt.lastrowid


def _login(client, username, password):
    client.post("/login", data={"username": username, "password": password})


def test_feedback_question_issues_notifications_and_outcomes_are_role_scoped(client, temp_db):
    attempt_id = _seed_final_attempt(temp_db)
    _login(client, "student", "student123")

    feedback = client.post("/student/feedback", data={
        "attempt_id": attempt_id, "rating": "4", "comments": "The scheduling instructions were clear.",
    }, follow_redirects=True)
    assert feedback.status_code == 200
    assert b"feedback was saved" in feedback.data

    issue = client.post("/student/question-issues", data={
        "question_id": 1, "details": "Please review the wording for clarity.",
    }, follow_redirects=True)
    assert issue.status_code == 200
    assert b"Question issue submitted" in issue.data

    client.get("/logout")
    _login(client, "teacher", "teacher123")
    feedback_center = client.get("/teacher/feedback")
    assert b"scheduling instructions were clear" in feedback_center.data
    issue_center = client.get("/teacher/question-issues")
    assert b"review the wording" in issue_center.data

    conn = get_db_connection(temp_db)
    feedback_id = conn.execute("SELECT id FROM exam_feedback").fetchone()["id"]
    issue_id = conn.execute("SELECT id FROM question_issues").fetchone()["id"]
    conn.close()
    response = client.post("/teacher/feedback", data={
        "feedback_id": feedback_id, "status": "Responded", "staff_response": "Thank you for the specific note.",
    }, follow_redirects=True)
    assert b"student was notified" in response.data
    resolution = client.post("/teacher/question-issues", data={
        "issue_id": issue_id, "status": "Resolved", "resolution": "Question wording updated for the next delivery.",
    }, follow_redirects=True)
    assert b"Question issue updated" in resolution.data

    outcome = client.post("/teacher/outcomes", data={
        "action": "create", "subject": "Algorithms", "outcome_code": "CO-ALG-1",
        "description": "Apply graph traversal principles.", "target_percentage": "65",
    }, follow_redirects=True)
    assert b"Course outcome created" in outcome.data
    conn = get_db_connection(temp_db)
    outcome_id = conn.execute("SELECT id FROM course_outcomes WHERE outcome_code = 'CO-ALG-1'").fetchone()["id"]
    conn.close()
    mapping = client.post("/teacher/outcomes", data={"action": "map", "question_id": 1, "outcome_id": outcome_id}, follow_redirects=True)
    assert b"Question mapped" in mapping.data
    analytics = client.get("/teacher/analytics")
    assert b"Topic Mastery" in analytics.data
    assert b"Graph Theory" in analytics.data

    client.get("/logout")
    _login(client, "student", "student123")
    notifications = client.get("/portal/notifications")
    assert b"Feedback response available" in notifications.data
    assert b"Question issue updated" in notifications.data
    own_feedback = client.get("/student/feedback")
    assert b"Thank you for the specific note" in own_feedback.data
    search = client.get("/portal/search?q=Algorithms")
    assert search.status_code == 200
    assert b"Algorithms" in search.data


def test_admin_quality_mapping_feedback_and_export_formats(client, temp_db):
    _seed_final_attempt(temp_db)
    _login(client, "admin", "admin123")

    stakeholder = client.post("/admin/quality/stakeholders", data={
        "name": "Examination Office", "stakeholder_group": "Operations",
        "needs": "Reliable and traceable examination records.", "influence": "High",
        "engagement_plan": "Monthly review.",
    }, follow_redirects=True)
    assert b"Stakeholder record created" in stakeholder.data
    conn = get_db_connection(temp_db)
    stakeholder_id = conn.execute("SELECT id FROM quality_stakeholders").fetchone()["id"]
    conn.close()
    requirement = client.post("/admin/quality/requirements-mapping", data={
        "requirement_code": "REQ-TRACE", "stakeholder_id": stakeholder_id,
        "requirement_text": "Record each assessment action.", "priority": "5",
        "technical_response": "Audit log entries.", "status": "Implemented",
    }, follow_redirects=True)
    assert b"Requirement mapping record created" in requirement.data
    assert b"REQ-TRACE" in requirement.data

    csv_export = client.get("/admin/reports/export/csv")
    xlsx_export = client.get("/admin/reports/export/xlsx")
    pdf_export = client.get("/admin/reports/export/pdf")
    assert csv_export.status_code == 200 and b"Attempt ID" in csv_export.data
    assert xlsx_export.status_code == 200 and xlsx_export.data[:2] == b"PK"
    assert pdf_export.status_code == 200 and pdf_export.data.startswith(b"%PDF-")
    with zipfile.ZipFile(BytesIO(xlsx_export.data)) as workbook:
        assert "xl/worksheets/sheet1.xml" in workbook.namelist()
    feedback_analytics = client.get("/admin/feedback")
    assert feedback_analytics.status_code == 200
    service_worker = client.get("/service-worker.js")
    assert service_worker.status_code == 200
    assert service_worker.headers["Service-Worker-Allowed"] == "/"

    client.get("/logout")
    _login(client, "student", "student123")
    denied = client.get("/admin/quality/requirements-mapping", follow_redirects=True)
    assert b"Access denied" in denied.data
