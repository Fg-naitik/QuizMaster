"""
Performance Reporting & Data Analytics Service

Features:
- Statistical calculation & visualization generators
- Performance Telemetry (Submission Latency mean, median, p95 analysis)
- CSV reporting and attempt log exports
"""

import os
import sqlite3
import io
import csv
from datetime import datetime
import matplotlib
matplotlib.use('Agg')  # Headless backend for server-side generation
import matplotlib.pyplot as plt
import numpy as np

from database import get_db_connection
from config import BASE_DIR, SUBMISSION_LATENCY_TARGET_MS, GRADING_ACCURACY_TARGET_PCT


CHARTS_DIR = os.path.join(BASE_DIR, "reports", "charts")
STATIC_IMG_DIR = os.path.join(BASE_DIR, "static", "images")


def ensure_chart_dirs():
    """Ensures directories exist for saving charts."""
    os.makedirs(CHARTS_DIR, exist_ok=True)
    os.makedirs(STATIC_IMG_DIR, exist_ok=True)


# ==============================================================================
# PARETO ANALYSIS & CHART GENERATOR
# ==============================================================================
def get_pareto_data(db_path=None):
    """
    Computes defect category frequency, percentage, and cumulative percentage.
    Returns: dict with categories, counts, percentages, cum_percentages, total_defects.
    """
    conn = get_db_connection(db_path)
    rows = conn.execute("""
        SELECT category, SUM(occurrence_count) AS total_count
        FROM defect_logs
        GROUP BY category
        ORDER BY total_count DESC
    """).fetchall()
    conn.close()

    if not rows:
        return {"categories": [], "counts": [], "percentages": [], "cum_percentages": [], "total_defects": 0}

    categories = [r["category"] for r in rows]
    counts = [int(r["total_count"]) for r in rows]
    total_defects = sum(counts)

    percentages = [round((c / total_defects) * 100.0, 1) if total_defects > 0 else 0.0 for c in counts]
    cum_percentages = []
    running = 0.0
    for p in percentages:
        running += p
        cum_percentages.append(round(min(running, 100.0), 1))

    return {
        "categories": categories,
        "counts": counts,
        "percentages": percentages,
        "cum_percentages": cum_percentages,
        "total_defects": total_defects
    }


def generate_pareto_chart(db_path=None):
    """
    Generates and saves a dual-axis Pareto Chart with bar counts and cumulative percentage line.
    Saves to reports/charts/pareto_chart.png and static/images/pareto_chart.png.
    """
    ensure_chart_dirs()
    data = get_pareto_data(db_path)

    if not data["categories"]:
        return None

    categories = data["categories"]
    counts = data["counts"]
    cum_pct = data["cum_percentages"]

    fig, ax1 = plt.subplots(figsize=(10, 5.5), dpi=150)
    plt.subplots_adjust(bottom=0.25)

    # Color palette
    bar_color = "#2563eb"  # Royal blue
    line_color = "#dc2626"  # Crimson red
    ref_color = "#16a34a"   # Forest green

    # Primary axis: Defect counts
    bars = ax1.bar(categories, counts, color=bar_color, width=0.55, edgecolor="#1d4ed8", alpha=0.9)
    ax1.set_ylabel("Defect Occurrence Count", color=bar_color, fontsize=12, fontweight="bold")
    ax1.tick_params(axis="y", labelcolor=bar_color)
    ax1.set_xticks(range(len(categories)))
    ax1.set_xticklabels(categories, rotation=25, ha="right", fontsize=10)
    ax1.grid(axis="y", linestyle="--", alpha=0.3)

    # Add count labels on top of bars
    for bar in bars:
        h = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width() / 2.0, h + 0.3, f"{int(h)}", ha="center", va="bottom", fontsize=10, fontweight="bold")

    # Secondary axis: Cumulative percentage
    ax2 = ax1.twinx()
    ax2.plot(categories, cum_pct, color=line_color, marker="o", linewidth=2.5, markersize=7)
    ax2.set_ylabel("Cumulative Percentage (%)", color=line_color, fontsize=12, fontweight="bold")
    ax2.tick_params(axis="y", labelcolor=line_color)
    ax2.set_ylim(0, 110)

    # Add 80% Pareto Reference Line
    ax2.axhline(80, color=ref_color, linestyle="--", linewidth=1.8, label="80% Threshold (Pareto Cutoff)")
    ax2.legend(loc="upper left", framealpha=0.9)

    # Title & subtitle
    plt.title("Issue Distribution by Category", fontsize=13, fontweight="bold", pad=12)

    # Save to both target locations
    out_report = os.path.join(CHARTS_DIR, "pareto_chart.png")
    out_static = os.path.join(STATIC_IMG_DIR, "pareto_chart.png")
    plt.savefig(out_report, bbox_inches="tight")
    plt.savefig(out_static, bbox_inches="tight")
    plt.close()

    return out_static


