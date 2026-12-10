-- Bugema University Research Management System
-- SQLite schema (data stores D1-D6 from the DFD)

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS departments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    school      TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- D1 Users list (students, supervisors, coordinators, examiners, administrators)
CREATE TABLE IF NOT EXISTS users (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name      TEXT NOT NULL,
    email          TEXT NOT NULL UNIQUE,
    password_hash  TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('student','supervisor','coordinator','examiner','admin')),
    id_number      TEXT,               -- registration number (students) or staff number
    department_id  INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    programme      TEXT,
    year_of_study  TEXT,
    phone          TEXT,
    is_active      INTEGER NOT NULL DEFAULT 1,
    last_login     TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- D5 Research projects
CREATE TABLE IF NOT EXISTS projects (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    department_id   INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    supervisor_id   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    title           TEXT NOT NULL,
    problem         TEXT,
    objectives      TEXT,
    keywords        TEXT,
    topic_status    TEXT NOT NULL DEFAULT 'Pending'
                    CHECK (topic_status IN ('Pending','Approved','Rejected')),
    topic_comment   TEXT,
    stage           TEXT NOT NULL DEFAULT 'Topic',
    final_score     REAL,
    final_grade     TEXT,
    final_remark    TEXT,
    completed_at    TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- D2 Research submissions (every version is kept = submission history)
CREATE TABLE IF NOT EXISTS submissions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id     INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    stage          TEXT NOT NULL,
    version        INTEGER NOT NULL DEFAULT 1,
    notes          TEXT,
    original_name  TEXT NOT NULL,
    stored_name    TEXT NOT NULL,
    file_size      INTEGER,
    status         TEXT NOT NULL DEFAULT 'Submitted'
                   CHECK (status IN ('Submitted','Under Review','Corrections Required','Approved','Rejected')),
    submitted_at   TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    reviewed_at    TEXT
);

-- D4 Feedback details
CREATE TABLE IF NOT EXISTS feedback (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_id  INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
    author_id      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    comment        TEXT NOT NULL,
    decision       TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- D6 Examination records
CREATE TABLE IF NOT EXISTS evaluations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    examiner_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    score           REAL,
    grade           TEXT,
    recommendation  TEXT,
    comments        TEXT,
    status          TEXT NOT NULL DEFAULT 'Assigned' CHECK (status IN ('Assigned','Submitted')),
    assigned_at     TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    submitted_at    TEXT,
    UNIQUE (project_id, examiner_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message     TEXT NOT NULL,
    link        TEXT,
    is_read     INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS deadlines (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    department_id  INTEGER REFERENCES departments(id) ON DELETE CASCADE,  -- NULL = all departments
    stage          TEXT NOT NULL,
    title          TEXT NOT NULL,
    due_date       TEXT NOT NULL,
    created_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- System logs / audit trail
CREATE TABLE IF NOT EXISTS audit_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action      TEXT NOT NULL,
    details     TEXT,
    ip_address  TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX IF NOT EXISTS idx_projects_student    ON projects(student_id);
CREATE INDEX IF NOT EXISTS idx_projects_supervisor ON projects(supervisor_id);
CREATE INDEX IF NOT EXISTS idx_submissions_project ON submissions(project_id);
CREATE INDEX IF NOT EXISTS idx_notifications_user  ON notifications(user_id, is_read);
CREATE INDEX IF NOT EXISTS idx_evaluations_examiner ON evaluations(examiner_id);
