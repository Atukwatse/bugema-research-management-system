"""Authentication: register account, login, logout, manage profile (FR17, NFR01)."""
import re

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import execute, query
from .utils import log_action, login_required

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def password_problem(pw):
    if len(pw) < 8:
        return "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Password must contain both letters and numbers."
    return None


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("main.dashboard"))
    departments = query("SELECT * FROM departments ORDER BY school, name")
    form = request.form
    if request.method == "POST":
        name = form.get("full_name", "").strip()
        email = form.get("email", "").strip().lower()
        reg = form.get("id_number", "").strip()
        dep = form.get("department_id") or None
        programme = form.get("programme", "").strip()
        year = form.get("year_of_study", "").strip()
        phone = form.get("phone", "").strip()
        pw, pw2 = form.get("password", ""), form.get("confirm_password", "")
        error = None
        if not name or not email or not reg or not dep:
            error = "Full name, email, registration number and department are required."
        elif not EMAIL_RE.match(email):
            error = "Please enter a valid email address."
        elif pw != pw2:
            error = "Passwords do not match."
        else:
            error = password_problem(pw)
        if not error and query("SELECT 1 FROM users WHERE email=?", (email,), one=True):
            error = "An account with that email already exists."
        if not error and query("SELECT 1 FROM users WHERE id_number=?", (reg,), one=True):
            error = "An account with that registration number already exists."
        if error:
            flash(error, "danger")
        else:
            uid = execute("""INSERT INTO users (full_name,email,password_hash,role,id_number,department_id,programme,
                             year_of_study,phone) VALUES (?,?,?,?,?,?,?,?,?)""",
                          (name, email, generate_password_hash(pw), "student", reg, dep, programme, year, phone))
            execute("INSERT INTO audit_logs (user_id, action, details, ip_address) VALUES (?,?,?,?)",
                    (uid, "REGISTER", f"Student account created: {email}", request.remote_addr))
            flash("Account created successfully. You can now log in.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/register.html", departments=departments, form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        # Trim stray spaces/newlines that sneak in when a password is copied or pasted.
        pw = request.form.get("password", "").strip()
        user = query("SELECT * FROM users WHERE email=?", (email,), one=True)
        if user is None or not check_password_hash(user["password_hash"], pw):
            execute("INSERT INTO audit_logs (user_id, action, details, ip_address) VALUES (?,?,?,?)",
                    (user["id"] if user else None, "LOGIN_FAILED", f"Failed login for {email}", request.remote_addr))
            flash("Incorrect email or password.", "danger")
        elif not user["is_active"]:
            flash("Your account has been deactivated. Contact the system administrator.", "danger")
        else:
            csrf = session.get("_csrf")
            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            if csrf:
                session["_csrf"] = csrf
            execute("UPDATE users SET last_login=datetime('now','localtime') WHERE id=?", (user["id"],))
            execute("INSERT INTO audit_logs (user_id, action, details, ip_address) VALUES (?,?,?,?)",
                    (user["id"], "LOGIN", "User logged in", request.remote_addr))
            nxt = request.args.get("next")
            if nxt and nxt.startswith("/") and not nxt.startswith("//"):
                return redirect(nxt)
            return redirect(url_for("main.dashboard"))
    return render_template("auth/login.html")


@bp.route("/logout", methods=["POST", "GET"])
def logout():
    if g.user:
        log_action("LOGOUT", "User logged out")
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "details":
            name = request.form.get("full_name", "").strip()
            phone = request.form.get("phone", "").strip()
            programme = request.form.get("programme", "").strip()
            year = request.form.get("year_of_study", "").strip()
            if not name:
                flash("Name cannot be empty.", "danger")
            else:
                execute("UPDATE users SET full_name=?, phone=?, programme=?, year_of_study=? WHERE id=?",
                        (name, phone, programme or g.user["programme"], year or g.user["year_of_study"], g.user["id"]))
                log_action("PROFILE_UPDATE", "Updated profile details")
                flash("Profile updated.", "success")
        elif action == "password":
            cur_pw = request.form.get("current_password", "")
            new, new2 = request.form.get("new_password", ""), request.form.get("confirm_password", "")
            if not check_password_hash(g.user["password_hash"], cur_pw):
                flash("Current password is incorrect.", "danger")
            elif new != new2:
                flash("New passwords do not match.", "danger")
            elif password_problem(new):
                flash(password_problem(new), "danger")
            else:
                execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new), g.user["id"]))
                log_action("PASSWORD_CHANGE", "Changed own password")
                flash("Password changed successfully.", "success")
        return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html")