# ==============================================================================
# ISHIKAWA (FISHBONE) DIAGRAM GENERATOR
# ==============================================================================
def generate_fishbone_diagram():
    """
    Renders a clear Cause-and-Effect (Ishikawa / Fishbone) Diagram for:
    Problem: 'Quiz Submission Latency & Submission Failures'
    Categories: People, Process, Software / Code, Infrastructure
    """
    ensure_chart_dirs()

    fig, ax = plt.subplots(figsize=(12, 6.5), dpi=150)
    ax.set_xlim(-1, 13)
    ax.set_ylim(-5, 5)
    ax.axis("off")

    # Backbone (Central Spine)
    ax.annotate("", xy=(10, 0), xytext=(0, 0),
                arrowprops=dict(arrowstyle="->", lw=3.5, color="#1e293b"))

    # Head (Problem Statement Box)
    bbox_props = dict(boxstyle="round,pad=0.8", facecolor="#fee2e2", edgecolor="#dc2626", lw=2)
    ax.text(10.2, 0, "PROBLEM:\nQuiz Submission\nLatency & Failure",
            va="center", ha="left", fontsize=11, fontweight="bold", color="#991b1b", bbox=bbox_props)

    # Rib definition: (rib_x_root, rib_y_tip, category_name, causes, is_upper)
    ribs = [
        (
            2.5, 3.5, "PEOPLE (Users & Staff)",
            ["Rapid double-clicking submit", "Network disconnection by student", "Unnotified browser tab closing"],
            True
        ),
        (
            6.5, 3.5, "SOFTWARE / CODE",
            ["Unindexed SQLite queries", "Non-atomic multi-table writes", "Case mismatch in answer evaluation", "Synchronous blocking calls"],
            True
        ),
        (
            2.5, -3.5, "PROCESS",
            ["Undefined timeout grace period", "Lack of submission feedback", "No automated regression checks"],
            False
        ),
        (
            6.5, -3.5, "INFRASTRUCTURE",
            ["SQLite file disk lock contention", "Legacy DELETE journal mode", "High client network latency"],
            False
        )
    ]

    for root_x, tip_y, cat_name, causes, is_upper in ribs:
        # Draw rib bone from spine to tip
        ax.plot([root_x + 1.2, root_x - 0.5], [0, tip_y], color="#3b82f6", lw=2.2)

        # Category Label Box
        cat_box = dict(boxstyle="square,pad=0.4", facecolor="#dbeafe", edgecolor="#2563eb", lw=1.5)
        ax.text(root_x - 0.5, tip_y + (0.35 if is_upper else -0.35), cat_name,
                ha="center", va="center", fontsize=10, fontweight="bold", color="#1e40af", bbox=cat_box)

        # Cause branches along the rib
        step = (tip_y) / (len(causes) + 1)
        for idx, cause in enumerate(causes):
            branch_y = step * (idx + 1)
            # interpolate x along rib line
            t = branch_y / tip_y
            branch_x = (root_x + 1.2) + t * (-1.7)
            line_dx = -1.2
            ax.plot([branch_x, branch_x + line_dx], [branch_y, branch_y], color="#64748b", lw=1.2, linestyle="-")
            ax.text(branch_x + line_dx - 0.1, branch_y, f"• {cause}",
                    ha="right", va="center", fontsize=8.5, color="#334155")

    plt.title("Cause-and-Effect Analysis\nExamination Submission Reliability",
              fontsize=13, fontweight="bold", pad=15)

    out_report = os.path.join(CHARTS_DIR, "fishbone_diagram.png")
    out_static = os.path.join(STATIC_IMG_DIR, "fishbone_diagram.png")
    plt.savefig(out_report, bbox_inches="tight")
    plt.savefig(out_static, bbox_inches="tight")
    plt.close()

    return out_static


