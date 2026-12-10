"""Research Supervisor module (FR06-FR10, monitoring)."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .db import execute, query
from .utils import (get_project_or_404, log_action, next_stage, notify, notify_coordinators,
                    role_required)

bp = Blueprint("supervisor", __name__, url_prefix="/supervisor")

DECISIONS = ["Approved", "Corrections Required", "Rejected", "Comment only"]


def my_students():
    return query("""SELECT p.*, s.full_name AS student_name, s.id_number AS student_reg, s.email AS student_email,
                    (SELECT status FROM submissions WHERE project_id=p.id ORDER BY id DESC LIMIT 1) AS last_status,
                    (SELECT stage FROM submissions WHERE project_id=p.id ORDER BY id DESC LIMIT 1) AS last_stage,
                    (SELECT version FROM submissions WHERE project_id=p.id ORDER BY id DESC LIMIT 1) AS last_version,
                    (SELECT id FROM submissions WHERE project_id=p.id ORDER BY id DESC LIMIT 1) AS last_sub_id,
                    (SELECT submitted_at FROM submissions WHERE project_id=p.id ORDER BY id DESC LIMIT 1) AS last_at,
                    (SELECT COUNT(*) FROM submissions WHERE project_id=p.id
                       AND status IN ('Submitted','Under Review')) AS pending
                    FROM projects p JOIN users s ON s.id=p.student_id
                    WHERE p.supervisor_id=? ORDER BY pending DESC, p.updated_at DESC""", (g.user["id"],))


def pending_reviews():
    return query("""SELECT sb.*, p.title, s.full_name AS student_name FROM submissions sb
                    JOIN projects p ON p.id=sb.project_id JOIN users s ON s.id=p.student_id
                    WHERE p.supervisor_id=? AND sb.status IN ('Submitted','Under Review')
                    ORDER BY sb.submitted_at""", (g.user["id"],))


@bp.route("/")
@role_required("supervisor")
def dashboard():
    students = my_students()
    pending = pending_reviews()
    stage_counts = {}
    for s in students:
        stage_counts[s["stage"]] = stage_counts.get(s["stage"], 0) + 1
    recent_fb = query("""SELECT f.*, sb.stage, sb.version, s.full_name AS student_name, p.id AS project_id
                         FROM feedback f JOIN submissions sb ON sb.id=f.submission_id
                         JOIN projects p ON p.id=sb.project_id JOIN users s ON s.id=p.student_id
                         WHERE f.author_id=? ORDER BY f.id DESC LIMIT 5""", (g.user["id"],))
    return render_template("supervisor/dashboard.html", students=students, pending=pending,
                           stage_counts=stage_counts, recent_fb=recent_fb)


@bp.route("/students")
@role_required("supervisor")
def students():
    return render_template("supervisor/students.html", students=my_students())


@bp.route("/reviews")
@role_required("supervisor")
def reviews():
    reviewed = query("""SELECT sb.*, p.title, s.full_name AS student_name FROM submissions sb
                        JOIN projects p ON p.id=sb.project_id JOIN users s ON s.id=p.student_id
                        WHERE p.supervisor_id=? AND sb.status NOT IN ('Submitted','Under Review')
                        ORDER BY sb.reviewed_at DESC LIMIT 50""", (g.user["id"],))
    return render_template("supervisor/reviews.html", pending=pending_reviews(), reviewed=reviewed)


@bp.route("/review/<int:sub_id>", methods=["GET", "POST"])
@role_required("supervisor")
def review(sub_id):
    """Review a submission, provide feedback and approve / request corrections (FR07-FR09)."""
    sub = query("SELECT * FROM submissions WHERE id=?", (sub_id,), one=True)
    if sub is None:
        abort(404)
    project = get_project_or_404(sub["project_id"])
    if project["supervisor_id"] != g.user["id"]:
        abort(403)
    latest = query("SELECT MAX(version) v FROM submissions WHERE project_id=? AND stage=?",
                   (project["id"], sub["stage"]), one=True)["v"]
    can_decide = (sub["version"] == latest and sub["stage"] == project["stage"]
                  and sub["status"] in ("Submitted", "Under Review"))

    if request.method == "POST":
        comment = request.form.get("comment", "").strip()
        decision = request.form.get("decision", "Comment only")
        if decision not in DECISIONS:
            abort(400)
        if not comment:
            flash("Please write your feedback before saving.", "danger")
            return redirect(url_for("supervisor.review", sub_id=sub_id))
        if decision != "Comment only" and not can_decide:
            flash("A decision can only be made on the latest pending version of the current stage.", "danger")
            return redirect(url_for("supervisor.review", sub_id=sub_id))

        execute("INSERT INTO feedback (submission_id, author_id, comment, decision) VALUES (?,?,?,?)",
                (sub_id, g.user["id"], comment, None if decision == "Comment only" else decision))
        link = f"/projects/{project['id']}"
        if decision == "Comment only":
            if sub["status"] == "Submitted":
                execute("UPDATE submissions SET status='Under Review' WHERE id=?", (sub_id,))
            notify(project["student_id"], f"New feedback on your {sub['stage']} (v{sub['version']}).", link)
            flash("Feedback saved and the student has been notified.", "success")
        else:
            execute("UPDATE submissions SET status=?, reviewed_at=datetime('now','localtime') WHERE id=?", (decision, sub_id))
            if decision == "Approved":
                new_stage = next_stage(project["stage"])
                execute("UPDATE projects SET stage=?, updated_at=datetime('now','localtime') WHERE id=?",
                        (new_stage, project["id"]))
                if new_stage == "Examination":
                    notify(project["student_id"], "Your final research has been approved and sent for examination.", link)
                    notify_coordinators(project["department_id"],
                                        f"{project['student_name']}'s final research is ready. Please assign an examiner.",
                                        link)
                else:
                    notify(project["student_id"],
                           f"Your {sub['stage']} was approved. You may now proceed to {new_stage}.", link)
                flash(f"Submission approved. The project has moved to the {new_stage} stage.", "success")
            elif decision == "Corrections Required":
                notify(project["student_id"],
                       f"Corrections are required on your {sub['stage']} (v{sub['version']}). Please review the feedback.",
                       link)
                flash("Corrections requested. The student has been notified.", "success")
            else:
                notify(project["student_id"],
                       f"Your {sub['stage']} (v{sub['version']}) was rejected. Please review the feedback.", link)
                flash("Submission rejected. The student has been notified.", "warning")
        log_action("REVIEW", f"Submission #{sub_id} ({sub['stage']} v{sub['version']}): {decision}")
        return redirect(url_for("main.project_detail", project_id=project["id"]))

    if sub["status"] == "Submitted":
        execute("UPDATE submissions SET status='Under Review' WHERE id=?", (sub_id,))
        notify(project["student_id"], f"Your {sub['stage']} (v{sub['version']}) is now under review.",
               f"/projects/{project['id']}")
        sub = query("SELECT * FROM submissions WHERE id=?", (sub_id,), one=True)
    history = query("""SELECT s.*, (SELECT comment FROM feedback WHERE submission_id=s.id ORDER BY id DESC LIMIT 1)
                       AS last_feedback FROM submissions s WHERE project_id=? AND stage=? ORDER BY version DESC""",
                    (project["id"], sub["stage"]))
    feedback = query("""SELECT f.*, u.full_name AS author_name FROM feedback f LEFT JOIN users u ON u.id=f.author_id
                        WHERE submission_id=? ORDER BY f.id""", (sub_id,))
    return render_template("supervisor/review.html", sub=sub, p=project, history=history, feedback=feedback,
                           can_decide=can_decide, decisions=DECISIONS)
