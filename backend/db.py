"""Database helpers (SQLite via Python's built-in sqlite3 module)."""
import os
import sqlite3

from flask import current_app, g


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid


def init_schema(db_path):
    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    con = sqlite3.connect(db_path)
    with open(schema_path, encoding="utf-8") as f:
        con.executescript(f.read())
    con.commit()
    con.close()


def init_app(app):
    app.teardown_appcontext(close_db)
