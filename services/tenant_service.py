"""Institutional academic hierarchy and ownership-scoping service."""

from database import get_db_connection


def get_college_by_id(college_id, db_path=None):
    conn = get_db_connection(db_path)
    row = conn.execute("SELECT * FROM colleges WHERE id = ?", (college_id,)).fetchone()
    conn.close()
    return row


def list_departments(college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute("""
        SELECT d.*, (SELECT COUNT(*) FROM courses c WHERE c.department_id = d.id) AS course_count,
               (SELECT COUNT(*) FROM users u WHERE u.department_id = d.id AND u.role = 'teacher') AS teacher_count
        FROM departments d WHERE d.college_id = ? ORDER BY d.name
    """, (college_id,)).fetchall()
    conn.close()
    return rows


def create_department(college_id, name, code, db_path=None):
    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute("INSERT INTO departments (college_id, name, code) VALUES (?, ?, ?)", (college_id, name.strip(), code.strip().upper()))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def list_courses(college_id, department_id=None, db_path=None):
    conn = get_db_connection(db_path)
    query = "SELECT c.*, d.name AS department_name FROM courses c LEFT JOIN departments d ON d.id = c.department_id WHERE c.college_id = ?"
    params = [college_id]
    if department_id:
        query += " AND c.department_id = ?"
        params.append(department_id)
    rows = conn.execute(query + " ORDER BY c.name", params).fetchall()
    conn.close()
    return rows


def create_course(college_id, department_id, name, code, db_path=None):
    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute("INSERT INTO courses (college_id, department_id, name, code) VALUES (?, ?, ?, ?)", (college_id, department_id, name.strip(), code.strip().upper()))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def list_academic_sessions(college_id, db_path=None):
    conn = get_db_connection(db_path)
    rows = conn.execute("SELECT * FROM academic_sessions WHERE college_id = ? ORDER BY is_current DESC, id DESC", (college_id,)).fetchall()
    conn.close()
    return rows


def list_classes(college_id, course_id=None, db_path=None):
    conn = get_db_connection(db_path)
    query = """
        SELECT cl.*, co.name AS course_name, ac.name AS session_name,
               (SELECT COUNT(*) FROM student_enrollments se WHERE se.class_id = cl.id) AS student_count
        FROM classes cl LEFT JOIN courses co ON co.id = cl.course_id
        LEFT JOIN academic_sessions ac ON ac.id = cl.session_id WHERE cl.college_id = ?
    """
    params = [college_id]
    if course_id:
        query += " AND cl.course_id = ?"
        params.append(course_id)
    rows = conn.execute(query + " ORDER BY cl.name, cl.section", params).fetchall()
    conn.close()
    return rows


def get_class_by_id(class_id, college_id=None, db_path=None):
    conn = get_db_connection(db_path)
    query = """
        SELECT cl.*, co.name AS course_name, ac.name AS session_name,
               (SELECT COUNT(*) FROM student_enrollments se WHERE se.class_id = cl.id) AS student_count
        FROM classes cl LEFT JOIN courses co ON co.id = cl.course_id
        LEFT JOIN academic_sessions ac ON ac.id = cl.session_id WHERE cl.id = ?
    """
    params = [class_id]
    if college_id is not None:
        query += " AND cl.college_id = ?"
        params.append(college_id)
    row = conn.execute(query, params).fetchone()
    conn.close()
    return row


def create_class(college_id, course_id, session_id, name, section="A", db_path=None):
    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute("""
            INSERT INTO classes (college_id, course_id, session_id, name, section) VALUES (?, ?, ?, ?, ?)
        """, (college_id, course_id, session_id, name.strip(), section.strip().upper()))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def list_teacher_classes(teacher_id, college_id=None, db_path=None):
    conn = get_db_connection(db_path)
    query = """
        SELECT tc.*, cl.name AS class_name, cl.section, co.name AS course_name,
               (SELECT COUNT(*) FROM student_enrollments se WHERE se.class_id = cl.id) AS student_count,
               (SELECT COUNT(*) FROM quizzes q WHERE q.class_id = cl.id AND q.created_by = tc.teacher_id) AS quiz_count
        FROM teacher_classes tc JOIN classes cl ON cl.id = tc.class_id
        LEFT JOIN courses co ON co.id = cl.course_id WHERE tc.teacher_id = ?
    """
    params = [teacher_id]
    if college_id is not None:
        query += " AND tc.college_id = ?"
        params.append(college_id)
    rows = conn.execute(query + " ORDER BY cl.name, tc.subject", params).fetchall()
    conn.close()
    return rows


def assign_teacher_class(college_id, teacher_id, class_id, subject, db_path=None):
    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute("INSERT INTO teacher_classes (college_id, teacher_id, class_id, subject) VALUES (?, ?, ?, ?)", (college_id, teacher_id, class_id, subject.strip()))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def list_class_students(class_id, college_id=None, db_path=None):
    conn = get_db_connection(db_path)
    query = """
        SELECT u.*, se.roll_number FROM student_enrollments se
        JOIN users u ON u.id = se.student_id JOIN classes cl ON cl.id = se.class_id
        WHERE se.class_id = ?
    """
    params = [class_id]
    if college_id is not None:
        query += " AND cl.college_id = ?"
        params.append(college_id)
    rows = conn.execute(query + " ORDER BY u.full_name, u.username", params).fetchall()
    conn.close()
    return rows


def enroll_student_in_class(college_id, student_id, class_id, roll_number=None, db_path=None):
    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute("INSERT INTO student_enrollments (college_id, student_id, class_id, roll_number) VALUES (?, ?, ?, ?)", (college_id, student_id, class_id, (roll_number or "").strip() or None))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def get_student_class(student_id, college_id=None, db_path=None):
    conn = get_db_connection(db_path)
    query = """
        SELECT cl.*, se.roll_number FROM student_enrollments se JOIN classes cl ON cl.id = se.class_id
        WHERE se.student_id = ?
    """
    params = [student_id]
    if college_id is not None:
        query += " AND cl.college_id = ?"
        params.append(college_id)
    row = conn.execute(query + " ORDER BY se.id DESC LIMIT 1", params).fetchone()
    conn.close()
    return row


def list_announcements(college_id, class_id=None, db_path=None):
    conn = get_db_connection(db_path)
    query = """
        SELECT a.*, u.full_name AS author_name FROM announcements a
        LEFT JOIN users u ON u.id = a.author_id WHERE a.college_id = ?
    """
    params = [college_id]
    if class_id is not None:
        query += " AND (a.class_id IS NULL OR a.class_id = ?)"
        params.append(class_id)
    rows = conn.execute(query + " ORDER BY a.is_urgent DESC, a.id DESC", params).fetchall()
    conn.close()
    return rows


def create_announcement(college_id, author_id, class_id, title, content, is_urgent=0, db_path=None):
    conn = get_db_connection(db_path)
    try:
        cursor = conn.execute("""
            INSERT INTO announcements (college_id, author_id, class_id, title, content, is_urgent)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (college_id, author_id, class_id, title.strip(), content.strip(), int(bool(is_urgent))))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()
