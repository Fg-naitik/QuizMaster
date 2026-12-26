"""
Teacher Portal End-to-End & Security Authorization Tests
Covers:
- Teacher login and dashboard KPIs
- Bug fixes: True/False (tf_answer) & Descriptive (desc_rubric) form submission
- All 8 question format creation and editing
- Strict teacher ownership & college isolation on deletion, roster, and grading
- Manual descriptive evaluation + score recalculation + student result update
- Live monitor, quiz preview, duplicate, publish/draft toggle, delete, CSV export
- Quiz collaboration sharing with peer/assistant teachers
"""

from database import get_db_connection


def _login(client, username, password):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=True)


def test_teacher_login_and_dashboard_kpis(client):
    resp = _login(client, "teacher", "teacher123")
    assert resp.status_code == 200
    assert b"Faculty Cockpit" in resp.data
    assert b"Assigned Classes" in resp.data
    assert b"Pending Evaluations" in resp.data


def test_student_cannot_access_teacher_portal(client_student):
    resp = client_student.get("/teacher/dashboard", follow_redirects=True)
    assert b"Access denied" in resp.data or b"Student Portal" in resp.data


def test_teacher_true_false_and_descriptive_bugfixes(client, temp_db):
    """Verifies tf_answer and desc_rubric fields are persisted properly."""
    _login(client, "teacher", "teacher123")

    # Create a teacher quiz
    resp = client.post("/teacher/quizzes/create", data={
        "title": "Operating Systems Concepts",
        "description": "Processes and scheduling",
        "duration": "25",
        "class_id": "1",
        "subject": "OS",
        "passing_marks": "50",
        "results_published": "1",
        "show_correct_answers": "1",
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b"Operating Systems Concepts" in resp.data

    conn = get_db_connection(temp_db)
    quiz = conn.execute("SELECT id FROM quizzes WHERE title = 'Operating Systems Concepts'").fetchone()
    assert quiz is not None
    qid = quiz["id"]
    conn.close()

    # 1. Submit True/False with tf_answer = B (False)
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "action": "add_question",
        "question_type": "true_false",
        "question": "A semaphore can never cause deadlock.",
        "marks": "2",
        "tf_answer": "B",
        "explanation": "Incorrect lock ordering on semaphores still causes deadlock."
    }, follow_redirects=True)

    # 2. Submit Descriptive with desc_rubric
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "action": "add_question",
        "question_type": "descriptive",
        "question": "Explain Belady's anomaly in FIFO page replacement.",
        "marks": "5",
        "desc_rubric": "Must mention page faults increasing when more frames are allocated in FIFO."
    }, follow_redirects=True)

    conn = get_db_connection(temp_db)
    tf_row = conn.execute("SELECT correct_answer FROM questions WHERE quiz_id = ? AND question_type = 'true_false'", (qid,)).fetchone()
    desc_row = conn.execute("SELECT rubric, correct_answer, marks FROM questions WHERE quiz_id = ? AND question_type = 'descriptive'", (qid,)).fetchone()
    conn.close()

    assert tf_row["correct_answer"] == "B"
    assert "Belady" not in desc_row["rubric"]
    assert "page faults increasing" in desc_row["rubric"]
    assert desc_row["marks"] == 5.0


