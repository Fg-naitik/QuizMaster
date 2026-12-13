"""
Performance, Latency Profiling & Analytics Automated Tests
"""

import os
import numpy as np
from services.grading_service import grade_attempt
from services.quiz_service import start_quiz_attempt
from services.reporting_service import (
    generate_pareto_chart, generate_fishbone_diagram,
    get_performance_telemetry, get_pareto_data, get_fmea_matrix
)
from database import get_db_connection


def _record_observed_issues(db_path):
    """Supply test-local observed records; application initialization never fakes them."""
    conn = get_db_connection(db_path)
    conn.executemany("""
        INSERT INTO defect_logs (
            defect_code, category, title, description, severity, occurrence_count, status, record_origin
        ) VALUES (?, ?, ?, ?, ?, ?, 'Open', 'observed')
    """, [
        ("PERF-001", "Submission", "Timeout", "Test-only operational record", "High", 4),
        ("PERF-002", "Submission", "Retry", "Test-only operational record", "Medium", 2),
        ("PERF-003", "Authentication", "Sign-in", "Test-only operational record", "Low", 1),
    ])
    conn.commit()
    conn.close()


def test_submission_latency_benchmark_under_target(temp_db):
    """
    Empirical Performance Benchmark:
    Executes multiple quiz submissions, records latency for each,
    and statistically verifies that 95th percentile latency is below 300ms.
    """
    latencies = []
    num_samples = 15

    for i in range(num_samples):
        attempt_id, is_new, quiz = start_quiz_attempt(user_id=2, quiz_id=1, db_path=temp_db)
        res = grade_attempt(attempt_id, {1: "B", 2: "C", 3: "B", 4: "B", 5: "B"}, user_id=2, db_path=temp_db)
        latencies.append(res["latency_ms"])

        # Reset attempt status for next iteration in loop
        conn = get_db_connection(temp_db)
        conn.execute("UPDATE quiz_attempts SET status = 'in_progress' WHERE id = ?", (attempt_id,))
        conn.commit()
        conn.close()

    arr = np.array(latencies)
    mean_lat = float(np.mean(arr))
    median_lat = float(np.median(arr))
    p95_lat = float(np.percentile(arr, 95))

    print(f"\n[LATENCY BENCHMARK] Samples: {num_samples} | Mean: {mean_lat:.2f}ms | Median: {median_lat:.2f}ms | p95: {p95_lat:.2f}ms")

    # Critical CTQ Target Verification
    assert p95_lat < 300.0, f"95th percentile latency ({p95_lat:.2f}ms) exceeded 300ms target!"
    assert mean_lat < 200.0


def test_pareto_chart_generation(temp_db):
    """Verifies that Pareto chart is generated and saved as an image."""
    _record_observed_issues(temp_db)
    chart_path = generate_pareto_chart(temp_db)
    assert chart_path is not None
    assert os.path.exists(chart_path)
    assert os.path.getsize(chart_path) > 1000  # Valid non-empty PNG


def test_fishbone_diagram_generation():
    """Verifies that Ishikawa Fishbone diagram is generated and saved."""
    chart_path = generate_fishbone_diagram()
    assert chart_path is not None
    assert os.path.exists(chart_path)
    assert os.path.getsize(chart_path) > 1000


def test_pareto_data_and_80_20_calculation(temp_db):
    """Verifies calculation of cumulative percentages for Pareto analysis."""
    _record_observed_issues(temp_db)
    data = get_pareto_data(temp_db)
    assert len(data["categories"]) > 0
    assert data["total_defects"] > 0
    assert data["cum_percentages"][-1] == 100.0
    # Percentages must be non-decreasing
    assert data["cum_percentages"] == sorted(data["cum_percentages"])


def test_fmea_rpn_calculation():
    """Verifies that RPN = S x O x D and residual RPN is strictly reduced."""
    items = get_fmea_matrix()
    assert len(items) > 0

    for item in items:
        expected_rpn = item["S"] * item["O"] * item["D"]
        assert item["RPN"] == expected_rpn
        expected_res = item["res_S"] * item["res_O"] * item["res_D"]
        assert item["residual_RPN"] == expected_res
        assert item["residual_RPN"] < item["RPN"]  # Mitigation must reduce risk

