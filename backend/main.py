"""Shared pages: dashboard router, project details, document download, notifications, deadlines."""
import os

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, send_from_directory, url_for)

from .db import execute, query
from .utils import (SUBMISSION_STAGES, can_access_project, get_project_or_404, log_action,
                    login_required, require_project_access)

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    if g.user:
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.login"))


@bp.route("/dashboard")
@login_required
def dashboard():
    return redirect(url_for({
        "student": "student.dashboard",
        "supervisor": "supervisor.dashboard",
        "coordinator": "coordinator.dashboard",
        "examiner": "examiner.dashboard",
        "admin": "admin.dashboard",
    }[g.user["role"]]))


def project_bundle(project_id):
    """Everything needed to render a project's full record."""
    project = get_project_or_404(project_id)
    require_project_access(project)
    subs = query("SELECT * FROM submissions WHERE project_id=? ORDER BY submitted_at DESC, id DESC", (project_id,))
    fb = query("""SELECT f.*, u.full_name AS author_name, u.role AS author_role FROM feedback f
                  LEFT JOIN users u ON u.id = f.author_id
                  WHERE f.submission_id IN (SELECT id FROM submissions WHERE project_id=?)
                  ORDER BY f.created_at""", (project_id,))
    feedback_by_sub = {}
    for f in fb:
        feedback_by_sub.setdefault(f["submission_id"], []).append(f)
    evaluations = query("""SELECT e.*, u.full_name AS examiner_name FROM evaluations e
                           JOIN users u ON u.id = e.examiner_id WHERE e.project_id=? ORDER BY e.id""", (project_id,))
    by_stage = {st: [s for s in subs if s["stage"] == st] for st in SUBMISSION_STAGES}
    return project, subs, feedback_by_sub, evaluations, by_stage


@bp.route("/projects/<int:project_id>")
@login_required
def project_detail(project_id):
    project, subs, feedback_by_sub, evaluations, by_stage = project_bundle(project_id)
    role = g.user["role"]
    # Students only see examination results once the project is completed;
    # examiners only see their own evaluation.
    if role == "student" and project["stage"] != "Completed":
        evaluations = []
    elif role == "examiner":
        evaluations = [e for e in evaluations if e["examiner_id"] == g.user["id"]]

    extra = {}
    if role in ("coordinator", "admin"):
        extra["supervisors"] = query("""SELECT u.*, (SELECT COUNT(*) FROM projects p WHERE p.supervisor_id=u.id
                                        AND p.stage!='Completed') AS load FROM users u
                                        WHERE role='supervisor' AND is_active=1 AND department_id=?
                                        ORDER BY full_name""", (project["department_id"],))
        extra["examiners"] = query("""SELECT * FROM users WHERE role='examiner' AND is_active=1
                                      AND id NOT IN (SELECT examiner_id FROM evaluations WHERE project_id=?)
                                      ORDER BY full_name""", (project_id,))
    deadline = query("""SELECT * FROM deadlines WHERE stage=? AND (department_id=? OR department_id IS NULL)
                        ORDER BY due_date LIMIT 1""", (project["stage"], project["department_id"]), one=True)
    if role == "student":
        from .student import submission_block_reason
        extra["can_submit"] = submission_block_reason(project) is None
    return render_template("project_detail.html", p=project, subs=subs, feedback_by_sub=feedback_by_sub,
                           evaluations=evaluations, by_stage=by_stage, deadline=deadline, **extra)


@bp.route("/submissions/<int:sub_id>/download")
@login_required
def download(sub_id):
    sub = query("SELECT * FROM submissions WHERE id=?", (sub_id,), one=True)
    if sub is None:
        abort(404)
    project = get_project_or_404(sub["project_id"])
    if not can_access_project(g.user, project):
        abort(403)
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], sub["stored_name"])
    if not os.path.exists(path):
        flash("The file could not be found on the server.", "danger")
        return redirect(url_for("main.project_detail", project_id=project["id"]))
    # Opening a newly submitted document marks it as under review for the supervisor (status visibility FR03)
    if g.user["role"] == "supervisor" and sub["status"] == "Submitted":
        execute("UPDATE submissions SET status='Under Review' WHERE id=?", (sub_id,))
        execute("INSERT INTO notifications (user_id, message, link) VALUES (?,?,?)",
                (project["student_id"], f"Your {sub['stage']} (v{sub['version']}) is now under review.",
                 f"/projects/{project['id']}"))
    log_action("DOWNLOAD", f"Downloaded submission #{sub_id} ({sub['original_name']})")
    inline = request.args.get("view") == "1"
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], sub["stored_name"],
                               as_attachment=not inline, download_name=sub["original_name"])


@bp.route("/notifications")
@login_required
def notifications():
    rows = query("SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC, id DESC LIMIT 200",
                 (g.user["id"],))
    return render_template("notifications.html", rows=rows)


@bp.route("/notifications/<int:nid>/open")
@login_required
def open_notification(nid):
    n = query("SELECT * FROM notifications WHERE id=? AND user_id=?", (nid, g.user["id"]), one=True)
    if n is None:
        abort(404)
    execute("UPDATE notifications SET is_read=1 WHERE id=?", (nid,))
    link = n["link"] or url_for("main.notifications")
    if not link.startswith("/") or link.startswith("//"):
        link = url_for("main.notifications")
    return redirect(link)


@bp.route("/notifications/read-all", methods=["POST"])
@login_required
def read_all():
    execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (g.user["id"],))
    flash("All notifications marked as read.", "success")
    return redirect(url_for("main.notifications"))


@bp.route("/deadlines")
@login_required
def deadlines():
    rows = query("""SELECT dl.*, d.name AS department_name FROM deadlines dl
                    LEFT JOIN departments d ON d.id = dl.department_id
                    WHERE dl.department_id IS NULL OR dl.department_id = ? OR ? IN ('admin','coordinator')
                    ORDER BY dl.due_date""", (g.user["department_id"], g.user["role"]))
    return render_template("deadlines.html", rows=rows)
