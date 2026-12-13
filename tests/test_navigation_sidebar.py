"""Shared navigation-shell regression coverage for all three portals."""

import re


def _login(client, username, password):
    client.post("/login", data={"username": username, "password": password})


def test_admin_uses_sidebar_with_only_authorized_quality_navigation(client):
    _login(client, "admin", "admin123")
    response = client.get("/admin/dashboard")
    assert response.status_code == 200
    assert b'id="appSidebar"' in response.data
    assert b'id="sidebarToggle"' in response.data
    assert b'id="headerSearchInput"' in response.data
    assert b"Quality &amp; Reliability" in response.data
    assert b"Requirements mapping" in response.data
    assert b'class="nav-menu"' not in response.data
    sidebar = response.data.split(b'id="appSidebar"', 1)[1].split(b'id="sidebarBackdrop"', 1)[0]
    assert b"Toggle theme" not in sidebar
    assert b"Sign in" not in sidebar
    assert b"Register" not in sidebar


def test_public_header_keeps_authentication_and_theme_controls_outside_navigation(client):
    response = client.get("/")
    assert response.status_code == 200
    header = response.data.split(b"</header>", 1)[0]
    assert b'id="sidebarToggle"' in header
    assert b'id="themeToggleBtn"' in header
    assert b'href="/login"' in header
    assert b'href="/register"' in header
    sidebar = response.data.split(b'id="appSidebar"', 1)[1].split(b'id="sidebarBackdrop"', 1)[0]
    assert b"Explore examinations" in sidebar
    assert b"Sign in" not in sidebar
    assert b"Register" not in sidebar
    assert b"themeToggleBtn" not in sidebar


def test_mobile_header_styles_keep_public_controls_visible():
    stylesheet = open("static/css/style.css", encoding="utf-8").read()
    assert ".app-header .header-actions { gap: 5px; width: auto; }" in stylesheet
    assert ".header-actions .btn { display: none; }" not in stylesheet


def test_teacher_sidebar_excludes_internal_quality_navigation(client):
    _login(client, "teacher", "teacher123")
    response = client.get("/teacher/dashboard")
    assert response.status_code == 200
    assert b"Academic workspace" in response.data
    assert b"Course outcomes" in response.data
    assert b"Smart question import" in response.data
    assert b"Quality &amp; Reliability" not in response.data
    assert b"Risk register" not in response.data


def test_student_sidebar_stays_simple_and_hides_internal_operations(client):
    _login(client, "student", "student123")
    response = client.get("/student/dashboard")
    assert response.status_code == 200
    assert b"My examinations" in response.data
    assert b"My performance" in response.data
    assert b"Report a question" in response.data
    assert b"Quality &amp; Reliability" not in response.data
    assert b"Requirements mapping" not in response.data


def test_each_rendered_sidebar_destination_is_reachable_by_its_authorized_role(client):
    for username, password, dashboard in (
        ("admin", "admin123", "/admin/dashboard"),
        ("teacher", "teacher123", "/teacher/dashboard"),
        ("student", "student123", "/student/dashboard"),
    ):
        _login(client, username, password)
        page = client.get(dashboard)
        links = re.findall(rb'<a class="sidebar-link[^\"]*" href="([^\"]+)"', page.data)
        assert links, f"Expected sidebar links for {username}"
        for link in sorted(set(item.decode("utf-8") for item in links)):
            target = client.get(link)
            assert target.status_code == 200, f"{username} sidebar link failed: {link}"
        client.get("/logout")
