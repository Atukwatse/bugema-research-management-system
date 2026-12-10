"""Department Research Coordinator module (FR11-FR16)."""
import csv
import io
from datetime import date

from flask import (Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for)

from .db import execute, query
from .utils import (STAGES, coordinator_scope_sql, get_project_or_404, log_action, notify,
                    require_project_access, role_required, score_to_grade)

bp = Blueprint("coordinator", __name__, url_prefix="/coordinator")

COORD = ("coordinator", "admin")


def scoped_projects(where="", params=()):
    scope, sp = coordinator_scope_sql("p")
    return query(f"""SELECT p.*, s.full_name AS student_name, s.id_number AS student_reg,
                     s.programme AS student_programme, sv.full_name AS supervisor_name, d.name AS department_name,
                     (SELECT status FROM submissions WHERE project_id=p.id ORDER BY id DESC LIMIT 1) AS last_status,
                     (SELECT submitted_at FROM submissions WHERE project_id=p.id ORDER BY id DESC LIMIT 1) AS last_at,
                     (SELECT COUNT(*) FROM submissions WHERE project_id=p.id) AS sub_count,
                     (SELECT GROUP_CONCAT(u.full_name, ', ') FROM evaluations e JOIN users u ON u.id=e.examiner_id
                        WHERE e.project_id=p.id) AS examiners
                     FROM projects p JOIN users s ON s.id=p.student_id
                     LEFT JOIN users sv ON sv.id=p.supervisor_id
                     LEFT JOIN departments d ON d.id=p.department_id
                     WHERE 1=1 {scope} {where} ORDER BY p.updated_at DESC""", tuple(sp) + tuple(params))


def stats():
    scope, sp = coordinator_scope_sql("p")
    one = lambda sql: query(sql + scope, tuple(sp), one=True)["c"]  # noqa: E731
    s = {
        "total": one("SELECT COUNT(*) c FROM projects p WHERE 1=1"),
        "pending_topics": one("SELECT COUNT(*) c FROM projects p WHERE topic_status='Pending'"),
        "no_supervisor": one("SELECT COUNT(*) c FROM projects p WHERE topic_status='Approved' AND supervisor_id IS NULL"),
        "examination": one("SELECT COUNT(*) c FROM projects p WHERE stage='Examination'"),
        "completed": one("SELECT COUNT(*) c FROM projects p WHERE stage='Completed'"),
        "awaiting_review": query("SELECT COUNT(*) c FROM submissions sb JOIN projects p ON p.id=sb.project_id "
                                 "WHERE sb.status IN ('Submitted','Under Review')" + scope, tuple(sp), one=True)["c"],
    }
    s["by_stage"] = {st: 0 for st in STAGES}
    for r in query("SELECT stage, COUNT(*) c FROM projects p WHERE topic_status!='Rejected'" + scope +
                   " GROUP BY stage", tuple(sp)):
        s["by_stage"][r["stage"]] = r["c"]
    s["by_status"] = {}
    for r in query("SELECT sb.status, COUNT(*) c FROM submissions sb JOIN projects p ON p.id=sb.project_id "
                   "WHERE 1=1" + scope + " GROUP BY sb.status", tuple(sp)):
        s["by_status"][r["status"]] = r["c"]
    return s


def supervisor_load():
    scope, sp = coordinator_scope_sql("p")
    dep_filter, dp = ("AND u.department_id=?", [g.user["department_id"]]) \
        if g.user["role"] == "coordinator" and g.user["department_id"] else ("", [])
    return query(f"""SELECT u.id, u.full_name, u.email,
                     (SELECT COUNT(*) FROM projects p WHERE p.supervisor_id=u.id {scope}) AS total,
                     (SELECT COUNT(*) FROM projects p WHERE p.supervisor_id=u.id AND p.stage!='Completed' {scope}) AS active,
                     (SELECT COUNT(*) FROM submissions sb JOIN projects p ON p.id=sb.project_id
                        WHERE p.supervisor_id=u.id AND sb.status IN ('Submitted','Under Review') {scope}) AS pending
                     FROM users u WHERE u.role='supervisor' AND u.is_active=1 {dep_filter}
                     ORDER BY u.full_name""", tuple(sp) * 3 + tuple(dp))


