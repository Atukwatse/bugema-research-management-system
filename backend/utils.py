"""Shared helpers: access control, CSRF, notifications, audit log, uploads, workflow rules."""
import os
import secrets
import uuid
from functools import wraps

from flask import abort, current_app, flash, g, redirect, request, session, url_for
from werkzeug.utils import secure_filename

from .db import execute, query

ROLES = {
    "student": "Student / Researcher",
    "supervisor": "Research Supervisor",
    "coordinator": "Dept. Research Coordinator",
    "examiner": "Examiner",
    "admin": "System Administrator",
}

# Research stages from the proposed workflow (slide 19 / activity diagram)
STAGES = ["Topic", "Proposal", "Data Collection", "Report Writing",
          "Final Submission", "Examination", "Completed"]
SUBMISSION_STAGES = ["Proposal", "Data Collection", "Report Writing", "Final Submission"]

SUBMISSION_STATUSES = ["Submitted", "Under Review", "Corrections Required", "Approved", "Rejected"]

RECOMMENDATIONS = [
    "Pass",
    "Pass with minor corrections",
    "Major corrections required",
    "Fail",
]

ALLOWED_EXTENSIONS = {"pdf", "doc", "docx", "odt", "ppt", "pptx", "xls", "xlsx", "zip", "txt", "rtf"}


# ---------------------------------------------------------------- authentication
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("auth.login", next=request.path))
            if g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def load_logged_in_user():
    uid = session.get("user_id")
    g.user = None
    if uid is not None:
        user = query("SELECT u.*, d.name AS department_name FROM users u "
                     "LEFT JOIN departments d ON d.id = u.department_id WHERE u.id = ?", (uid,), one=True)
        if user is None or not user["is_active"]:
            session.clear()
        else:
            g.user = user


# ---------------------------------------------------------------- CSRF protection
def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def check_csrf():
    if request.method == "POST" and not current_app.config.get("TESTING_NO_CSRF"):
        token = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
        if not token or token != session.get("_csrf"):
            abort(400, description="Invalid or missing security token. Please reload the page and try again.")


# ---------------------------------------------------------------- notifications & logs
def notify(user_id, message, link=None):
    if user_id:
        execute("INSERT INTO notifications (user_id, message, link) VALUES (?,?,?)", (user_id, message, link))


def notify_coordinators(department_id, message, link=None):
    rows = query("SELECT id FROM users WHERE role='coordinator' AND is_active=1 "
                 "AND (department_id = ? OR department_id IS NULL)", (department_id,))
    for r in rows:
        notify(r["id"], message, link)


def log_action(action, details=""):
    uid = g.user["id"] if getattr(g, "user", None) else None
    execute("INSERT INTO audit_logs (user_id, action, details, ip_address) VALUES (?,?,?,?)",
            (uid, action, details, request.remote_addr if request else None))


# ---------------------------------------------------------------- project access
def get_project_or_404(project_id):
    p = query("""SELECT p.*, s.full_name AS student_name, s.id_number AS student_reg, s.email AS student_email,
                        s.programme AS student_programme,
                        sv.full_name AS supervisor_name, sv.email AS supervisor_email,
                        d.name AS department_name, d.school AS school
                 FROM projects p
                 JOIN users s ON s.id = p.student_id
                 LEFT JOIN users sv ON sv.id = p.supervisor_id
                 LEFT JOIN departments d ON d.id = p.department_id
                 WHERE p.id = ?""", (project_id,), one=True)
    if p is None:
        abort(404)
    return p


def can_access_project(user, project):
    role = user["role"]
    if role == "admin":
        return True
    if role == "student":
        return project["student_id"] == user["id"]
    if role == "supervisor":
        return project["supervisor_id"] == user["id"]
    if role == "coordinator":
        return user["department_id"] is None or user["department_id"] == project["department_id"]
    if role == "examiner":
        return query("SELECT 1 FROM evaluations WHERE project_id=? AND examiner_id=?",
                     (project["id"], user["id"]), one=True) is not None
    return False


def require_project_access(project):
    if not can_access_project(g.user, project):
        abort(403)


def coordinator_scope_sql(alias="p"):
    """Return (sql_fragment, params) restricting projects to the coordinator's department."""
    if g.user["role"] == "coordinator" and g.user["department_id"] is not None:
        return f" AND {alias}.department_id = ? ", [g.user["department_id"]]
    return " ", []


# ---------------------------------------------------------------- uploads
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_upload(file_storage):
    original = secure_filename(file_storage.filename) or "document"
    ext = original.rsplit(".", 1)[1].lower() if "." in original else "bin"
    stored = f"{uuid.uuid4().hex}.{ext}"
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], stored)
    file_storage.save(path)
    return original, stored, os.path.getsize(path)


# ---------------------------------------------------------------- workflow rules
def next_stage(stage):
    i = STAGES.index(stage)
    return STAGES[min(i + 1, len(STAGES) - 1)]


def stage_progress(stage):
    """Percentage of the research journey completed."""
    i = STAGES.index(stage) if stage in STAGES else 0
    return int(round(i / (len(STAGES) - 1) * 100))


def score_to_grade(score):
    if score is None:
        return None
    scale = [(80, "A"), (75, "B+"), (70, "B"), (65, "C+"), (60, "C"), (55, "D+"), (50, "D")]
    for cutoff, grade in scale:
        if score >= cutoff:
            return grade
    return "F"


def human_size(n):
    if not n:
        return "-"
    for unit in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
