"""Examiner module (FR19, FR20)."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .coordinator import finalize_if_complete
from .db import execute, query
from .utils import (RECOMMENDATIONS, get_project_or_404, log_action, notify, notify_coordinators,
                    role_required, score_to_grade)

bp = Blueprint("examiner", __name__, url_prefix="/examiner")


@bp.route("/")
@role_required("examiner")
def dashboard():
    rows = query("""SELECT e.*, p.title, p.stage, p.id AS project_id, s.full_name AS student_name,
                    s.id_number AS student_reg, sv.full_name AS supervisor_name, d.name AS department_name
                    FROM evaluations e JOIN projects p ON p.id=e.project_id JOIN users s ON s.id=p.student_id
                    LEFT JOIN users sv ON sv.id=p.supervisor_id LEFT JOIN departments d ON d.id=p.department_id
                    WHERE e.examiner_id=? ORDER BY e.status, e.assigned_at DESC""", (g.user["id"],))
    pending = [r for r in rows if r["status"] == "Assigned"]
    done = [r for r in rows if r["status"] == "Submitted"]
    avg = round(sum(r["score"] for r in done) / len(done), 1) if done else None
    return render_template("examiner/dashboard.html", pending=pending, done=done, avg=avg)


@bp.route("/evaluate/<int:project_id>", methods=["GET", "POST"])
@role_required("examiner")
def evaluate(project_id):
    ev = query("SELECT * FROM evaluations WHERE project_id=? AND examiner_id=?", (project_id, g.user["id"]), one=True)
    if ev is None:
        abort(403)
    p = get_project_or_404(project_id)
    if request.method == "POST":
        if ev["status"] == "Submitted":
            flash("You have already submitted this evaluation.", "info")
            return redirect(url_for("examiner.evaluate", project_id=project_id))
        score = request.form.get("score", type=float)
        rec = request.form.get("recommendation")
        comments = request.form.get("comments", "").strip()
        if score is None or not 0 <= score <= 100:
            flash("Score must be a number between 0 and 100.", "danger")
        elif rec not in RECOMMENDATIONS:
            flash("Please choose a recommendation.", "danger")
        elif len(comments) < 10:
            flash("Please provide evaluation comments (at least 10 characters).", "danger")
        else:
            grade = score_to_grade(score)
            execute("""UPDATE evaluations SET score=?, grade=?, recommendation=?, comments=?, status='Submitted',
                       submitted_at=datetime('now','localtime') WHERE id=?""", (score, grade, rec, comments, ev["id"]))
            log_action("EVALUATION_SUBMITTED", f"Project #{project_id}: {score} ({grade}) - {rec}")
            link = f"/projects/{project_id}"
            result = finalize_if_complete(project_id)
            if result:
                avg, fgrade, remark = result
                notify(p["student_id"], f"Your research results are available: {avg}% (Grade {fgrade}) - {remark}.", link)
                notify(p["supervisor_id"], f"Examination of {p['student_name']}'s research is complete: "
                                           f"{avg}% (Grade {fgrade}).", link)
                notify_coordinators(p["department_id"], f"Results published for {p['student_name']}: {avg}% ({fgrade}).", link)
                flash("Evaluation submitted. All examiners have reported, so final results have been published.", "success")
            else:
                notify_coordinators(p["department_id"], f"{g.user['full_name']} submitted an evaluation for "
                                                        f"{p['student_name']}.", link)
                flash("Evaluation submitted. Results will be published when all examiners have reported.", "success")
            return redirect(url_for("examiner.dashboard"))
    docs = query("""SELECT * FROM submissions WHERE project_id=? AND status='Approved' ORDER BY
                    CASE stage WHEN 'Final Submission' THEN 0 WHEN 'Report Writing' THEN 1
                    WHEN 'Data Collection' THEN 2 ELSE 3 END, version DESC""", (project_id,))
    return render_template("examiner/evaluate.html", p=p, ev=ev, docs=docs, recommendations=RECOMMENDATIONS,
                           form=request.form)