@bp.route("/")
@role_required(*COORD)
def dashboard():
    scope, sp = coordinator_scope_sql("p")
    recent = query(f"""SELECT sb.*, p.title, s.full_name AS student_name FROM submissions sb
                       JOIN projects p ON p.id=sb.project_id JOIN users s ON s.id=p.student_id
                       WHERE 1=1 {scope} ORDER BY sb.id DESC LIMIT 6""", tuple(sp))
    deadlines = query("SELECT * FROM deadlines WHERE due_date >= date('now','localtime') ORDER BY due_date LIMIT 5")
    return render_template("coordinator/dashboard.html", s=stats(), recent=recent, deadlines=deadlines,
                           loads=supervisor_load(),
                           attention=scoped_projects("AND (p.topic_status='Pending' OR "
                                                     "(p.topic_status='Approved' AND p.supervisor_id IS NULL) OR "
                                                     "(p.stage='Examination' AND NOT EXISTS "
                                                     "(SELECT 1 FROM evaluations e WHERE e.project_id=p.id)))"))


@bp.route("/topics")
@role_required(*COORD)
def topics():
    return render_template("coordinator/topics.html",
                           pending=scoped_projects("AND p.topic_status='Pending'"),
                           decided=scoped_projects("AND p.topic_status!='Pending'")[:30])


@bp.route("/topics/<int:project_id>/decide", methods=["POST"])
@role_required(*COORD)
def decide_topic(project_id):
    p = get_project_or_404(project_id)
    require_project_access(p)
    decision = request.form.get("decision")
    comment = request.form.get("comment", "").strip()
    if decision not in ("Approved", "Rejected"):
        abort(400)
    if decision == "Rejected" and not comment:
        flash("Please give a reason when rejecting a topic so the student can revise it.", "danger")
        return redirect(request.referrer or url_for("coordinator.topics"))
    stage = "Proposal" if decision == "Approved" else "Topic"
    execute("UPDATE projects SET topic_status=?, topic_comment=?, stage=?, updated_at=datetime('now','localtime') WHERE id=?",
            (decision, comment, stage, project_id))
    if decision == "Approved":
        notify(p["student_id"], "Your research topic has been approved." +
               ("" if p["supervisor_id"] else " A supervisor will be assigned shortly."), f"/projects/{project_id}")
    else:
        notify(p["student_id"], "Your research topic was not approved. Please revise it using the coordinator's comments.",
               "/student/topic")
    log_action("TOPIC_" + decision.upper(), f"Project #{project_id}: {comment}")
    flash(f"Topic {decision.lower()}.", "success")
    return redirect(request.referrer or url_for("coordinator.topics"))


@bp.route("/projects")
@role_required(*COORD)
def projects():
    where, params = "", []
    stage = request.args.get("stage", "")
    sup = request.args.get("supervisor", "")
    q = request.args.get("q", "").strip()
    topic = request.args.get("topic", "")
    if stage:
        where += " AND p.stage=?"
        params.append(stage)
    if sup == "none":
        where += " AND p.supervisor_id IS NULL"
    elif sup:
        where += " AND p.supervisor_id=?"
        params.append(sup)
    if topic:
        where += " AND p.topic_status=?"
        params.append(topic)
    if q:
        where += " AND (p.title LIKE ? OR s.full_name LIKE ? OR s.id_number LIKE ?)"
        params += [f"%{q}%"] * 3
    supervisors = query("SELECT id, full_name FROM users WHERE role='supervisor' ORDER BY full_name")
    return render_template("coordinator/projects.html", rows=scoped_projects(where, params),
                           supervisors=supervisors, args=request.args)


def _students_for_scope():
    if g.user["role"] == "coordinator" and g.user["department_id"]:
        return query("SELECT * FROM users WHERE role='student' AND is_active=1 AND department_id=? ORDER BY full_name",
                     (g.user["department_id"],))
    return query("SELECT * FROM users WHERE role='student' AND is_active=1 ORDER BY full_name")