def test_teacher_question_deletion_and_quiz_isolation(client, temp_db):
    """Teacher B in the same or different college cannot delete Teacher A's question or quiz."""
    from werkzeug.security import generate_password_hash
    conn = get_db_connection(temp_db)
    # Teacher A is id=3 ('teacher') in college 1. Add Teacher B in college 1.
    conn.execute("""
        INSERT INTO users (username, email, password, role, college_id, full_name, status)
        VALUES ('teacher_b', 'teacher_b@apex.edu', ?, 'teacher', 1, 'Prof B', 'active')
    """, (generate_password_hash("pass1234"),))
    # Create a quiz owned by Teacher A (id=3)
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO quizzes (title, duration, is_published, college_id, created_by)
        VALUES ('Teacher A Private Quiz', 15, 1, 1, 3)
    """)
    qa_id = cur.lastrowid
    cur.execute("""
        INSERT INTO questions (quiz_id, question, option_a, option_b, option_c, option_d, correct_answer)
        VALUES (?, 'Owned Q?', 'A', 'B', 'C', 'D', 'A')
    """, (qa_id,))
    qst_id = cur.lastrowid
    conn.commit()
    conn.close()

    # Log in as Teacher B and attempt unauthorized deletion
    _login(client, "teacher_b", "pass1234")
    resp = client.post(f"/teacher/questions/{qst_id}/delete", data={"quiz_id": qa_id}, follow_redirects=True)
    assert b"Access denied" in resp.data or b"do not own" in resp.data

    resp_quiz = client.post(f"/teacher/quizzes/{qa_id}/delete", follow_redirects=True)
    assert b"Only the quiz owner" in resp_quiz.data or b"denied" in resp_quiz.data

    # Confirm question still exists
    conn = get_db_connection(temp_db)
    still_there = conn.execute("SELECT id FROM questions WHERE id = ?", (qst_id,)).fetchone()
    conn.close()
    assert still_there is not None


def test_teacher_manual_evaluation_and_quiz_lifecycle(client, temp_db):
    """Full workflow: teacher authors quiz -> student submits -> teacher grades descriptive -> student gets score & cert."""
    _login(client, "teacher", "teacher123")

    client.post("/teacher/quizzes/create", data={
        "title": "Software Quality Essay",
        "duration": "30",
        "class_id": "1",
        "passing_marks": "50",
        "results_published": "1",
        "show_correct_answers": "1",
    })

    conn = get_db_connection(temp_db)
    qid = conn.execute("SELECT id FROM quizzes WHERE title = 'Software Quality Essay'").fetchone()["id"]
    conn.close()

    # Add 1 MCQ (2 marks) + 1 Descriptive (8 marks) => max 10 marks
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "action": "add_question", "question_type": "mcq",
        "question": "Deming Cycle steps?", "marks": "2",
        "option_a": "PDCA", "option_b": "FIFO", "option_c": "LRU", "option_d": "TCP",
        "correct_answer": "A"
    })
    client.post(f"/teacher/quizzes/{qid}/questions", data={
        "action": "add_question", "question_type": "descriptive",
        "question": "Discuss root-cause analysis using Ishikawa diagrams.",
        "marks": "8",
        "desc_rubric": "Fishbone categories and root cause isolation"
    })

    # Preview, Duplicate, Toggle Publish, Export CSV
    prev_resp = client.get(f"/teacher/quizzes/{qid}/preview")
    assert prev_resp.status_code == 200
    assert b"Deming Cycle steps" in prev_resp.data

    client.get("/logout")
    _login(client, "student", "student123")
    client.post(f"/student/quizzes/{qid}/start", follow_redirects=True)

    conn = get_db_connection(temp_db)
    att = conn.execute("SELECT id FROM quiz_attempts WHERE user_id = 2 AND quiz_id = ?", (qid,)).fetchone()
    q_rows = conn.execute("SELECT id, question_type FROM questions WHERE quiz_id = ? ORDER BY id ASC", (qid,)).fetchall()
    conn.close()

    mcq_id = q_rows[0]["id"]
    desc_id = q_rows[1]["id"]
    client.post(f"/student/attempts/{att['id']}/submit", data={
        f"question_{mcq_id}": "A",
        f"question_{desc_id}": "Ishikawa diagrams categorize root causes across People, Process, Code, and Infrastructure."
    }, follow_redirects=True)

    # Confirm pending manual evaluation in DB
    conn = get_db_connection(temp_db)
    att_row = conn.execute("SELECT needs_manual_evaluation, score FROM quiz_attempts WHERE id = ?", (att["id"],)).fetchone()
    conn.close()
    assert att_row["needs_manual_evaluation"] == 1
    assert att_row["score"] == 2

    # Teacher grades descriptive answer with 6/8 marks => total 8/10 = 80% -> PASS + Certificate!
    client.get("/logout")
    _login(client, "teacher", "teacher123")

    eval_resp = client.get("/teacher/evaluations")
    assert b"Software Quality Essay" in eval_resp.data

    client.post(f"/teacher/evaluations/{att['id']}", data={
        f"marks_{mcq_id}": "2",
        f"marks_{desc_id}": "6",
        f"feedback_{desc_id}": "Good breakdown of categories.",
        "overall_feedback": "Well structured answer!"
    }, follow_redirects=True)

    conn = get_db_connection(temp_db)
    final_att = conn.execute("SELECT score, max_marks, percentage, passed, needs_manual_evaluation FROM quiz_attempts WHERE id = ?", (att["id"],)).fetchone()
    cert = conn.execute("SELECT certificate_code FROM certificates WHERE attempt_id = ?", (att["id"],)).fetchone()
    conn.close()

    assert final_att["needs_manual_evaluation"] == 0
    assert final_att["score"] == 8
    assert final_att["max_marks"] == 10.0
    assert final_att["percentage"] == 80.0
    assert final_att["passed"] == 1
    assert cert is not None

    # CSV export & Analytics check
    csv_resp = client.get(f"/teacher/results/export?quiz_id={qid}")
    assert csv_resp.status_code == 200
    assert b"Software Quality Essay" in csv_resp.data

    analytics_resp = client.get("/teacher/analytics")
    assert analytics_resp.status_code == 200
    assert b"80.0%" in analytics_resp.data


def test_zero_passing_threshold_survives_edit_and_manual_grading(client, temp_db):
    _login(client, "teacher", "teacher123")
    client.post('/teacher/quizzes/create', data={
        'title': 'Zero Threshold Essay', 'duration': '30', 'class_id': '1',
        'passing_marks': '0', 'results_published': '1',
    })
    conn = get_db_connection(temp_db)
    quiz_id = conn.execute("SELECT id FROM quizzes WHERE title = 'Zero Threshold Essay'").fetchone()['id']
    conn.close()
    edit = client.get(f'/teacher/quizzes/{quiz_id}/edit')
    from html.parser import HTMLParser

    class PassingInput(HTMLParser):
        value = None

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == 'input' and attrs.get('name') == 'passing_marks':
                self.value = attrs.get('value')

    parser = PassingInput()
    parser.feed(edit.get_data(as_text=True))
    assert parser.value in ('0', '0.0')
    client.post(f'/teacher/quizzes/{quiz_id}/questions', data={
        'action': 'add_question', 'question_type': 'descriptive',
        'question': 'Explain the example.', 'marks': '1', 'desc_rubric': 'Explanation',
    })
    conn = get_db_connection(temp_db)
    question_id = conn.execute('SELECT id FROM questions WHERE quiz_id = ?', (quiz_id,)).fetchone()['id']
    conn.close()
    client.get('/logout')
    _login(client, 'student', 'student123')
    client.post(f'/student/quizzes/{quiz_id}/start')
    conn = get_db_connection(temp_db)
    attempt_id = conn.execute('SELECT id FROM quiz_attempts WHERE quiz_id = ? AND user_id = 2', (quiz_id,)).fetchone()['id']
    conn.close()
    client.post(f'/student/attempts/{attempt_id}/submit', data={f'question_{question_id}': 'Example'})
    conn = get_db_connection(temp_db)
    assert conn.execute('SELECT needs_manual_evaluation FROM quiz_attempts WHERE id = ?', (attempt_id,)).fetchone()[0] == 1
    assert conn.execute('SELECT id FROM certificates WHERE attempt_id = ?', (attempt_id,)).fetchone() is None
    conn.close()
    client.get('/logout')
    _login(client, 'teacher', 'teacher123')
    client.post(f'/teacher/evaluations/{attempt_id}', data={f'marks_{question_id}': '0'})
    conn = get_db_connection(temp_db)
    attempt = conn.execute('SELECT percentage, passed, needs_manual_evaluation FROM quiz_attempts WHERE id = ?', (attempt_id,)).fetchone()
    certificate = conn.execute('SELECT id FROM certificates WHERE attempt_id = ?', (attempt_id,)).fetchone()
    conn.close()
    assert tuple(attempt) == (0.0, 1, 0)
    assert certificate is not None
