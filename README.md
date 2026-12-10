# Bugema University — Research Management System (RMS)

A web-based system for managing undergraduate research projects at Bugema University, from topic proposal to
final examination results. Built with **Python Flask + SQLite**.

---

## 1. Quick start (Windows)

1. Install **Python 3.9 or newer** from <https://www.python.org/downloads/>
   (tick **"Add Python to PATH"** during installation).
2. Extract this folder, e.g. to `C:\bugema_rms`.
3. Double-click **`LOAD_DEMO_DATA.bat`** (optional — fills the system with sample users and projects).
4. Double-click **`START_SYSTEM.bat`**.
5. Open your browser at **<http://localhost:5000>**

The first start installs Flask automatically (internet needed once).

### Mac / Linux
```bash
cd bugema_rms
pip install -r requirements.txt
python3 run.py --demo      # optional: load demonstration data
python3 run.py             # start the system
```

### Login accounts

| Role | Email | Password |
|---|---|---|
| System Administrator | admin@bugema.ac.ug | Admin@123 |
| Student / Researcher *(demo)* | student@bugema.ac.ug | Password@123 |
| Research Supervisor *(demo)* | supervisor@bugema.ac.ug | Password@123 |
| Dept. Research Coordinator *(demo)* | coordinator@bugema.ac.ug | Password@123 |
| Examiner *(demo)* | examiner@bugema.ac.ug | Password@123 |

All other demo users also use `Password@123`. **Change the admin password after first login** (My Profile).

---

## 2. Commands