@bp.route("/projects/new", methods=["GET", "POST"])
@role_required(*COORD)
def new_project():
    """Register a research project on behalf of a student (FR11)."""
    students = _students_for_scope()
    supervisors = query("""SELECT u.id, u.full_name, u.department_id, d.name AS department_name
                           FROM users u LEFT JOIN departments d ON d.id=u.department_id
                           WHERE u.role='supervisor' AND u.is_active=1
                           ORDER BY d.name, u.full_name""")
    if request.method == "POST":
        sid = request.form.get("student_id", type=int)
        title = request.form.get("title", "").strip()
        sup = request.form.get("supervisor_id", type=int)
        student = query("SELECT * FROM users WHERE id=? AND role='student'", (sid,), one=True)
        supervisor = next((s for s in supervisors if s["id"] == sup), None) if sup else None
        if not student or student["id"] not in [s["id"] for s in students]:
            flash("Please choose a valid student.", "danger")
        elif not student["department_id"]:
            flash("That student has no department. Assign a department before registering a research project.", "danger")
        elif sup and (supervisor is None or supervisor["department_id"] != student["department_id"]):
            flash("The supervisor must belong to the student's department.", "danger")
        elif len(title) < 10:
            flash("Please enter a descriptive title.", "danger")
        elif query("SELECT 1 FROM projects WHERE student_id=? AND topic_status!='Rejected'", (sid,), one=True):
            flash("That student already has an active research project.", "danger")
        else:
            pid = execute("""INSERT INTO projects (student_id, department_id, supervisor_id, title, problem, objectives,
                             keywords, topic_status, stage) VALUES (?,?,?,?,?,?,?, 'Approved', 'Proposal')""",
                          (sid, student["department_id"], sup or None, title, request.form.get("problem", ""),
                           request.form.get("objectives", ""), request.form.get("keywords", "")))
            notify(sid, "Your research project has been registered by the coordinator.", f"/projects/{pid}")
            if sup:
                notify(sup, f"You have been assigned to supervise {student['full_name']}.", f"/projects/{pid}")
            log_action("PROJECT_REGISTERED", f"Project #{pid} for {student['full_name']}")
            flash("Research project registered.", "success")
            return redirect(url_for("main.project_detail", project_id=pid))
    return render_template("coordinator/project_form.html", students=students, supervisors=supervisors,
                           p=None, form=request.form)


@bp.route("/projects/<int:project_id>/edit", methods=["GET", "POST"])
@role_required(*COORD)
def edit_project(project_id):
    """Manage research project information (FR11)."""
    p = get_project_or_404(project_id)
    require_project_access(p)
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        stage = request.form.get("stage")
        if len(title) < 10 or stage not in STAGES:
            flash("Please provide a valid title and stage.", "danger")
        else:
            execute("""UPDATE projects SET title=?, problem=?, objectives=?, keywords=?, stage=?,
                       updated_at=datetime('now','localtime') WHERE id=?""",
                    (title, request.form.get("problem", ""), request.form.get("objectives", ""),
                     request.form.get("keywords", ""), stage, project_id))
            if stage != p["stage"]:
                notify(p["student_id"], f"The coordinator moved your project to the {stage} stage.",
                       f"/projects/{project_id}")
            log_action("PROJECT_EDITED", f"Project #{project_id} (stage {p['stage']} -> {stage})")
            flash("Project updated.", "success")
            return redirect(url_for("main.project_detail", project_id=project_id))
    return render_template("coordinator/project_form.html", p=p, form=p)


