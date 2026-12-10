"""
Bugema University Research Management System
--------------------------------------------
Start the system:              python run.py
Load demonstration data:       python run.py --demo      (WARNING: replaces all existing data)
Start with an empty system:    python run.py --reset     (WARNING: replaces all existing data)
Create a backup:               python run.py --backup
Restore from a backup:         python run.py --restore instance/backups/rms_backup_XXXX.zip
Change the port:               python run.py --port 8080
"""
import argparse
import os
import shutil
import sys
import zipfile

from backend import create_app
from backend.db import init_schema


def wipe(app):
    if os.path.exists(app.config["DATABASE"]):
        os.remove(app.config["DATABASE"])
    for f in os.listdir(app.config["UPLOAD_FOLDER"]):
        os.remove(os.path.join(app.config["UPLOAD_FOLDER"], f))
    init_schema(app.config["DATABASE"])


def main():
    ap = argparse.ArgumentParser(description="Bugema University Research Management System")
    ap.add_argument("--demo", action="store_true", help="reset and load demonstration data")
    ap.add_argument("--reset", action="store_true", help="reset to an empty system (admin account only)")
    ap.add_argument("--backup", action="store_true", help="create a backup and exit")
    ap.add_argument("--restore", metavar="ZIP", help="restore database and documents from a backup ZIP")
    ap.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to allow other computers on the network")
    ap.add_argument("--port", type=int, default=5000)
    ap.add_argument("--no-server", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    app = create_app()

    if args.demo or args.reset:
        wipe(app)
        if args.demo:
            from backend.seed import seed_demo
            seed_demo(app.config["DATABASE"], app.config["UPLOAD_FOLDER"])
            print("Demonstration data loaded.")
        else:
            from backend.seed import seed_minimal
            seed_minimal(app.config["DATABASE"])
            print("System reset. Only the administrator account exists.")

    if args.backup:
        from backend.admin import create_backup_file
        name = create_backup_file(app)
        print("Backup created:", os.path.join(app.config["BACKUP_FOLDER"], name))
        return

    if args.restore:
        if not os.path.exists(args.restore):
            sys.exit(f"Backup file not found: {args.restore}")
        with zipfile.ZipFile(args.restore) as z:
            names = z.namelist()
            if "rms.sqlite3" not in names:
                sys.exit("This is not a valid RMS backup file.")
            wipe(app)
            with z.open("rms.sqlite3") as src, open(app.config["DATABASE"], "wb") as dst:
                shutil.copyfileobj(src, dst)
            for n in names:
                if n.startswith("uploads/") and not n.endswith("/"):
                    target = os.path.join(app.config["UPLOAD_FOLDER"], os.path.basename(n))
                    with z.open(n) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        print("Restore complete.")
        return

    if args.no_server:
        return

    print("=" * 64)
    print(" Bugema University Research Management System")
    print(f" Open your browser at:  http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}")
    print(" Default admin login:   admin@bugema.ac.ug  /  Admin@123")
    print(" Press CTRL+C to stop the server.")
    print("=" * 64)
    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
