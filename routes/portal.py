"""Shared authenticated portal utilities for the three established roles."""

from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for

from routes.auth import login_required
from services.engagement_service import (
    get_user_profile, list_notifications, mark_notifications_read,
    search_portal_records, update_user_profile,
)


portal_bp = Blueprint("portal", __name__, url_prefix="/portal")


def _home_for_role():
    if session.get("role") == "admin":
        return url_for("admin.dashboard")
    if session.get("role") in ("teacher", "assistant_teacher"):
        return url_for("teacher.dashboard")
    return url_for("student.dashboard")


@portal_bp.route("/notifications")
@login_required
def notifications():
    rows = list_notifications(session["user_id"], session.get("college_id", 1))
    return render_template("portal/notifications.html", notifications=rows)


@portal_bp.route("/notifications/read", methods=["POST"])
@login_required
def read_notifications():
    notification_id = request.form.get("notification_id", type=int)
    mark_notifications_read(session["user_id"], session.get("college_id", 1), notification_id)
    flash("Notification status updated.", "success")
    return redirect(url_for("portal.notifications"))


@portal_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        try:
            full_name = request.form.get("full_name", "")
            email = request.form.get("email", "")
            update_user_profile(session["user_id"], full_name, email)
            session["full_name"] = full_name.strip()
            session["email"] = email.strip().lower()
            flash("Profile details updated.", "success")
            return redirect(url_for("portal.profile"))
        except ValueError as exc:
            flash(str(exc), "error")
    return render_template("portal/profile.html", profile=get_user_profile(session["user_id"]))


@portal_bp.route("/search")
@login_required
def search():
    query = request.args.get("q", "").strip()
    if len(query) < 2:
        return jsonify({"results": []})
    try:
        results = search_portal_records(
            session["user_id"], session.get("college_id", 1), session.get("role", "student"), query,
        )
    except ValueError:
        results = []
    return jsonify({"results": results})