@bp.route("/projects/<int:project_id>/assign-supervisor", methods=["POST"])
@role_required(*COORD)
def assign_supervisor(project_id):
    """Assign a supervisor to a student (FR12)."""
    p = get_project_or_404(project_id)
    require_project_access(p)
    sup_id = request.form.get("supervisor_id", type=int)
    sup = query("""SELECT u.*, d.name AS department_name FROM users u
                   LEFT JOIN departments d ON d.id=u.department_id
                   WHERE u.id=? AND u.role='supervisor' AND u.is_active=1""", (sup_id,), one=True)
    project_dept = query("SELECT name FROM departments WHERE id=?", (p["department_id"],), one=True)
    if not sup:
        flash("Please select a valid supervisor.", "danger")
    elif p["topic_status"] != "Approved":
        flash("Approve the research topic before assigning a supervisor.", "warning")
    elif project_dept and sup["department_id"] != p["department_id"]:
        flash(f"{sup['full_name']} belongs to {sup['department_name'] or 'no department'}, but this student is in "
              f"{project_dept['name']}. Assign a supervisor from the student's own department.", "danger")
    else:
        old = p["supervisor_id"]
        execute("UPDATE projects SET supervisor_id=?, updated_at=datetime('now','localtime') WHERE id=?", (sup_id, project_id))
        notify(sup_id, f"You have been assigned to supervise {p['student_name']}: \"{p['title']}\".",
               f"/projects/{project_id}")
        notify(p["student_id"], f"{sup['full_name']} has been assigned as your research supervisor.",
               f"/projects/{project_id}")
        if old and old != sup_id:
            notify(old, f"You are no longer the supervisor for {p['student_name']}.", None)
        log_action("SUPERVISOR_ASSIGNED", f"Project #{project_id} -> {sup['full_name']}")
        flash(f"{sup['full_name']} assigned as supervisor.", "success")
    return redirect(request.referrer or url_for("main.project_detail", project_id=project_id))


@bp.route("/projects/<int:project_id>/assign-examiner", methods=["POST"])
@role_required(*COORD)
def assign_examiner(project_id):
    """Assign an examiner to a project in the examination stage."""
    p = get_project_or_404(project_id)
    require_project_access(p)
    ex_id = request.form.get("examiner_id", type=int)
    ex = query("SELECT * FROM users WHERE id=? AND role='examiner' AND is_active=1", (ex_id,), one=True)
    if not ex:
        flash("Please select a valid examiner.", "danger")
    elif p["stage"] != "Examination":
        flash("Examiners can only be assigned after the final research has been approved by the supervisor.", "warning")
    elif query("SELECT 1 FROM evaluations WHERE project_id=? AND examiner_id=?", (project_id, ex_id), one=True):
        flash("That examiner is already assigned.", "info")
    else:
        execute("INSERT INTO evaluations (project_id, examiner_id) VALUES (?,?)", (project_id, ex_id))
        notify(ex_id, f"You have been assigned to examine \"{p['title']}\" by {p['student_name']}.",
               f"/examiner/evaluate/{project_id}")
        notify(p["student_id"], "An examiner has been assigned to your research.", f"/projects/{project_id}")
        log_action("EXAMINER_ASSIGNED", f"Project #{project_id} -> {ex['full_name']}")
        flash(f"{ex['full_name']} assigned as examiner.", "success")
    return redirect(request.referrer or url_for("main.project_detail", project_id=project_id))


@bp.route("/evaluations/<int:eval_id>/remove", methods=["POST"])
@role_required(*COORD)
def remove_examiner(eval_id):
    ev = query("SELECT * FROM evaluations WHERE id=?", (eval_id,), one=True)
    if not ev:
        abort(404)
    p = get_project_or_404(ev["project_id"])
    require_project_access(p)
    if ev["status"] == "Submitted":
        flash("This examiner has already submitted an evaluation and cannot be removed.", "warning")
    else:
        execute("DELETE FROM evaluations WHERE id=?", (eval_id,))
        notify(ev["examiner_id"], f"Your examination assignment for \"{p['title']}\" was withdrawn.", None)
        log_action("EXAMINER_REMOVED", f"Evaluation #{eval_id} on project #{p['id']}")
        flash("Examiner removed.", "success")
    return redirect(url_for("main.project_detail", project_id=p["id"]))


