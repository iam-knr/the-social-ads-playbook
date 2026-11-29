import json, os, sqlite3, time
from flask import g, current_app

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL DEFAULT '',
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'user',
  status TEXT NOT NULL DEFAULT 'active',
  suspended_reason TEXT,
  suspended_at INTEGER,
  must_change_password INTEGER NOT NULL DEFAULT 1,
  session_version INTEGER NOT NULL DEFAULT 1,
  strikes INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  created_by INTEGER,
  last_login_at INTEGER,
  last_seen_at INTEGER,
  last_page TEXT
);
CREATE TABLE IF NOT EXISTS notes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL DEFAULT '',
  chapter TEXT,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS notes_user ON notes(user_id, updated_at DESC);
CREATE TABLE IF NOT EXISTS images(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  filename TEXT NOT NULL,
  mime TEXT NOT NULL,
  width INTEGER, height INTEGER, size INTEGER,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts INTEGER NOT NULL,
  user_id INTEGER,
  actor_id INTEGER,
  type TEXT NOT NULL,
  detail TEXT,
  ip TEXT
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts DESC);
CREATE INDEX IF NOT EXISTS events_user ON events(user_id, ts DESC);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS login_attempts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, email TEXT, ip TEXT, ok INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS la_email ON login_attempts(email, ts);
CREATE INDEX IF NOT EXISTS la_ip ON login_attempts(ip, ts);
CREATE TABLE IF NOT EXISTS leads(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  phone TEXT,
  intent TEXT NOT NULL DEFAULT 'undecided',
  message TEXT,
  status TEXT NOT NULL DEFAULT 'new',
  ip TEXT,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS leads_created ON leads(created_at DESC);
"""

# key: (default, type, label, help)
SETTINGS = {
    "site_name": ("The Ad Account Nobody Shows You", "str", "Site name", "Shown in the header and on the login page."),
    "support_email": ("kailas@adsmentor.in", "str", "Support email", "Shown to users who are suspended or lose a password."),
    "default_role": ("user", "choice:user,admin", "Default role for new users", "Pre-selected on the Add user form."),
    "force_password_change": ("1", "bool", "Make new users and reset users set their own password", "They must choose a new password right after the first login."),
    "temp_password_length": ("12", "int", "Generated password length", "Used when the admin lets the system generate a password."),
    "min_password_length": ("10", "int", "Minimum password length", "Applies when people set their own password."),
    "session_hours": ("72", "int", "Stay signed in for (hours)", "After this, people sign in again."),
    "max_failed_logins": ("8", "int", "Failed sign-ins before a temporary lock", "Counted per email and per IP address."),
    "lockout_minutes": ("15", "int", "Lock time (minutes)", "How long a sign-in stays locked after too many failures."),
    "watermark": ("1", "bool", "Show each reader's email on book pages and screenshots", "Makes leaked screenshots traceable."),
    "match_threshold": ("28", "int", "Screenshot match strictness (inliers)", "Higher means fewer false alarms and more misses. 28 suits the shipped book."),
    "match_action": ("suspend", "choice:suspend,flag", "When an upload contains a book screenshot", "Suspend the account at once, or only log it for review."),
    "capture_key_strikes": ("1", "int", "Screenshots before the account is suspended", "Counts PrintScreen, Ctrl+P and Ctrl+S on book pages. 1 suspends on the first screenshot. 0 turns detection off."),
    "max_image_mb": ("8", "int", "Largest screenshot in notes (MB)", ""),
    "max_images_per_note": ("30", "int", "Most screenshots per note", ""),
}


def get_db():
    if "db" not in g:
        con = sqlite3.connect(current_app.config["DB_PATH"], timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        g.db = con
    return g.db


def close_db(_=None):
    con = g.pop("db", None)
    if con is not None:
        con.close()


def init_db(app):
    os.makedirs(os.path.dirname(app.config["DB_PATH"]), exist_ok=True)
    con = sqlite3.connect(app.config["DB_PATH"])
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    con.commit(); con.close()


def get_setting(key):
    row = get_db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    default = SETTINGS[key][0]
    v = row["value"] if row else default
    t = SETTINGS[key][1]
    if t == "int":
        try: return int(v)
        except ValueError: return int(default)
    if t == "bool":
        return v in ("1", "true", "on", "yes")
    return v


def set_setting(key, value):
    db = get_db()
    db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
    db.commit()


def log_event(type_, user_id=None, actor_id=None, detail=None, ip=None):
    db = get_db()
    cur = db.execute("INSERT INTO events(ts,user_id,actor_id,type,detail,ip) VALUES(?,?,?,?,?,?)",
                     (int(time.time()), user_id, actor_id, type_, json.dumps(detail) if detail is not None else None, ip))
    db.commit()
    return cur.lastrowid
