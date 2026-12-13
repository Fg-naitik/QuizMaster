"""Restricted Admin Portal quality and reliability routes."""

from flask import Blueprint, Response, flash, redirect, render_template, request, session, url_for

from routes.auth import admin_required
from services.quality_service import (
    ISSUE_STATUSES, RISK_STATUSES, create_improvement, create_issue, create_requirement,
    create_risk, create_stakeholder, get_issue_distribution, get_quality_summary,
    get_issue_history, get_risk, list_improvements, list_issues, list_requirements,
    list_risks, list_stakeholders, reassess_risk, update_issue_status,
)
from services.quiz_service import log_audit


quality_bp = Blueprint("quality", __name__, url_prefix="/admin/quality")


def _csv_cell(value):
    """Neutralize spreadsheet formulas in administrator-exported issue data."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


@quality_bp.route("/")
@quality_bp.route("/dashboard")
@admin_required
def dashboard():
    """Show only measured internal quality indicators to administrators."""
    return render_template("quality/dashboard.html", summary=get_quality_summary())


@quality_bp.route("/issues")
@admin_required
def issues():
    category = request.args.get("category", "").strip()
    status = request.args.get("status", "").strip()
    issue_rows, categories = list_issues(category=category or None, status=status or None)
    return render_template(
        "quality/issues.html", issues=issue_rows, categories=categories,
        issue_statuses=ISSUE_STATUSES, selected_category=category, selected_status=status,
    )


@quality_bp.route("/issues/new", methods=["GET", "POST"])
@admin_required
def new_issue():
    if request.method == "POST":
        try:
            create_issue(request.form)
            log_audit(session["user_id"], session["username"], "CREATE_QUALITY_ISSUE", "defect_logs", None, "Created quality issue")
            flash("Issue recorded for review.", "success")
            return redirect(url_for("quality.issues"))
        except ValueError as exc:
            flash(str(exc), "error")
        except Exception:
            flash("The issue could not be saved. Check the Issue ID is unique and try again.", "error")
    return render_template("quality/issue_form.html", issue_statuses=ISSUE_STATUSES)


@quality_bp.route("/issues/<int:issue_id>/status", methods=["POST"])
@admin_required
def change_issue_status(issue_id):
    try:
        update_issue_status(
            issue_id, request.form.get("status", ""), request.form.get("corrective_action", ""),
            changed_by=session.get("username"),
        )
        log_audit(session["user_id"], session["username"], "UPDATE_QUALITY_ISSUE", "defect_logs", issue_id, "Updated issue status")
        flash("Issue status updated.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("quality.issues"))


@quality_bp.route("/issues/<int:issue_id>")
@admin_required
def issue_detail(issue_id):
    try:
        issue, history = get_issue_history(issue_id)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("quality.issues"))
    return render_template("quality/issue_detail.html", issue=issue, history=history)


@quality_bp.route("/risk-register")
@admin_required
def risk_register():
    status = request.args.get("status", "").strip()
    module = request.args.get("module", "").strip()
    min_priority = request.args.get("min_priority", "").strip()
    try:
        risks, modules = list_risks(status=status or None, module=module or None, min_priority=min_priority or None)
    except ValueError as exc:
        flash(str(exc), "error")
        risks, modules, min_priority = [], [], ""
    return render_template(
        "quality/risk_register.html", risks=risks, modules=modules, risk_statuses=RISK_STATUSES,
        selected_status=status, selected_module=module, selected_min_priority=min_priority,
    )


@quality_bp.route("/risk-register/new", methods=["GET", "POST"])
@admin_required
def new_risk():
    if request.method == "POST":
        try:
            create_risk(request.form)
            log_audit(session["user_id"], session["username"], "CREATE_RISK", "quality_risks", None, "Created risk register entry")
            flash("Risk recorded. Its Risk Priority Score is calculated from the three ratings.", "success")
            return redirect(url_for("quality.risk_register"))
        except ValueError as exc:
            flash(str(exc), "error")
        except Exception:
            flash("The risk could not be saved. Check the Risk ID is unique and try again.", "error")
    return render_template("quality/risk_form.html", risk_statuses=RISK_STATUSES)


@quality_bp.route("/risk-register/<int:risk_id>")
@admin_required
def risk_detail(risk_id):
    try:
        risk, history = get_risk(risk_id)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("quality.risk_register"))
    return render_template("quality/risk_detail.html", risk=risk, history=history, risk_statuses=RISK_STATUSES)


@quality_bp.route("/risk-register/<int:risk_id>/reassess", methods=["POST"])
@admin_required
def reassess_risk_view(risk_id):
    try:
        reassess_risk(risk_id, request.form, reviewed_by=session.get("username"))
        log_audit(session["user_id"], session["username"], "REASSESS_RISK", "quality_risks", risk_id, "Recorded verified risk reassessment")
        flash("Verified reassessment recorded and the revised Risk Priority Score is now visible.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("quality.risk_detail", risk_id=risk_id))


@quality_bp.route("/continuous-improvement", methods=["GET", "POST"])
@admin_required
def continuous_improvement():
    if request.method == "POST":
        try:
            create_improvement(request.form)
            log_audit(session["user_id"], session["username"], "CREATE_IMPROVEMENT", "continuous_improvements", None, "Created continuous improvement record")
            flash("Continuous improvement record created.", "success")
            return redirect(url_for("quality.continuous_improvement"))
        except ValueError as exc:
            flash(str(exc), "error")
    return render_template("quality/continuous_improvement.html", improvements=list_improvements())


@quality_bp.route("/stakeholders", methods=["GET", "POST"])
@admin_required
def stakeholders():
    college_id = session.get("college_id", 1)
    if request.method == "POST":
        try:
            stakeholder_id = create_stakeholder(college_id, request.form)
            log_audit(session["user_id"], session["username"], "CREATE_STAKEHOLDER", "quality_stakeholders", stakeholder_id, "Created stakeholder record")
            flash("Stakeholder record created.", "success")
            return redirect(url_for("quality.stakeholders"))
        except ValueError as exc:
            flash(str(exc), "error")
    return render_template("quality/stakeholders.html", stakeholders=list_stakeholders(college_id))


@quality_bp.route("/requirements-mapping", methods=["GET", "POST"])
@admin_required
def requirements_mapping():
    college_id = session.get("college_id", 1)
    if request.method == "POST":
        try:
            requirement_id = create_requirement(college_id, request.form)
            log_audit(session["user_id"], session["username"], "CREATE_REQUIREMENT_MAPPING", "quality_requirements", requirement_id, "Created requirements mapping record")
            flash("Requirement mapping record created.", "success")
            return redirect(url_for("quality.requirements_mapping"))
        except ValueError as exc:
            flash(str(exc), "error")
    return render_template(
        "quality/requirements_mapping.html", requirements=list_requirements(college_id),
        stakeholders=list_stakeholders(college_id),
    )


@quality_bp.route("/issue-distribution")
@admin_required
def issue_distribution():
    return render_template("quality/issue_distribution.html", distribution=get_issue_distribution())


@quality_bp.route("/issues/export")
@admin_required
def export_issues():
    import csv
    import io

    rows, _ = list_issues()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Issue ID", "Category", "Title", "Severity", "Occurrences", "Status", "Created", "Resolved"])
    for row in rows:
        writer.writerow([_csv_cell(row["defect_code"]), _csv_cell(row["category"]), _csv_cell(row["title"]), _csv_cell(row["severity"]), row["occurrence_count"], _csv_cell(row["status"]), row["created_at"], row["resolved_at"]])
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=quizmaster-issues.csv"})


@quality_bp.route("/risk-register/export")
@admin_required
def export_risks():
    import csv
    import io

    status = request.args.get("status", "").strip()
    module = request.args.get("module", "").strip()
    min_priority = request.args.get("min_priority", "").strip()
    try:
        risks, _ = list_risks(status=status or None, module=module or None, min_priority=min_priority or None)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("quality.risk_register"))
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([
        "Risk ID", "Module", "Process", "Potential Failure", "Severity", "Occurrence", "Detection",
        "Risk Priority Score", "Revised Severity", "Revised Occurrence", "Revised Detection",
        "Revised Risk Priority Score", "Status", "Responsible Person", "Target Date", "Reassessments",
    ])
    for risk in risks:
        writer.writerow([
            _csv_cell(risk["risk_code"]), _csv_cell(risk["module"]), _csv_cell(risk["process"]),
            _csv_cell(risk["potential_failure"]), risk["severity"], risk["occurrence"], risk["detection"],
            risk["priority_score"], risk["residual_severity"], risk["residual_occurrence"], risk["residual_detection"],
            risk["residual_priority_score"], _csv_cell(risk["status"]), _csv_cell(risk["responsible_person"]),
            risk["target_date"], risk["reassessment_count"],
        ])
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=quizmaster-risk-register.csv"})
