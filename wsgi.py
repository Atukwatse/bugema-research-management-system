"""WSGI entry point for production servers (gunicorn / PythonAnywhere / Render).

Usage:
    gunicorn wsgi:app               # Render, VPS, Docker
    # PythonAnywhere: import `app` from this module in the WSGI config file.
"""
import os
import sys

# Make sure the project root (the folder containing backend/ and frontend/) is importable.
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backend import create_app  # noqa: E402

app = create_app()

# Some WSGI servers look for `application`
application = app