@bp.route("/submissions")
@role_required(*COORD)
def submissions():
    """View research submission status across the department (FR14)."""
    scope, sp = coordinator_scope_sql("p")
    status = request.args.get("status", "")
    extra, params = "", []
    if status:
        extra = " AND sb.status=?"
        params.append(status)
    rows = query(f"""SELECT sb.*, p.title, p.id AS project_id, s.full_name AS student_name,
                     sv.full_name AS supervisor_name FROM submissions sb
                     JOIN projects p ON p.id=sb.project_id JOIN users s ON s.id=p.student_id
                     LEFT JOIN users sv ON sv.id=p.supervisor_id
                     WHERE 1=1 {scope} {extra} ORDER BY sb.id DESC LIMIT 300""", tuple(sp) + tuple(params))
    return render_template("coordinator/submissions.html", rows=rows, status=status)


# ------------------------------------------------------------------ reports (FR15)
REPORTS = {
    "progress": "Research Progress Report",
    "supervisors": "Supervisor Workload Report",
    "submissions": "Submission Status Report",
    "results": "Examination Results Report",
}


def report_data(kind):
    if kind == "progress":
        rows = scoped_projects()
        header = ["Reg. No.", "Student", "Programme", "Research Title", "Supervisor", "Topic", "Stage",
                  "Progress %", "Latest Submission Status", "Last Activity"]
        from .utils import stage_progress
        data = [[r["student_reg"], r["student_name"], r["student_programme"] or "", r["title"],
                 r["supervisor_name"] or "Not assigned", r["topic_status"], r["stage"], stage_progress(r["stage"]),
                 r["last_status"] or "No submissions", (r["last_at"] or r["updated_at"] or "")[:10]] for r in rows]
    elif kind == "supervisors":
        header = ["Supervisor", "Email", "Total Students", "Active Projects", "Pending Reviews"]
        data = [[r["full_name"], r["email"], r["total"], r["active"], r["pending"]] for r in supervisor_load()]
    elif kind == "submissions":
        scope, sp = coordinator_scope_sql("p")
        rows = query(f"""SELECT sb.*, s.full_name AS student_name, s.id_number AS reg, sv.full_name AS supervisor_name
                         FROM submissions sb JOIN projects p ON p.id=sb.project_id JOIN users s ON s.id=p.student_id
                         LEFT JOIN users sv ON sv.id=p.supervisor_id WHERE 1=1 {scope}
                         ORDER BY s.full_name, sb.stage, sb.version""", tuple(sp))
        header = ["Reg. No.", "Student", "Stage", "Version", "File", "Status", "Submitted", "Reviewed", "Supervisor"]
        data = [[r["reg"], r["student_name"], r["stage"], r["version"], r["original_name"], r["status"],
                 (r["submitted_at"] or "")[:16], (r["reviewed_at"] or "")[:16], r["supervisor_name"] or ""]
                for r in rows]
    elif kind == "results":
        rows = scoped_projects("AND p.stage IN ('Examination','Completed')")
        header = ["Reg. No.", "Student", "Research Title", "Supervisor", "Examiners", "Final Score", "Grade",
                  "Remark", "Status"]
        data = [[r["student_reg"], r["student_name"], r["title"], r["supervisor_name"] or "", r["examiners"] or "",
                 r["final_score"] if r["final_score"] is not None else "", r["final_grade"] or "",
                 r["final_remark"] or "", r["stage"]] for r in rows]
    else:
        abort(404)
    return header, data


@bp.route("/reports")
@role_required(*COORD)
def reports():
    kind = request.args.get("type", "progress")
    if kind not in REPORTS:
        abort(404)
    header, data = report_data(kind)
    return render_template("coordinator/reports.html", kind=kind, reports=REPORTS, header=header, data=data,
                           s=stats(), today=date.today())


@bp.route("/reports/<kind>.csv")
@role_required(*COORD)
def report_csv(kind):
    header, data = report_data(kind)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([REPORTS.get(kind, kind) + " - Bugema University Research Management System"])
    w.writerow([f"Generated {date.today().isoformat()} by {g.user['full_name']}"])
    w.writerow([])
    w.writerow(header)
    w.writerows(data)
    log_action("REPORT_EXPORT", f"{kind} report exported to CSV")
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=bugema_rms_{kind}_report_{date.today()}.csv"})


@bp.route("/reports/<kind>/print")
@role_required(*COORD)
def report_print(kind):
    header, data = report_data(kind)
    log_action("REPORT_PRINT", f"{kind} report printed")
    return render_template("coordinator/report_print.html", title=REPORTS[kind], header=header, data=data,
                           today=date.today(), s=stats())