# ==============================================================================
# FMEA MATRIX & RISK PRIORITY NUMBER (RPN)
# ==============================================================================
def get_fmea_matrix():
    """
    Returns standard FMEA matrix for the Online Quiz System with calculated RPN.
    Formula: RPN = Severity (S) x Occurrence (O) x Detection (D) (Scale: 1-10)
    """
    items = [
        {
            "id": 1,
            "step": "Answer Submission",
            "failure_mode": "Rapid duplicate click generates double attempt evaluation",
            "effect": "Duplicate score records and corrupted statistics",
            "cause": "Submit button left clickable after first POST dispatch",
            "S": 8, "O": 7, "D": 4,
            "mitigation": "Disable button on first click; enforce atomic 'in_progress' status check in SQLite transaction",
            "owner": "Backend / Frontend Lead",
            "res_S": 8, "res_O": 1, "res_D": 2
        },
        {
            "id": 2,
            "step": "Answer Grading",
            "failure_mode": "Whitespace / Letter-case disparity in MCQ answer checking",
            "effect": "Correct answer falsely marked incorrect (Grading defect)",
            "cause": "Direct raw string equality check without normalization",
            "S": 9, "O": 6, "D": 3,
            "mitigation": "Strict server-side normalization using .strip().upper() before comparison",
            "owner": "Grading Engine",
            "res_S": 9, "res_O": 1, "res_D": 1
        },
        {
            "id": 3,
            "step": "Database Write",
            "failure_mode": "SQLite file lock timeout during concurrent submissions",
            "effect": "HTTP 500 error and lost student submission",
            "cause": "Legacy DELETE journal mode and missing query indexes",
            "S": 9, "O": 5, "D": 4,
            "mitigation": "Enable PRAGMA journal_mode = WAL and create composite indexes on quiz_id & user_id",
            "owner": "Database Architect",
            "res_S": 9, "res_O": 1, "res_D": 2
        },
        {
            "id": 4,
            "step": "Timer Management",
            "failure_mode": "Student manipulates client timer or client-side timeout fails",
            "effect": "Submission past allotted exam duration",
            "cause": "Relying exclusively on browser JavaScript timer without server validation",
            "S": 7, "O": 5, "D": 5,
            "mitigation": "Authoritative server-side start timestamp verification during grading",
            "owner": "Security / Backend",
            "res_S": 7, "res_O": 2, "res_D": 2
        },
        {
            "id": 5,
            "step": "Access Control",
            "failure_mode": "Student attempts to access administrative quiz management",
            "effect": "Unauthorized quiz tampering or question leakage",
            "cause": "Unprotected routes without server-side role authorization",
            "S": 9, "O": 4, "D": 3,
            "mitigation": "Role-Based Access Control (@admin_required decorator) on every admin route",
            "owner": "Security Officer",
            "res_S": 9, "res_O": 1, "res_D": 1
        },
        {
            "id": 6,
            "step": "Exam Review",
            "failure_mode": "Student inspects source code during exam to view correct answers",
            "effect": "Exam integrity compromised",
            "cause": "Passing correct_answer field to quiz taking template",
            "S": 10, "O": 5, "D": 4,
            "mitigation": "Completely omit correct_answer and explanation columns in student question loader",
            "owner": "Security Architect",
            "res_S": 10, "res_O": 1, "res_D": 1
        }
    ]

    for item in items:
        item["RPN"] = item["S"] * item["O"] * item["D"]
        item["residual_RPN"] = item["res_S"] * item["res_O"] * item["res_D"]
        item["rpn_reduction"] = item["RPN"] - item["residual_RPN"]

    # Sort descending by initial RPN (Pareto risk ordering)
    items.sort(key=lambda x: x["RPN"], reverse=True)
    return items


