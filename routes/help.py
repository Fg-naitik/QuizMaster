# routes/help.py
"""Help and About page routes for the QuizMaster application.
These routes provide user-facing documentation and project information.
"""

from flask import Blueprint, render_template

# Blueprint for help/about pages. No authentication required; accessible to all users.
help_bp = Blueprint('help', __name__)

@help_bp.route('/help')
def help_page():
    """Render the Help/FAQ page.
    The page contains common questions and answers for both students and administrators.
    """
    return render_template('help.html')

@help_bp.route('/about')
def about_page():
    """Render the About page with project purpose and author details.
    Information includes the course, author name, roll number, and tech stack.
    """
    return render_template('about.html')