# ------------------------------------------------------------------ deadlines & notifications
@bp.route("/deadlines", methods=["GET", "POST"])
@role_required(*COORD)
def deadlines():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        stage = request.form.get("stage")
        due = request.form.get("due_date", "")
        if not title or stage not in STAGES or not due:
            flash("Title, stage and due date are required.", "danger")
        else:
            dep = g.user["department_id"] if g.user["role"] == "coordinator" else None
            execute("INSERT INTO deadlines (department_id, stage, title, due_date, created_by) VALUES (?,?,?,?,?)",
                    (dep, stage, title, due, g.user["id"]))
            # Notify affected students (FR16)
            students = query("SELECT id FROM users WHERE role='student' AND is_active=1" +
                             (" AND department_id=?" if dep else ""), (dep,) if dep else ())
            for s in students:
                notify(s["id"], f"New deadline: {title} ({stage}) due {due}.", "/deadlines")
            log_action("DEADLINE_ADDED", f"{title} due {due}")
            flash("Deadline added and students notified.", "success")
        return redirect(url_for("coordinator.deadlines"))
    rows = query("""SELECT dl.*, d.name AS department_name FROM deadlines dl
                    LEFT JOIN departments d ON d.id=dl.department_id ORDER BY due_date""")
    return render_template("coordinator/deadlines.html", rows=rows, today=date.today().isoformat())


@bp.route("/deadlines/<int:did>/delete", methods=["POST"])
@role_required(*COORD)
def delete_deadline(did):
    dl = query("SELECT * FROM deadlines WHERE id=?", (did,), one=True)
    if not dl:
        abort(404)
    if g.user["role"] == "coordinator" and g.user["department_id"] and dl["department_id"] != g.user["department_id"]:
        abort(403)
    execute("DELETE FROM deadlines WHERE id=?", (did,))
    log_action("DEADLINE_DELETED", dl["title"])
    flash("Deadline removed.", "success")
    return redirect(url_for("coordinator.deadlines"))


@bp.route("/announce", methods=["GET", "POST"])
@role_required(*COORD)
def announce():
    """Send notifications to stakeholders (FR16)."""
    if request.method == "POST":
        message = request.form.get("message", "").strip()
        audience = request.form.getlist("audience")
        if not message or not audience:
            flash("Write a message and choose at least one group.", "danger")
        else:
            roles = [a for a in audience if a in ("student", "supervisor", "examiner")]
            placeholders = ",".join("?" * len(roles))
            sql = f"SELECT id FROM users WHERE is_active=1 AND role IN ({placeholders})"
            params = list(roles)
            if g.user["role"] == "coordinator" and g.user["department_id"]:
                sql += " AND (department_id=? OR role='examiner')"
                params.append(g.user["department_id"])
            users = query(sql, tuple(params))
            for u in users:
                notify(u["id"], f"Announcement from {g.user['full_name']}: {message}", None)
            log_action("ANNOUNCEMENT", f"Sent to {len(users)} users: {message[:80]}")
            flash(f"Announcement sent to {len(users)} user(s).", "success")
            return redirect(url_for("coordinator.announce"))
    return render_template("coordinator/announce.html")


# helper used by examiner module
def finalize_if_complete(project_id):
    evs = query("SELECT * FROM evaluations WHERE project_id=?", (project_id,))
    if not evs or any(e["status"] != "Submitted" for e in evs):
        return False
    avg = round(sum(e["score"] for e in evs) / len(evs), 1)
    order = ["Fail", "Major corrections required", "Pass with minor corrections", "Pass"]
    remark = min((e["recommendation"] for e in evs), key=lambda r: order.index(r) if r in order else 0)
    grade = score_to_grade(avg)
    execute("""UPDATE projects SET final_score=?, final_grade=?, final_remark=?, stage='Completed',
               completed_at=datetime('now','localtime'), updated_at=datetime('now','localtime') WHERE id=?""",
            (avg, grade, remark, project_id))
    return avg, grade, remark
