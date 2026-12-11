"""Bugema University Research Management System - Flask application factory."""
import os
import secrets
from datetime import datetime

from flask import Flask, g, render_template, request

from . import db as dbmod
from .utils import (ROLES, STAGES, SUBMISSION_STAGES, check_csrf, csrf_token, human_size,
                    load_logged_in_user, stage_progress)


def _secret_key(instance_path):
    key_file = os.path.join(instance_path, "secret_key.txt")
    if os.path.exists(key_file):
        with open(key_file, encoding="utf-8") as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(key_file, "w", encoding="utf-8") as f:
        f.write(key)
    return key


def create_app(test_config=None):
    # Project layout:
    #   backend/   <- this Python package (server logic)
    #   frontend/  <- templates + static assets
    #   instance/  <- database, uploads, backups (created at runtime)
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    app = Flask(
        __name__,
        instance_path=os.path.join(project_root, "instance"),
        instance_relative_config=True,
        template_folder=os.path.join(project_root, "frontend", "templates"),
        static_folder=os.path.join(project_root, "frontend", "static"),
    )
    os.makedirs(app.instance_path, exist_ok=True)

    app.config.update(
        SECRET_KEY=os.environ.get("RMS_SECRET_KEY") or _secret_key(app.instance_path),
        DATABASE=os.environ.get("RMS_DATABASE") or os.path.join(app.instance_path, "rms.sqlite3"),
        UPLOAD_FOLDER=os.environ.get("RMS_UPLOAD_FOLDER") or os.path.join(app.instance_path, "uploads"),
        BACKUP_FOLDER=os.environ.get("RMS_BACKUP_FOLDER") or os.path.join(app.instance_path, "backups"),
        MAX_CONTENT_LENGTH=25 * 1024 * 1024,  # 25 MB per upload
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
        UNIVERSITY_NAME="Bugema University",
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["BACKUP_FOLDER"], exist_ok=True)

    dbmod.init_app(app)
    if not os.path.exists(app.config["DATABASE"]):
        dbmod.init_schema(app.config["DATABASE"])
        from .seed import seed_minimal
        seed_minimal(app.config["DATABASE"])

    @app.before_request
    def _before():
        load_logged_in_user()
        check_csrf()
        g.unread = 0
        if g.user is not None:
            row = dbmod.query("SELECT COUNT(*) c FROM notifications WHERE user_id=? AND is_read=0",
                              (g.user["id"],), one=True)
            g.unread = row["c"]

    @app.context_processor
    def _inject():
        return dict(csrf_token=csrf_token, ROLES=ROLES, STAGES=STAGES,
                    SUBMISSION_STAGES=SUBMISSION_STAGES,
                    stage_progress=stage_progress, human_size=human_size,
                    now=datetime.now())

    @app.template_filter("dt")
    def _fmt_dt(value, fmt="%d %b %Y, %H:%M"):
        if not value:
            return "-"
        try:
            return datetime.fromisoformat(str(value)).strftime(fmt)
        except ValueError:
            return value

    @app.template_filter("d")
    def _fmt_d(value):
        return _fmt_dt(value, "%d %b %Y")

    @app.template_filter("badge")
    def _badge(status):
        s = (status or "").lower()
        if s in ("approved", "completed", "submitted ✓", "pass", "active"):
            return "ok"
        if s in ("corrections required", "pending", "assigned", "under review", "examination"):
            return "warn"
        if s in ("rejected", "fail", "inactive", "overdue"):
            return "bad"
        return "info"

    from . import admin, auth, coordinator, examiner, main, student, supervisor
    for bp in (auth.bp, main.bp, student.bp, supervisor.bp, coordinator.bp, examiner.bp, admin.bp):
        app.register_blueprint(bp)

    @app.errorhandler(403)
    def _403(e):
        return render_template("error.html", code=403, title="Access denied",
                               message="You do not have permission to view this page."), 403

    @app.errorhandler(404)
    def _404(e):
        return render_template("error.html", code=404, title="Page not found",
                               message="The page or record you requested does not exist."), 404

    @app.errorhandler(400)
    def _400(e):
        return render_template("error.html", code=400, title="Bad request",
                               message=getattr(e, "description", "Bad request.")), 400

    @app.errorhandler(413)
    def _413(e):
        return render_template("error.html", code=413, title="File too large",
                               message="Uploaded files must be 25 MB or smaller."), 413

    return app
