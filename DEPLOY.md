# Deploying Bugema RMS (Flask + SQLite)

The app stores its data in **real files**:

| Data | Location | Environment variable |
|---|---|---|
| Database | `instance/rms.sqlite3` | `RMS_DATABASE` |
| Uploads | `instance/uploads/` | `RMS_UPLOAD_FOLDER` |
| Backups | `instance/backups/` | `RMS_BACKUP_FOLDER` |
| Session key | `instance/secret_key.txt` | `RMS_SECRET_KEY` |

Any host that gives you **a normal filesystem** works. Serverless platforms (Vercel,
Netlify Functions, AWS Lambda) do **not**, because their filesystem is read-only or
throwaway.

`wsgi.py` is the production entry point (`gunicorn wsgi:app`).

---

## Option A — PythonAnywhere (recommended, free, data persists)

1. Create a free **Beginner** account at <https://www.pythonanywhere.com>.
2. Open a **Bash console** and get the code:
   ```bash
   git clone https://github.com/<your-user>/bugema-research-management-system.git
   cd bugema-research-management-system
   ```
   (Private repo? Use `https://<token>@github.com/...` or upload a ZIP via the Files tab.)
3. Install dependencies into a virtualenv:
   ```bash
   mkvirtualenv --python=/usr/bin/python3.10 rmsenv
   pip install -r requirements.txt
   ```
4. **Web** tab → **Add a new web app** → **Manual configuration** → **Python 3.10**.
5. Set:
   - **Source code**: `/home/<user>/bugema-research-management-system`
   - **Virtualenv**: `/home/<user>/.virtualenvs/rmsenv`
6. Edit the **WSGI configuration file** (link on the Web tab), replace its contents with:
   ```python
   import sys
   project_home = '/home/<user>/bugema-research-management-system'
   if project_home not in sys.path:
       sys.path.insert(0, project_home)
   from wsgi import app as application
   ```
7. **Static files** section on the Web tab:
   - URL `/static/` → Directory `/home/<user>/bugema-research-management-system/frontend/static`
8. Optional — load demo data (once):
   ```bash
   cd /home/<user>/bugema-research-management-system
   workon rmsenv
   python run.py --demo --no-server
   ```
9. Click **Reload**. Your site: `https://<user>.pythonanywhere.com`

Free tier note: click “Run until 3 months from today” periodically, and log in once
every 3 months to keep the app alive.

---

## Option B — Render (free demo; data resets)

1. Push the repo to GitHub (already done).
2. <https://render.com> → **New** → **Web Service** → connect GitHub → pick the repo.
3. Settings:
   - **Runtime**: Python
   - **Build command**: `pip install -r requirements.txt`
   - **Start command**: `gunicorn wsgi:app --bind 0.0.0.0:$PORT`
   - **Instance type**: Free
4. Add an environment variable `RMS_SECRET_KEY` (any long random string).
5. **Create Web Service** → wait for the build → open the `.onrender.com` URL.

`render.yaml` in the repo lets you use **New → Blueprint** instead of step 3–4.

⚠️ **Free plan**: the disk is ephemeral, so the SQLite database and uploaded files
are wiped on every deploy/restart. For persistence, add a **Disk** (paid) mounted at
`/var/data` and set `RMS_DATABASE=/var/data/rms.sqlite3`,
`RMS_UPLOAD_FOLDER=/var/data/uploads`, `RMS_BACKUP_FOLDER=/var/data/backups`.

---

## Option C — Vercel — NOT suitable as-is

Vercel runs Python as serverless functions: no persistent disk, no long-running
process, and a read-only filesystem. This app would need:

- the database moved to **Postgres/MySQL** (e.g. Supabase, Neon),
- uploads moved to **object storage** (S3, Cloudflare R2),
- the data layer rewritten from `sqlite3` to an external driver.

That is a rewrite, not a deployment. Use PythonAnywhere or Render.

---

## After deploying (do these)

1. **Change the admin password** (`admin@bugema.ac.ug` / `Admin@123` is public in the README).
2. If you loaded demo data, delete or deactivate the sample users.
3. Set `RMS_SECRET_KEY` to a long random value so sessions survive restarts.
4. Test: register a student, upload a file, supervisor opens it, coordinator assigns.
5. Take a backup from **Admin → Backup & Recovery** before showing it to anyone.

## Local production-style run

```bash
pip install -r requirements.txt
gunicorn wsgi:app --bind 0.0.0.0:8000 --workers 2
```
