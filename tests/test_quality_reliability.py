"""Admin-only Quality & Reliability architecture and workflow tests."""

from database import get_db_connection


def _login(client, username, password):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=True)


def test_legacy_super_admin_role_is_normalized_without_deleting_the_account(temp_db):
    conn = get_db_connection(temp_db)
    conn.execute("UPDATE users SET role = 'super_admin', college_id = NULL WHERE id = 1")
    conn.commit()
    conn.close()

    from database import init_database
    init_database(temp_db)

    conn = get_db_connection(temp_db)
    row = conn.execute("SELECT id, role, college_id FROM users WHERE id = 1").fetchone()
    conn.close()
    assert row["id"] == 1
    assert row["role"] == "admin"
    assert row["college_id"] == 1


def test_admin_quality_records_are_persisted_and_student_access_is_denied(client, temp_db):
    _login(client, "admin", "admin123")

    issue = client.post("/admin/quality/issues/new", data={
        "defect_code": "ISS-001", "category": "Submission", "title": "Retry confirmation missing",
        "description": "Support log reference only", "severity": "High", "occurrence_count": "2",
        "root_cause": "Review pending", "corrective_action": "Add confirmation", "preventive_action": "Regression test",
        "assigned_to": "Administrator",
    }, follow_redirects=True)
    assert issue.status_code == 200
    assert b"Issue recorded for review" in issue.data

    risk = client.post("/admin/quality/risk-register/new", data={
        "risk_code": "RISK-TEST", "module": "Submission", "process": "Finalize",
        "potential_failure": "Final request times out", "severity": "8", "occurrence": "3", "detection": "5",
        "status": "Open",
    }, follow_redirects=True)
    assert risk.status_code == 200
    assert b"Risk recorded" in risk.data
    assert b">120<" in risk.data

    improvement = client.post("/admin/quality/continuous-improvement", data={
        "title": "Retry feedback", "identified_problem": "Students need clear retry feedback",
        "related_module": "Submission", "stage": "Plan", "implementation_status": "Open",
    }, follow_redirects=True)
    assert improvement.status_code == 200
    assert b"Continuous improvement record created" in improvement.data

    conn = get_db_connection(temp_db)
    issue_row = conn.execute("SELECT record_origin FROM defect_logs WHERE defect_code = 'ISS-001'").fetchone()
    risk_row = conn.execute("SELECT severity * occurrence * detection AS score FROM quality_risks WHERE risk_code = 'RISK-TEST'").fetchone()
    improvement_row = conn.execute("SELECT title FROM continuous_improvements WHERE title = 'Retry feedback'").fetchone()
    conn.close()
    assert issue_row["record_origin"] == "observed"
    assert risk_row["score"] == 120
    assert improvement_row["title"] == "Retry feedback"

    client.get("/logout")
    _login(client, "student", "student123")
    denied = client.get("/admin/quality/risk-register", follow_redirects=True)
    assert b"Access denied" in denied.data


def test_issue_export_neutralizes_spreadsheet_formulas(client):
    _login(client, "admin", "admin123")
    client.post("/admin/quality/issues/new", data={
        "defect_code": "ISS-CSV", "category": "Reporting", "title": "=SUM(1,1)",
        "severity": "Low", "occurrence_count": "1",
    })
    export = client.get("/admin/quality/issues/export")
    assert export.status_code == 200
    assert b"'=SUM(1,1)" in export.data
