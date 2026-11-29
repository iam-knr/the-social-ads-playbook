import os, secrets, time, string
from functools import wraps
from flask import Flask, g, session, request, redirect, url_for, abort, jsonify, render_template
from werkzeug.security import generate_password_hash, check_password_hash
from . import db as dbm
from . import matcher

ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"


def make_password(n=12):
    return "".join(secrets.choice(ALPHABET) for _ in range(n))


def hash_pw(pw):
    return generate_password_hash(pw, method="scrypt")


def client_ip():
    xf = request.headers.get("X-Forwarded-For", "")
    return (xf.split(",")[0].strip() if xf else request.remote_addr) or ""


def current_user():
    return g.get("user")


def wants_json():
    return request.path.startswith("/api/") or request.headers.get("X-Requested-With") == "fetch"


def login_required(f):
    @wraps(f)
    def w(*a, **k):
        u = g.user
        if u is None:
            if wants_json():
                return jsonify(error="signin"), 401
            return redirect(url_for("auth.login", next=request.full_path if request.query_string else request.path))
        if u["status"] == "suspended":
            if wants_json():
                return jsonify(suspended=True, redirect=url_for("auth.suspended")), 403
            return redirect(url_for("auth.suspended"))
        if u["must_change_password"] and request.endpoint not in ("auth.set_password", "auth.logout", "static"):
            if wants_json():
                return jsonify(error="set_password", redirect=url_for("auth.set_password")), 403
            return redirect(url_for("auth.set_password"))
        return f(*a, **k)
    return w


def admin_required(f):
    @wraps(f)
    @login_required
    def w(*a, **k):
        if g.user["role"] != "admin":
            abort(404)
        return f(*a, **k)
    return w


def suspend_user(uid, reason, actor=None, detail=None):
    d = dbm.get_db()
    d.execute("UPDATE users SET status='suspended', suspended_reason=?, suspended_at=?, session_version=session_version+1 WHERE id=?",
              (reason, int(time.time()), uid))
    d.commit()
    return dbm.log_event("suspended", uid, actor, dict(detail or {}, reason=reason), client_ip())


def create_app(config=None):
    app = Flask(__name__)
    base = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data"))
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", ""),
        DATA_DIR=base,
        DB_PATH=os.path.join(base, "app.db"),
        UPLOAD_DIR=os.path.join(base, "uploads"),
        FLAGGED_DIR=os.path.join(base, "flagged"),
        BOOK_DIR=os.environ.get("BOOK_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "book")),
        FINGERPRINTS=os.environ.get("FINGERPRINTS", os.path.join(os.path.dirname(os.path.dirname(__file__)), "fingerprints.npz")),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "1") == "1",
        SESSION_COOKIE_NAME="am_session",
        MAX_CONTENT_LENGTH=24 * 1024 * 1024,
        TESTING=False,
    )
    if config:
        app.config.update(config)
    app.config.setdefault("PREVIEW_DIR", os.environ.get(
        "PREVIEW_DIR", os.path.join(os.path.dirname(app.config["BOOK_DIR"].rstrip(os.sep)), "preview")))
    if not app.config["SECRET_KEY"]:
        if app.config.get("TESTING"):
            app.config["SECRET_KEY"] = "test-key"
        else:
            raise RuntimeError("Set SECRET_KEY in the environment (see .env.example).")
    for d in (base, app.config["UPLOAD_DIR"], app.config["FLAGGED_DIR"]):
        os.makedirs(d, exist_ok=True)
    dbm.init_db(app)
    app.teardown_appcontext(dbm.close_db)
    matcher.load(app.config["FINGERPRINTS"])

    @app.before_request
    def load_user():
        g.user = None
        uid, ver = session.get("uid"), session.get("ver")
        if uid:
            row = dbm.get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if row and row["session_version"] == ver:
                exp = session.get("exp", 0)
                if exp and time.time() > exp:
                    session.clear()
                else:
                    g.user = row
            else:
                session.clear()
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(24)
        if request.method in ("POST", "PUT", "DELETE", "PATCH") and request.endpoint != "static":
            tok = request.form.get("csrf") or request.headers.get("X-CSRF-Token", "")
            if not secrets.compare_digest(tok, session["csrf"]):
                if wants_json():
                    return jsonify(error="csrf"), 400
                abort(400)

    @app.after_request
    def headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if not request.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "private, no-store"
        return resp

    tzname = os.environ.get("APP_TZ", "Asia/Kolkata")
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(tzname)
    except Exception:
        tz = None
    import datetime as _dt
    def fmt_dt(ts):
        if not ts: return ""
        return _dt.datetime.fromtimestamp(int(ts), tz).strftime("%d %b %Y, %H:%M")
    app.jinja_env.filters["dt"] = fmt_dt

    @app.context_processor
    def inject():
        return dict(user=g.get("user"), csrf=session.get("csrf", ""), site_name=dbm.get_setting("site_name"),
                    support_email=dbm.get_setting("support_email"))

    from .views_auth import bp as auth_bp
    from .views_admin import bp as admin_bp
    from .views_notes import bp as notes_bp
    from .views_book import bp as book_bp
    from .views_site import bp as site_bp
    for b in (site_bp, auth_bp, admin_bp, notes_bp, book_bp):
        app.register_blueprint(b)

    @app.errorhandler(400)
    def e400(e): return render_template("error.html", code=400, msg="That request could not be completed. Go back and try again."), 400
    @app.errorhandler(404)
    def e404(e): return render_template("error.html", code=404, msg="That page does not exist."), 404
    @app.errorhandler(413)
    def e413(e):
        if wants_json(): return jsonify(error="That file is too large."), 413
        return render_template("error.html", code=413, msg="That file is too large."), 413

    @app.get("/healthz")
    def healthz():
        return "ok"

    with app.app_context():
        bootstrap_admin()
    return app


def bootstrap_admin():
    d = dbm.get_db()
    if d.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]:
        return
    email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    pw = os.environ.get("ADMIN_PASSWORD", "")
    generated = False
    if not email:
        return
    if not pw:
        pw, generated = make_password(14), True
    # Gunicorn starts several workers that each call create_app() at the same moment, so
    # two can pass the "no users yet" check above. INSERT OR IGNORE makes the loser a
    # no-op instead of a UNIQUE constraint crash that stops the worker booting.
    cur = d.execute("INSERT OR IGNORE INTO users(email,name,password_hash,role,must_change_password,created_at) VALUES(?,?,?,?,1,?)",
                    (email, "Admin", hash_pw(pw), "admin", int(time.time())))
    d.commit()
    if not cur.rowcount:
        return
    dbm.log_event("bootstrap_admin", None, None, {"email": email})
    if generated:
        print(f"\n=== First admin created ===\nEmail: {email}\nTemporary password: {pw}\nYou must set your own password at first sign-in.\n", flush=True)