# ==============================================================================
# PERFORMANCE & TELEMETRY STATISTICS
# ==============================================================================
def get_performance_telemetry(db_path=None):
    """
    Retrieves measured submission latency and system statistics.
    Returns: dict with sample size, mean, median, p95, min, max, target, pass rate.
    """
    conn = get_db_connection(db_path)
    rows = conn.execute("""
        SELECT submission_latency_ms
        FROM quiz_attempts
        WHERE status IN ('completed', 'timed_out') AND submission_latency_ms > 0
    """).fetchall()

    attempts_count = conn.execute("SELECT COUNT(*) AS c FROM quiz_attempts").fetchone()["c"]
    completed_count = conn.execute("SELECT COUNT(*) AS c FROM quiz_attempts WHERE status = 'completed'").fetchone()["c"]
    avg_score = conn.execute("SELECT AVG(percentage) AS avg_p FROM quiz_attempts WHERE status = 'completed'").fetchone()["avg_p"] or 0.0

    conn.close()

    latencies = [float(r["submission_latency_ms"]) for r in rows]

    if latencies:
        arr = np.array(latencies)
        mean_lat = round(float(np.mean(arr)), 2)
        median_lat = round(float(np.median(arr)), 2)
        p95_lat = round(float(np.percentile(arr, 95)), 2)
        min_lat = round(float(np.min(arr)), 2)
        max_lat = round(float(np.max(arr)), 2)
        pass_target = bool(p95_lat <= SUBMISSION_LATENCY_TARGET_MS)
    else:
        mean_lat = 0.0
        median_lat = 0.0
        p95_lat = 0.0
        min_lat = 0.0
        max_lat = 0.0
        pass_target = True

    return {
        "sample_size": len(latencies),
        "mean_latency_ms": mean_lat,
        "median_latency_ms": median_lat,
        "p95_latency_ms": p95_lat,
        "min_latency_ms": min_lat,
        "max_latency_ms": max_lat,
        "target_ms": SUBMISSION_LATENCY_TARGET_MS,
        "pass_target": pass_target,
        "total_attempts": attempts_count,
        "completed_attempts": completed_count,
        "average_score_pct": round(float(avg_score), 1)
    }


# ==============================================================================
# CSV EXPORT HELPERS
# ==============================================================================
def export_attempts_to_csv(db_path=None):
    """Exports all quiz attempts to a CSV string."""
    conn = get_db_connection(db_path)
    rows = conn.execute("""
        SELECT qa.id, u.username, u.email, q.title AS quiz_title,
               qa.score, qa.total_questions, qa.percentage, qa.status,
               qa.submission_latency_ms, qa.duration_taken_seconds,
               qa.started_at, qa.submitted_at
        FROM quiz_attempts qa
        JOIN users u ON u.id = qa.user_id
        JOIN quizzes q ON q.id = qa.quiz_id
        ORDER BY qa.id DESC
    """).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Attempt ID", "Username", "Email", "Quiz Title", "Score",
        "Total Questions", "Percentage (%)", "Status", "Submission Latency (ms)",
        "Duration Taken (s)", "Started At", "Submitted At"
    ])

    for r in rows:
        writer.writerow([
            r["id"], r["username"], r["email"], r["quiz_title"],
            r["score"], r["total_questions"], r["percentage"], r["status"],
            r["submission_latency_ms"], r["duration_taken_seconds"],
            r["started_at"], r["submitted_at"]
        ])

    return output.getvalue()


def export_defects_to_csv(db_path=None):
    """Exports all defect records to a CSV string."""
    conn = get_db_connection(db_path)
    rows = conn.execute("""
        SELECT defect_code, category, title, severity, occurrence_count, status,
               root_cause, corrective_action, created_at, resolved_at
        FROM defect_logs
        ORDER BY id ASC
    """).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Defect Code", "Category", "Title", "Severity", "Occurrences",
        "Status", "Root Cause", "Corrective Action", "Created At", "Resolved At"
    ])

    for r in rows:
        writer.writerow([
            r["defect_code"], r["category"], r["title"], r["severity"],
            r["occurrence_count"], r["status"], r["root_cause"],
            r["corrective_action"], r["created_at"], r["resolved_at"]
        ])

    return output.getvalue()