| Command | What it does |
|---|---|
| `python run.py` | Start the system on http://localhost:5000 |
| `python run.py --host 0.0.0.0` | Allow other computers on the network to connect (use the server's IP address) |
| `python run.py --port 8080` | Use a different port |
| `python run.py --demo` | **Erase everything** and load demonstration data |
| `python run.py --reset` | **Erase everything** and start empty (admin account only) |
| `python run.py --backup` | Create a backup ZIP in `instance/backups/` |
| `python run.py --restore FILE.zip` | Restore the database and documents from a backup |

---

## 3. How the system implements the design

### Research workflow (activity diagram / slide 19)

1. **Student** registers an account and proposes a research topic.
2. **Coordinator** approves the topic — or rejects it with comments, and the student revises and resubmits.
3. **Coordinator** assigns a supervisor (workload of each supervisor is shown).
4. **Student** uploads the proposal (PDF, Word, etc.).
5. **Supervisor** opens it → status automatically becomes *Under Review*.
6. **Supervisor** writes feedback and chooses: *Request corrections*, *Approve*, *Reject* or *Comment only*.
7. **Student** makes corrections and submits a new version (all versions are kept).
8. **Supervisor** approves → the project automatically moves to the next stage.
9. Stages: **Topic → Proposal → Data Collection → Report Writing → Final Submission → Examination → Completed**.
10. Progress is tracked on every dashboard (progress stepper and percentage).
11. When the **Final Submission** is approved, the coordinator is notified to assign examiner(s).
12. **Examiner(s)** download the approved documents and submit score, recommendation and comments.
13. When all examiners have submitted, the final score (average), grade and result are published and the
    student, supervisor and coordinator are notified. The **student** can view the final results.

Submission status follows the traceability design: **Submitted → Under Review → Corrections Required → Approved**.

### Functional requirements

| ID | Requirement | Where in the system |
|---|---|---|
| FR01 | Students create/register a research project | Student → Research Topic |
| FR02 | Submit research documents electronically | Student → Submit Document |
| FR03 | View submission status | Student dashboard (status pipeline), Submission History |
| FR04 | View supervisor feedback | Student dashboard, project page |
| FR05 | Track research progress | Progress stepper on dashboard and project page |
| FR06 | Supervisors view assigned students | Supervisor → My Students |
| FR07 | Access submitted documents | Supervisor → Review (open / download) |
| FR08 | Provide feedback | Supervisor → Review → Provide feedback |
| FR09 | Approve or request corrections | Supervisor → Review → Decision |
| FR10 | Keep submission history | Every version stored; version history on review & project pages |
| FR11 | Coordinators register & manage projects | Coordinator → Research Projects / Register project / Edit |
| FR12 | Assign supervisors | Project page → Assign supervisor |
| FR13 | Monitor research projects | Coordinator dashboard (stats, stage charts, "Needs your attention") |
| FR14 | View submission status | Coordinator → Submissions |
| FR15 | Generate progress reports | Coordinator → Reports (4 reports; print/PDF and Excel CSV download) |
| FR16 | Notifications | Automatic notifications on every workflow event; Send Notification; deadline alerts |
| FR17 | Role-based login | Login page; each role has its own menu and dashboard |
| FR18 | Admin creates, modifies, deactivates accounts | Admin → Users & Accounts |
| FR19 | Examiners access assigned research | Examiner dashboard |
| FR20 | Examiners submit evaluations | Examiner → Evaluate |

### Non-functional requirements

| ID | How it is met |
|---|---|
| NFR01 Security | Login required for all pages; passwords hashed (Werkzeug PBKDF2/scrypt); CSRF tokens on every form; HTTP-only session cookies; 8-hour sessions |
| NFR02 Role-based access | Every page checks the user's role; students see only their own project, supervisors only their students, coordinators only their department, examiners only assigned projects |
| NFR03 Performance | Indexed SQLite database; lightweight pages with no external libraries |
| NFR04 Availability | Runs on any Windows/Mac/Linux computer or server; works offline on a local network |
| NFR05 Usability | Simple dashboards per role, clear status colours, mobile-friendly layout |
| NFR06 Reliability | Every version of every document kept; files stored with unique names so nothing is overwritten |
| NFR07 Maintainability | Modular code: one Python module per role (blueprints) |
| NFR08 Scalability | Department-based data; SQLite can be swapped for MySQL/PostgreSQL if needed |
| NFR09 Data privacy | Documents are downloaded through access-checked links only; never served publicly |
| NFR10 Backup & recovery | Admin → Backup & Recovery (one-click ZIP of database + documents); `--restore` command |

### Data stores (DFD)

| DFD store | Database table |
|---|---|
| Users list / Supervisors | `users` (with `role`) |
| Research projects | `projects` |
| Research submissions | `submissions` |
| Feedback details | `feedback` |
| Examination records / Evaluations | `evaluations` |
| System logs / audit trails | `audit_logs` |
| — | `departments`, `notifications`, `deadlines` |

Grading scale used: A 80–100, B+ 75–79, B 70–74, C+ 65–69, C 60–64, D+ 55–59, D 50–54, F below 50
(edit `score_to_grade` in `backend/utils.py` to change it).

---

## 4. Project structure

```
bugema_rms/
├── run.py                  # start / demo / reset / backup / restore
├── requirements.txt        # Flask
├── START_SYSTEM.bat        # Windows: start the system
├── LOAD_DEMO_DATA.bat      # Windows: load sample data
├── backend/                # SERVER — all Python logic
│   ├── __init__.py         # application setup (points at frontend/ + instance/)
│   ├── schema.sql          # database tables
│   ├── db.py               # database helpers
│   ├── utils.py            # roles, stages, security, notifications, grading
│   ├── seed.py             # departments, admin account, demo data
│   ├── auth.py             # register, login, logout, profile
│   ├── main.py             # dashboards, project page, downloads, notifications
│   ├── student.py          # student module
│   ├── supervisor.py       # supervisor module
│   ├── coordinator.py      # coordinator module + reports
│   ├── examiner.py         # examiner module
│   └── admin.py            # users, roles, departments, logs, backups
├── frontend/               # UI — everything the browser sees
│   ├── templates/          # Jinja2 HTML pages
│   └── static/             # CSS and JavaScript
└── instance/               # created automatically: database, uploads, backups
```

---

## 5. Deployment notes

- To let others on the campus network use it, run `python run.py --host 0.0.0.0` and open
  `http://<server-ip>:5000` from other computers. Allow port 5000 through the Windows firewall.
- For production use, run behind a proper WSGI server, e.g. `pip install waitress` then
  `waitress-serve --port=5000 --call rms:create_app`.
- Keep the `instance/` folder safe — it holds the database, all uploaded documents and the secret key.
- Schedule `python run.py --backup` daily using Windows Task Scheduler.
