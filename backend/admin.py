"""System Administrator module (FR18, user/role/access management, logs, backup & recovery)."""
import os
import secrets
import sqlite3
import zipfile
from datetime import datetime

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template, request,
                   send_from_directory, url_for)
from werkzeug.security import generate_password_hash

from .auth import EMAIL_RE, password_problem
from .db import execute, query
from .utils import ROLES, log_action, notify, role_required

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _dir_size(path):
    total = 0
    for root, _d, files in os.walk(path):
        for f in files:
            total += os.path.getsize(os.path.join(root, f))
    return total


@bp.route("/")
@role_required("admin")
def dashboard():
    counts = {r: 0 for r in ROLES}
    for row in query("SELECT role, COUNT(*) c FROM users GROUP BY role"):
        counts[row["role"]] = row["c"]
    inactive = query("SELECT COUNT(*) c FROM users WHERE is_active=0", one=True)["c"]
    totals = {
        "projects": query("SELECT COUNT(*) c FROM projects", one=True)["c"],
        "submissions": query("SELECT COUNT(*) c FROM submissions", one=True)["c"],
        "departments": query("SELECT COUNT(*) c FROM departments", one=True)["c"],
        "storage": _dir_size(current_app.config["UPLOAD_FOLDER"]),
        "db_size": os.path.getsize(current_app.config["DATABASE"]),
    }
    logs = query("""SELECT l.*, u.full_name FROM audit_logs l LEFT JOIN users u ON u.id=l.user_id
                    ORDER BY l.id DESC LIMIT 8""")
    failed = query("SELECT COUNT(*) c FROM audit_logs WHERE action='LOGIN_FAILED' "
                   "AND created_at >= datetime('now','localtime','-1 day')", one=True)["c"]
    backups = _list_backups()
    return render_template("admin/dashboard.html", counts=counts, inactive=inactive, totals=totals, logs=logs,
                           failed=failed, last_backup=backups[0] if backups else None)


# ------------------------------------------------------------------ users
@bp.route("/users")
@role_required("admin")
def users():
    role = request.args.get("role", "")
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    sql = """SELECT u.*, d.name AS department_name FROM users u LEFT JOIN departments d ON d.id=u.department_id
             WHERE 1=1"""
    params = []
    if role:
        sql += " AND u.role=?"
        params.append(role)
    if status in ("0", "1"):
        sql += " AND u.is_active=?"
        params.append(int(status))
    if q:
        sql += " AND (u.full_name LIKE ? OR u.email LIKE ? OR u.id_number LIKE ?)"
        params += [f"%{q}%"] * 3
    sql += " ORDER BY u.role, u.full_name"
    return render_template("admin/users.html", rows=query(sql, tuple(params)), args=request.args)


def _user_form_errors(form, user_id=None, need_password=False):
    name = form.get("full_name", "").strip()
    email = form.get("email", "").strip().lower()
    role = form.get("role")
    if not name or not email:
        return "Name and email are required."
    if not EMAIL_RE.match(email):
        return "Invalid email address."
    if role not in ROLES:
        return "Invalid role."
    dup = query("SELECT id FROM users WHERE email=? AND id != ?", (email, user_id or 0), one=True)
    if dup:
        return "Another account already uses that email."
    idn = form.get("id_number", "").strip()
    if idn and query("SELECT id FROM users WHERE id_number=? AND id != ?", (idn, user_id or 0), one=True):
        return "Another account already uses that ID / registration number."
    if need_password:
        return password_problem(form.get("password", ""))
    return None


@bp.route("/users/new", methods=["GET", "POST"])
@role_required("admin")
def new_user():
    departments = query("SELECT * FROM departments ORDER BY name")
    if request.method == "POST":
        f = request.form
        err = _user_form_errors(f, need_password=True)
        if err:
            flash(err, "danger")
        else:
            uid = execute("""INSERT INTO users (full_name,email,password_hash,role,id_number,department_id,programme,
                             year_of_study,phone) VALUES (?,?,?,?,?,?,?,?,?)""",
                          (f["full_name"].strip(), f["email"].strip().lower(), generate_password_hash(f["password"]),
                           f["role"], f.get("id_number", "").strip() or None, f.get("department_id") or None,
                           f.get("programme", "").strip(), f.get("year_of_study", "").strip(), f.get("phone", "").strip()))
            notify(uid, "Welcome to the Bugema University Research Management System.", "/profile")
            log_action("USER_CREATED", f"{f['email']} as {f['role']}")
            flash("User account created.", "success")
            return redirect(url_for("admin.users"))
    return render_template("admin/user_form.html", u=None, departments=departments, form=request.form)


@bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def edit_user(user_id):
    u = query("SELECT * FROM users WHERE id=?", (user_id,), one=True)
    if not u:
        abort(404)
    departments = query("SELECT * FROM departments ORDER BY name")
    if request.method == "POST":
        f = request.form
        err = _user_form_errors(f, user_id=user_id)
        if not err and user_id == g.user["id"] and f["role"] != "admin":
            err = "You cannot remove your own administrator role."
        if err:
            flash(err, "danger")
        else:
            execute("""UPDATE users SET full_name=?, email=?, role=?, id_number=?, department_id=?, programme=?,
                       year_of_study=?, phone=? WHERE id=?""",
                    (f["full_name"].strip(), f["email"].strip().lower(), f["role"],
                     f.get("id_number", "").strip() or None, f.get("department_id") or None,
                     f.get("programme", "").strip(), f.get("year_of_study", "").strip(), f.get("phone", "").strip(),
                     user_id))
            if f["role"] != u["role"]:
                log_action("ROLE_CHANGED", f"{u['email']}: {u['role']} -> {f['role']}")
                notify(user_id, f"Your role has been changed to {ROLES[f['role']]}.", "/dashboard")
            log_action("USER_UPDATED", u["email"])
            flash("User updated.", "success")
            return redirect(url_for("admin.users"))
    return render_template("admin/user_form.html", u=u, departments=departments, form=u)


@bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@role_required("admin")
def toggle_user(user_id):
    u = query("SELECT * FROM users WHERE id=?", (user_id,), one=True)
    if not u:
        abort(404)
    if user_id == g.user["id"]:
        flash("You cannot deactivate your own account.", "danger")
    else:
        new = 0 if u["is_active"] else 1
        execute("UPDATE users SET is_active=? WHERE id=?", (new, user_id))
        log_action("USER_ACTIVATED" if new else "USER_DEACTIVATED", u["email"])
        flash(f"Account {'activated' if new else 'deactivated'}: {u['full_name']}.", "success")
    return redirect(request.referrer or url_for("admin.users"))


@bp.route("/users/<int:user_id>/reset-password", methods=["POST"])
@role_required("admin")
def reset_password(user_id):
    u = query("SELECT * FROM users WHERE id=?", (user_id,), one=True)
    if not u:
        abort(404)
    temp = "Bu" + secrets.token_hex(3) + "9"
    execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(temp), user_id))
    notify(user_id, "Your password was reset by the administrator. Please change it on your profile page.", "/profile")
    log_action("PASSWORD_RESET", u["email"])
    return render_template("admin/password_reset.html", u=u, temp=temp)


# ------------------------------------------------------------------ roles & access (read-only matrix)
@bp.route("/roles")
@role_required("admin")
def roles():
    counts = {r["role"]: r["c"] for r in query("SELECT role, COUNT(*) c FROM users GROUP BY role")}
    return render_template("admin/roles.html", counts=counts)


# ------------------------------------------------------------------ departments
@bp.route("/departments", methods=["GET", "POST"])
@role_required("admin")
def departments():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        school = request.form.get("school", "").strip()
        did = request.form.get("id", type=int)
        if not name or not school:
            flash("Department name and school are required.", "danger")
        elif query("SELECT 1 FROM departments WHERE name=? AND id != ?", (name, did or 0), one=True):
            flash("A department with that name already exists.", "danger")
        elif did:
            execute("UPDATE departments SET name=?, school=? WHERE id=?", (name, school, did))
            log_action("DEPARTMENT_UPDATED", name)
            flash("Department updated.", "success")
        else:
            execute("INSERT INTO departments (name, school) VALUES (?,?)", (name, school))
            log_action("DEPARTMENT_ADDED", name)
            flash("Department added.", "success")
        return redirect(url_for("admin.departments"))
    rows = query("""SELECT d.*, (SELECT COUNT(*) FROM users WHERE department_id=d.id) AS users,
                    (SELECT COUNT(*) FROM projects WHERE department_id=d.id) AS projects
                    FROM departments d ORDER BY school, name""")
    return render_template("admin/departments.html", rows=rows, edit_id=request.args.get("edit", type=int))


