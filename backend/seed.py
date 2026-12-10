"""Initial data and optional demonstration data."""
import os
import sqlite3
import uuid
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

DEPARTMENTS = [
    ("Computing and Information Technology", "School of Science and Technology"),
    ("Mathematics and Statistics", "School of Science and Technology"),
    ("Accounting and Finance", "School of Business"),
    ("Management", "School of Business"),
    ("Education", "School of Education"),
    ("Social Work and Social Administration", "School of Social Sciences"),
    ("Nursing", "School of Health Sciences"),
    ("Theology", "School of Theology"),
]

DEFAULT_ADMIN = ("System Administrator", "admin@bugema.ac.ug", "Admin@123")
DEMO_PASSWORD = "Password@123"


def seed_minimal(db_path):
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    for name, school in DEPARTMENTS:
        cur.execute("INSERT OR IGNORE INTO departments (name, school) VALUES (?,?)", (name, school))
    if not cur.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
        cur.execute("INSERT INTO users (full_name, email, password_hash, role, id_number) VALUES (?,?,?,?,?)",
                    (DEFAULT_ADMIN[0], DEFAULT_ADMIN[1], generate_password_hash(DEFAULT_ADMIN[2]), "admin", "ADM-001"))
    con.commit()
    con.close()


def _pdf_bytes(title, lines):
    """Create a tiny valid single-page PDF so demo downloads open correctly."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    text = ["BT", "/F1 18 Tf", "60 780 Td", f"({esc(title)}) Tj", "/F1 11 Tf"]
    for ln in lines:
        text += ["0 -22 Td", f"({esc(ln)}) Tj"]
    text.append("ET")
    stream = "\n".join(text).encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def seed_demo(db_path, upload_folder):
    """Populate the database with realistic demonstration data (all at different workflow stages)."""
    seed_minimal(db_path)
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = ON")
    cur = con.cursor()
    dept = {n: i for i, n in cur.execute("SELECT id, name FROM departments").fetchall()}
    cit = dept["Computing and Information Technology"]
    acc = dept["Accounting and Finance"]
    pw = generate_password_hash(DEMO_PASSWORD)
    now = datetime.now()

    def ts(days_ago, hours=0):
        return (now - timedelta(days=days_ago, hours=hours)).strftime("%Y-%m-%d %H:%M:%S")

    def user(name, email, role, idn, dep=None, prog=None, year=None, phone=None):
        cur.execute("""INSERT INTO users (full_name,email,password_hash,role,id_number,department_id,programme,
                       year_of_study,phone,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (name, email, pw, role, idn, dep, prog, year, phone, ts(120)))
        return cur.lastrowid

    coord = user("Dr. Grace Namuli", "coordinator@bugema.ac.ug", "coordinator", "STF-2101", cit, phone="+256 772 000101")
    user("Mr. Paul Kato", "coordinator.acc@bugema.ac.ug", "coordinator", "STF-2102", acc)
    sup1 = user("Dr. Samuel Okello", "supervisor@bugema.ac.ug", "supervisor", "STF-3101", cit, phone="+256 772 000201")
    sup2 = user("Ms. Ruth Nakato", "r.nakato@bugema.ac.ug", "supervisor", "STF-3102", cit)
    sup3 = user("Mr. Isaac Mugisha", "i.mugisha@bugema.ac.ug", "supervisor", "STF-3103", acc)
    ex1 = user("Prof. Daniel Ssempijja", "examiner@bugema.ac.ug", "examiner", "STF-4101", cit)
    ex2 = user("Dr. Esther Achieng", "e.achieng@bugema.ac.ug", "examiner", "STF-4102", cit)

    prog = "Bachelor of Science in Computer Science"
    students = [
        ("Brian Ouma", "student@bugema.ac.ug", "21/BCS/BU/R/0001"),
        ("Joan Nansubuga", "j.nansubuga@bugema.ac.ug", "21/BCS/BU/R/0002"),
        ("Moses Tumusiime", "m.tumusiime@bugema.ac.ug", "21/BCS/BU/R/0003"),
        ("Sarah Akello", "s.akello@bugema.ac.ug", "21/BIT/BU/R/0004"),
        ("Peter Wasswa", "p.wasswa@bugema.ac.ug", "21/BIT/BU/R/0005"),
        ("Esther Nabirye", "e.nabirye@bugema.ac.ug", "21/BCS/BU/R/0006"),
        ("David Lubega", "d.lubega@bugema.ac.ug", "21/BIT/BU/R/0007"),
    ]
    sid = [user(n, e, "student", r, cit, prog, "Year 3", "+256 700 00000" + str(i)) for i, (n, e, r) in enumerate(students)]
    acc_student = user("Florence Atim", "f.atim@bugema.ac.ug", "student", "21/BAF/BU/R/0101", acc,
                       "Bachelor of Accounting and Finance", "Year 3")

    def project(student, title, problem, objectives, keywords, topic_status, stage, supervisor, dep=cit,
                created=60, comment=None):
        cur.execute("""INSERT INTO projects (student_id, department_id, supervisor_id, title, problem, objectives,
                       keywords, topic_status, topic_comment, stage, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (student, dep, supervisor, title, problem, objectives, keywords, topic_status, comment, stage,
                     ts(created), ts(max(created - 10, 0))))
        return cur.lastrowid

    def submit(pid, stage, version, status, days, notes, reviewer=None, comment=None, decision=None):
        stored = f"{uuid.uuid4().hex}.pdf"
        original = f"{stage.replace(' ', '_')}_v{version}.pdf"
        data = _pdf_bytes(f"{stage} - Version {version}",
                          ["Bugema University - Research Management System",
                           "Demonstration document generated with sample data.", notes or ""])
        with open(os.path.join(upload_folder, stored), "wb") as f:
            f.write(data)
        reviewed = ts(days - 2) if status not in ("Submitted",) else None
        cur.execute("""INSERT INTO submissions (project_id, stage, version, notes, original_name, stored_name,
                       file_size, status, submitted_at, reviewed_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (pid, stage, version, notes, original, stored, len(data), status, ts(days), reviewed))
        sub_id = cur.lastrowid
        if comment:
            cur.execute("INSERT INTO feedback (submission_id, author_id, comment, decision, created_at) VALUES (?,?,?,?,?)",
                        (sub_id, reviewer, comment, decision, ts(days - 2)))
        return sub_id

    # 1. Pending topic (awaiting coordinator approval)
    project(sid[6], "A Mobile-Based Attendance Tracking System for Bugema University Lecturers",
            "Attendance is recorded on paper and is easily lost or falsified.",
            "To design and implement a mobile attendance system using QR codes.", "attendance, mobile, QR codes",
            "Pending", "Topic", None, created=3)

    # 2. Approved topic, no supervisor yet
    project(sid[5], "Machine Learning Model for Predicting Student Dropout in Ugandan Universities",
            "Universities identify at-risk students too late to intervene.",
            "To build and evaluate a dropout prediction model.", "machine learning, retention",
            "Approved", "Proposal", None, created=8, comment="Good topic. Narrow the scope to one university.")

    # 3. Proposal with corrections required, then resubmitted
    p3 = project(sid[0], "Design and Development of a Research Management System for Bugema University",
                 "Research activities are managed manually, causing delays, lost documents and poor tracking.",
                 "1) Analyse current research management. 2) Design a centralized system. 3) Implement and test it.",
                 "research management, workflow, web application", "Approved", "Proposal", sup1, created=45,
                 comment="Approved. Relevant and well scoped.")
    submit(p3, "Proposal", 1, "Corrections Required", 20, "First draft of chapters 1-3.", sup1,
           "Chapter 2 needs more recent literature (2020 onwards). Rewrite the problem statement with evidence "
           "and align objectives with the methodology.", "Corrections Required")
    submit(p3, "Proposal", 2, "Submitted", 2, "Corrected proposal: updated literature review and objectives.")

    # 4. In data collection, proposal approved
    p4 = project(sid[1], "E-Waste Management Practices Among ICT Users in Luweero District",
                 "Improper disposal of electronic waste poses health and environmental risks.",
                 "To assess awareness and practices of e-waste disposal.", "e-waste, ICT, environment",
                 "Approved", "Data Collection", sup1, created=70)
    submit(p4, "Proposal", 1, "Approved", 30, "Full proposal.", sup1,
           "Well written. Proceed to data collection. Pre-test the questionnaire first.", "Approved")
    submit(p4, "Data Collection", 1, "Under Review", 4, "Data collection tools and pilot results.")

    # 5. Report writing
    p5 = project(sid[2], "Adoption of Mobile Money Services Among Small Businesses in Bombo Town",
                 "Many small businesses still rely on cash, limiting growth.",
                 "To examine factors influencing mobile money adoption.", "mobile money, SMEs, adoption",
                 "Approved", "Report Writing", sup2, created=90)
    submit(p5, "Proposal", 1, "Approved", 60, "Proposal.", sup2, "Approved.", "Approved")
    submit(p5, "Data Collection", 1, "Approved", 35, "Collected data and analysis plan.", sup2,
           "Data is adequate. Proceed to report writing.", "Approved")

    # 6. In examination (final submission approved, examiners assigned)
    p6 = project(sid[3], "Web-Based Library Management System for Secondary Schools in Wakiso",
                 "School libraries track books manually, leading to losses.",
                 "To develop a web-based library management system.", "library, web system",
                 "Approved", "Examination", sup2, created=110)
    for i, st in enumerate(SUBMISSION_STAGES_DEMO):
        submit(p6, st, 1, "Approved", 90 - i * 20, f"{st} document.", sup2, "Approved. Good work.", "Approved")
    cur.execute("INSERT INTO evaluations (project_id, examiner_id, status, assigned_at) VALUES (?,?,?,?)",
                (p6, ex1, "Assigned", ts(5)))

    # 7. Completed with results
    p7 = project(sid[4], "Network Security Awareness Among University Staff: A Case of Bugema University",
                 "Staff are frequent targets of phishing attacks.",
                 "To assess network security awareness and propose training.", "cyber security, awareness",
                 "Approved", "Completed", sup1, created=150)
    for i, st in enumerate(SUBMISSION_STAGES_DEMO):
        submit(p7, st, 1, "Approved", 130 - i * 25, f"{st} document.", sup1, "Approved.", "Approved")
    cur.execute("""INSERT INTO evaluations (project_id, examiner_id, score, grade, recommendation, comments, status,
                   assigned_at, submitted_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                (p7, ex1, 78, "B+", "Pass with minor corrections",
                 "Well researched. Improve the discussion of findings.", "Submitted", ts(25), ts(12)))
    cur.execute("""INSERT INTO evaluations (project_id, examiner_id, score, grade, recommendation, comments, status,
                   assigned_at, submitted_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                (p7, ex2, 82, "A", "Pass", "Excellent methodology and clear recommendations.", "Submitted", ts(25), ts(10)))
    cur.execute("UPDATE projects SET final_score=80, final_grade='A', final_remark='Pass with minor corrections', "
                "completed_at=? WHERE id=?", (ts(10), p7))

    # 8. Accounting department project
    p8 = project(acc_student, "Effect of Internal Controls on Financial Performance of SACCOs in Luweero",
                 "SACCOs suffer losses due to weak internal controls.",
                 "To establish the relationship between internal controls and performance.", "internal controls, SACCOs",
                 "Approved", "Proposal", sup3, dep=acc, created=30)
    submit(p8, "Proposal", 1, "Submitted", 5, "Draft proposal.")

    # Deadlines
    for stage, title, days in [("Proposal", "Submission of research proposals", 14),
                               ("Data Collection", "Data collection completion", 45),
                               ("Report Writing", "Draft report submission", 75),
                               ("Final Submission", "Final research report submission", 100)]:
        cur.execute("INSERT INTO deadlines (department_id, stage, title, due_date, created_by) VALUES (?,?,?,?,?)",
                    (None if stage == "Final Submission" else cit, stage, title,
                     (now + timedelta(days=days)).strftime("%Y-%m-%d"), coord))

    # Notifications
    for uid, msg, link in [
        (sid[0], "Your supervisor requested corrections on your Proposal (v1).", f"/projects/{p3}"),
        (sup1, "Brian Ouma submitted Proposal version 2.", f"/projects/{p3}"),
        (coord, "New research topic awaiting approval from David Lubega.", "/coordinator/topics"),
        (ex1, "You have been assigned to examine a research project.", "/examiner/"),
    ]:
        cur.execute("INSERT INTO notifications (user_id, message, link) VALUES (?,?,?)", (uid, msg, link))

    cur.execute("INSERT INTO audit_logs (user_id, action, details) VALUES (NULL, 'SEED', 'Demonstration data loaded')")
    con.commit()
    con.close()


SUBMISSION_STAGES_DEMO = ["Proposal", "Data Collection", "Report Writing", "Final Submission"]
