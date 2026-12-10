"""Student / Researcher module (FR01-FR05, FR10)."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from .db import execute, query
from .utils import (SUBMISSION_STAGES, allowed_file, log_action, notify, notify_coordinators,
                    role_required, save_upload)

bp = Blueprint("student", __name__, url_prefix="/student")


def my_project():
    return query("""SELECT p.*, sv.full_name AS supervisor_name, sv.email AS supervisor_email,
                           sv.phone AS supervisor_phone, d.name AS department_name
                    FROM projects p LEFT JOIN users sv ON sv.id=p.supervisor_id
                    LEFT JOIN departments d ON d.id=p.department_id
                    WHERE p.student_id=? ORDER BY p.id DESC LIMIT 1""", (g.user["id"],), one=True)


def latest_for_stage(project):
    if project is None or project["stage"] not in SUBMISSION_STAGES:
        return None
    return query("SELECT * FROM submissions WHERE project_id=? AND stage=? ORDER BY version DESC LIMIT 1",
                 (project["id"], project["stage"]), one=True)


def submission_block_reason(project):
    """Return a message explaining why the student cannot submit now, or None if they can."""
    if project is None:
        return "Register your research topic first."
    if project["topic_status"] != "Approved":
        return "Your research topic must be approved by the coordinator before you can submit documents."
    if not project["supervisor_id"]:
        return "A supervisor has not yet been assigned to your project."
    if project["stage"] not in SUBMISSION_STAGES:
        return "Your project is past the submission stages."
    latest = latest_for_stage(project)
    if latest and latest["status"] in ("Submitted", "Under Review"):
        return (f"Your {project['stage']} version {latest['version']} is awaiting the supervisor's review. "
                "You can submit again once feedback is given.")
    return None


def submission_checklist(project):
    """Step-by-step status so the student can see exactly what is still missing."""
    if project is None:
        return []
    latest = latest_for_stage(project)
    waiting = bool(latest and latest["status"] in ("Submitted", "Under Review"))
    in_stage = project["stage"] in SUBMISSION_STAGES
    return [
        {"label": "Research topic approved by the coordinator",
         "done": project["topic_status"] == "Approved",
         "detail": "Status: " + project["topic_status"]},
        {"label": "Supervisor assigned",
         "done": bool(project["supervisor_id"]),
         "detail": project["supervisor_name"] or "Not yet assigned"},
        {"label": "Project is in a submittable stage",
         "done": in_stage,
         "detail": "Current stage: " + project["stage"]},
        {"label": "No document is still awaiting review",
         "done": not waiting,
         "detail": (f"{project['stage']} v{latest['version']} is {latest['status'].lower()}"
                    if waiting else "Ready for a new upload")},
    ]


@bp.route("/")
@role_required("student")
def dashboard():
    project = my_project()
    latest = feedback = None
    counts = {}
    if project:
        latest = query("SELECT * FROM submissions WHERE project_id=? ORDER BY id DESC LIMIT 1",
                       (project["id"],), one=True)
        feedback = query("""SELECT f.*, s.stage, s.version, u.full_name AS author_name FROM feedback f
                            JOIN submissions s ON s.id=f.submission_id LEFT JOIN users u ON u.id=f.author_id
                            WHERE s.project_id=? ORDER BY f.created_at DESC LIMIT 5""", (project["id"],))
        for r in query("SELECT status, COUNT(*) c FROM submissions WHERE project_id=? GROUP BY status",
                       (project["id"],)):
            counts[r["status"]] = r["c"]
    deadlines = query("""SELECT * FROM deadlines WHERE (department_id=? OR department_id IS NULL)
                         AND due_date >= date('now','localtime') ORDER BY due_date LIMIT 5""", (g.user["department_id"],))
    notes = query("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 5", (g.user["id"],))
    return render_template("student/dashboard.html", project=project, latest=latest, feedback=feedback,
                           counts=counts, deadlines=deadlines, notes=notes,
                           block=submission_block_reason(project))


@bp.route("/topic", methods=["GET", "POST"])
@role_required("student")
def topic():
    """Propose a research topic (FR01) or revise a rejected/pending one."""
    project = my_project()
    if not g.user["department_id"]:
        flash("Your account has no department assigned. Contact the administrator before proposing a research topic.", "warning")
        return redirect(url_for("student.dashboard"))
    if project and project["topic_status"] == "Approved":
        flash("Your topic has already been approved. Contact your coordinator to change it.", "info")
        return redirect(url_for("main.project_detail", project_id=project["id"]))
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        problem = request.form.get("problem", "").strip()
        objectives = request.form.get("objectives", "").strip()
        keywords = request.form.get("keywords", "").strip()
        if len(title) < 10:
            flash("Please enter a descriptive research title (at least 10 characters).", "danger")
            return render_template("student/topic.html", project=project, form=request.form)
        if not problem or not objectives:
            flash("Problem statement and objectives are required.", "danger")
            return render_template("student/topic.html", project=project, form=request.form)
        if project:
            execute("""UPDATE projects SET title=?, problem=?, objectives=?, keywords=?, topic_status='Pending',
                       updated_at=datetime('now','localtime') WHERE id=?""", (title, problem, objectives, keywords, project["id"]))
            pid = project["id"]
            log_action("TOPIC_REVISED", f"Project #{pid}: {title}")
            msg = f"{g.user['full_name']} revised their research topic and resubmitted it for approval."
        else:
            pid = execute("""INSERT INTO projects (student_id, department_id, title, problem, objectives, keywords)
                             VALUES (?,?,?,?,?,?)""",
                          (g.user["id"], g.user["department_id"], title, problem, objectives, keywords))
            log_action("TOPIC_PROPOSED", f"Project #{pid}: {title}")
            msg = f"New research topic awaiting approval from {g.user['full_name']}."
        notify_coordinators(g.user["department_id"], msg, "/coordinator/topics")
        flash("Your research topic has been submitted to the coordinator for approval.", "success")
        return redirect(url_for("student.dashboard"))
    return render_template("student/topic.html", project=project, form=project or {})


@bp.route("/submit", methods=["GET", "POST"])
@role_required("student")
def submit():
    """Submit research documents electronically (FR02)."""
    project = my_project()
    if project is None:
        flash("Register your research topic first, then you can submit documents.", "warning")
        return redirect(url_for("student.topic"))
    block = submission_block_reason(project)
    stage = project["stage"]
    if block and request.method == "POST":
        flash(block, "warning")
        return redirect(url_for("student.submit"))
    if request.method == "POST" and not block:
        f = request.files.get("document")
        notes = request.form.get("notes", "").strip()
        if not f or not f.filename:
            flash("Please choose a file to upload.", "danger")
        elif not allowed_file(f.filename):
            flash("File type not allowed. Upload PDF, Word, PowerPoint, Excel, ZIP or text files.", "danger")
        else:
            original, stored, size = save_upload(f)
            row = query("SELECT COALESCE(MAX(version),0) v FROM submissions WHERE project_id=? AND stage=?",
                        (project["id"], stage), one=True)
            version = row["v"] + 1
            sid = execute("""INSERT INTO submissions (project_id, stage, version, notes, original_name, stored_name,
                             file_size) VALUES (?,?,?,?,?,?,?)""",
                          (project["id"], stage, version, notes, original, stored, size))
            execute("UPDATE projects SET updated_at=datetime('now','localtime') WHERE id=?", (project["id"],))
            notify(project["supervisor_id"],
                   f"{g.user['full_name']} submitted {stage} version {version}.",
                   f"/supervisor/review/{sid}")
            log_action("SUBMISSION", f"Project #{project['id']} {stage} v{version}: {original}")
            flash(f"{stage} version {version} submitted successfully. Your supervisor has been notified.", "success")
            return redirect(url_for("main.project_detail", project_id=project["id"]))
    previous = []
    if stage in SUBMISSION_STAGES:
        previous = query("""SELECT s.*, (SELECT comment FROM feedback WHERE submission_id=s.id ORDER BY id DESC LIMIT 1)
                            AS last_feedback FROM submissions s WHERE project_id=? AND stage=? ORDER BY version DESC""",
                         (project["id"], stage))
    return render_template("student/submit.html", project=project, stage=stage, previous=previous,
                           block=block, checklist=submission_checklist(project))


@bp.route("/submissions")
@role_required("student")
def submissions():
    """Submission history with status and feedback (FR03, FR04, FR10)."""
    project = my_project()
    rows = []
    if project:
        rows = query("""SELECT s.*, (SELECT COUNT(*) FROM feedback WHERE submission_id=s.id) AS fb_count
                        FROM submissions s WHERE project_id=? ORDER BY s.id DESC""", (project["id"],))
    return render_template("student/submissions.html", project=project, rows=rows)