@bp.route("/departments/<int:did>/delete", methods=["POST"])
@role_required("admin")
def delete_department(did):
    d = query("""SELECT d.*, (SELECT COUNT(*) FROM users WHERE department_id=d.id) +
                 (SELECT COUNT(*) FROM projects WHERE department_id=d.id) AS used FROM departments d WHERE id=?""",
              (did,), one=True)
    if not d:
        abort(404)
    if d["used"]:
        flash("This department has users or projects and cannot be deleted.", "warning")
    else:
        execute("DELETE FROM departments WHERE id=?", (did,))
        log_action("DEPARTMENT_DELETED", d["name"])
        flash("Department deleted.", "success")
    return redirect(url_for("admin.departments"))


# ------------------------------------------------------------------ audit logs
@bp.route("/logs")
@role_required("admin")
def logs():
    page = max(request.args.get("page", 1, type=int), 1)
    action = request.args.get("action", "")
    q = request.args.get("q", "").strip()
    where, params = " WHERE 1=1", []
    if action:
        where += " AND l.action=?"
        params.append(action)
    if q:
        where += " AND (l.details LIKE ? OR u.full_name LIKE ?)"
        params += [f"%{q}%"] * 2
    per = 50
    total = query("SELECT COUNT(*) c FROM audit_logs l LEFT JOIN users u ON u.id=l.user_id" + where,
                  tuple(params), one=True)["c"]
    rows = query("SELECT l.*, u.full_name, u.role FROM audit_logs l LEFT JOIN users u ON u.id=l.user_id" + where +
                 " ORDER BY l.id DESC LIMIT ? OFFSET ?", tuple(params) + (per, (page - 1) * per))
    actions = [r["action"] for r in query("SELECT DISTINCT action FROM audit_logs ORDER BY action")]
    return render_template("admin/logs.html", rows=rows, page=page, pages=max((total + per - 1) // per, 1),
                           total=total, actions=actions, args=request.args)


# ------------------------------------------------------------------ backup & recovery (NFR10)
def _list_backups():
    folder = current_app.config["BACKUP_FOLDER"]
    items = []
    for name in sorted(os.listdir(folder), reverse=True):
        if name.endswith(".zip"):
            st = os.stat(os.path.join(folder, name))
            items.append({"name": name, "size": st.st_size,
                          "created": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")})
    return items


def create_backup_file(app):
    """Create a consistent ZIP backup containing the database and all uploaded documents."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = app.config["BACKUP_FOLDER"]
    tmp_db = os.path.join(folder, f"_tmp_{stamp}.sqlite3")
    src = sqlite3.connect(app.config["DATABASE"])
    dst = sqlite3.connect(tmp_db)
    src.backup(dst)  # safe online copy
    dst.close()
    src.close()
    name = f"rms_backup_{stamp}.zip"
    with zipfile.ZipFile(os.path.join(folder, name), "w", zipfile.ZIP_DEFLATED) as z:
        z.write(tmp_db, "rms.sqlite3")
        up = app.config["UPLOAD_FOLDER"]
        for f in os.listdir(up):
            z.write(os.path.join(up, f), f"uploads/{f}")
    os.remove(tmp_db)
    return name


@bp.route("/backups", methods=["GET", "POST"])
@role_required("admin")
def backups():
    if request.method == "POST":
        name = create_backup_file(current_app)
        log_action("BACKUP_CREATED", name)
        flash(f"Backup created: {name}", "success")
        return redirect(url_for("admin.backups"))
    return render_template("admin/backups.html", rows=_list_backups())


@bp.route("/backups/<name>")
@role_required("admin")
def download_backup(name):
    if name not in [b["name"] for b in _list_backups()]:
        abort(404)
    log_action("BACKUP_DOWNLOADED", name)
    return send_from_directory(current_app.config["BACKUP_FOLDER"], name, as_attachment=True)


@bp.route("/backups/<name>/delete", methods=["POST"])
@role_required("admin")
def delete_backup(name):
    if name not in [b["name"] for b in _list_backups()]:
        abort(404)
    os.remove(os.path.join(current_app.config["BACKUP_FOLDER"], name))
    log_action("BACKUP_DELETED", name)
    flash("Backup deleted.", "success")
    return redirect(url_for("admin.backups"))
