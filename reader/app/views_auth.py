import time
from flask import Blueprint, g, render_template, request, redirect, url_for, session, flash
from werkzeug.security import check_password_hash
from . import db as dbm
from . import hash_pw, client_ip, login_required

bp = Blueprint("auth", __name__)


def safe_next(n):
    return n if n and n.startswith("/") and not n.startswith("//") and "\\" not in n else None


def locked(email, ip):
    d = dbm.get_db()
    since = int(time.time()) - dbm.get_setting("lockout_minutes") * 60
    mx = dbm.get_setting("max_failed_logins")
    by_email = d.execute("SELECT COUNT(*) c FROM login_attempts WHERE email=? AND ok=0 AND ts>?", (email, since)).fetchone()["c"]
    by_ip = d.execute("SELECT COUNT(*) c FROM login_attempts WHERE ip=? AND ok=0 AND ts>?", (ip, since)).fetchone()["c"]
    return by_email >= mx or by_ip >= mx * 3


def start_session(u):
    session.clear()
    session.permanent = True
    session["uid"] = u["id"]
    session["ver"] = u["session_version"]
    session["exp"] = time.time() + dbm.get_setting("session_hours") * 3600
    import secrets
    session["csrf"] = secrets.token_urlsafe(24)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user and g.user["status"] == "active" and not g.user["must_change_password"]:
        return redirect(url_for("auth.dashboard"))
    error = None
    nxt = safe_next(request.values.get("next"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        pw = request.form.get("password", "")
        ip = client_ip()
        d = dbm.get_db()
        if locked(email, ip):
            error = f"Too many failed attempts. Try again in {dbm.get_setting('lockout_minutes')} minutes, or contact {dbm.get_setting('support_email')}."
        else:
            u = d.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            ok = bool(u) and check_password_hash(u["password_hash"], pw)
            d.execute("INSERT INTO login_attempts(ts,email,ip,ok) VALUES(?,?,?,?)", (int(time.time()), email, ip, int(ok)))
            d.commit()
            if not ok:
                dbm.log_event("login_failed", u["id"] if u else None, None, {"email": email}, ip)
                error = "That email and password do not match."
            elif u["status"] == "suspended":
                dbm.log_event("login_blocked_suspended", u["id"], None, None, ip)
                return render_template("suspended.html", reason=u["suspended_reason"])
            else:
                start_session(u)
                d.execute("UPDATE users SET last_login_at=? WHERE id=?", (int(time.time()), u["id"]))
                d.commit()
                dbm.log_event("login", u["id"], None, None, ip)
                if u["must_change_password"]:
                    return redirect(url_for("auth.set_password"))
                return redirect(nxt or url_for("auth.dashboard"))
    return render_template("login.html", error=error, next=nxt)


@bp.post("/logout")
def logout():
    if g.user:
        dbm.log_event("logout", g.user["id"], None, None, client_ip())
    session.clear()
    return redirect(url_for("auth.login"))


@bp.get("/suspended")
def suspended():
    if g.user and g.user["status"] == "active":
        return redirect(url_for("auth.dashboard"))
    return render_template("suspended.html", reason=g.user["suspended_reason"] if g.user else None)


@bp.route("/set-password", methods=["GET", "POST"])
def set_password():
    if not g.user:
        return redirect(url_for("auth.login"))
    if g.user["status"] == "suspended":
        return redirect(url_for("auth.suspended"))
    forced = bool(g.user["must_change_password"])
    error = None
    if request.method == "POST":
        cur, new, conf = request.form.get("current", ""), request.form.get("new", ""), request.form.get("confirm", "")
        mn = dbm.get_setting("min_password_length")
        if not check_password_hash(g.user["password_hash"], cur):
            error = "Your current password is not correct."
        elif len(new) < mn:
            error = f"Use at least {mn} characters."
        elif new != conf:
            error = "The two new passwords do not match."
        elif new == cur:
            error = "Choose a password different from the current one."
        else:
            d = dbm.get_db()
            d.execute("UPDATE users SET password_hash=?, must_change_password=0, session_version=session_version+1 WHERE id=?", (hash_pw(new), g.user["id"]))
            d.commit()
            u = d.execute("SELECT * FROM users WHERE id=?", (g.user["id"],)).fetchone()
            start_session(u)
            dbm.log_event("password_changed", u["id"], u["id"], {"forced": forced}, client_ip())
            flash("Your password is updated.")
            return redirect(url_for("auth.dashboard"))
    return render_template("set_password.html", error=error, forced=forced, min_len=dbm.get_setting("min_password_length"))


@bp.get("/account")
@login_required
def account():
    return redirect(url_for("auth.set_password"))


@bp.get("/dashboard")
@login_required
def dashboard():
    d = dbm.get_db()
    notes = d.execute("SELECT n.*, (SELECT COUNT(*) FROM images i WHERE i.note_id=n.id) imgs FROM notes n WHERE user_id=? ORDER BY updated_at DESC LIMIT 6", (g.user["id"],)).fetchall()
    total = d.execute("SELECT COUNT(*) c FROM notes WHERE user_id=?", (g.user["id"],)).fetchone()["c"]
    return render_template("dashboard.html", notes=notes, total=total)
