import json, os, re, time
from flask import Blueprint, g, render_template, request, redirect, url_for, flash, abort, send_file, current_app
from . import db as dbm
from . import admin_required, hash_pw, make_password, suspend_user, client_ip

bp = Blueprint("admin", __name__, url_prefix="/admin")
EMAIL = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")


def active_admins():
    return dbm.get_db().execute("SELECT COUNT(*) c FROM users WHERE role='admin' AND status='active'").fetchone()["c"]


def new_password(custom=None):
    if custom:
        return custom
    return make_password(dbm.get_setting("temp_password_length"))


def create_user(email, name, role, pw, actor):
    d = dbm.get_db()
    must = 1 if dbm.get_setting("force_password_change") else 0
    cur = d.execute("INSERT INTO users(email,name,password_hash,role,must_change_password,created_at,created_by) VALUES(?,?,?,?,?,?,?)",
                    (email, name, hash_pw(pw), role, must, int(time.time()), actor))
    d.commit()
    dbm.log_event("user_created", cur.lastrowid, actor, {"email": email, "role": role}, client_ip())
    return cur.lastrowid


def get_user(uid):
    u = dbm.get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        abort(404)
    return u


@bp.get("/")
@admin_required
def home():
    return redirect(url_for("admin.users"))


@bp.get("/leads")
@admin_required
def leads():
    st = request.args.get("status", "")
    sql = "SELECT * FROM leads"
    args = []
    if st in ("new", "contacted", "invited", "closed"):
        sql += " WHERE status=?"
        args.append(st)
    sql += " ORDER BY created_at DESC LIMIT 500"
    rows = dbm.get_db().execute(sql, args).fetchall()
    counts = {r["status"]: r["c"] for r in dbm.get_db().execute(
        "SELECT status, COUNT(*) c FROM leads GROUP BY status")}
    return render_template("admin/leads.html", rows=rows, st=st, counts=counts, tab="leads",
                           total=sum(counts.values()))


@bp.post("/leads/<int:lid>/<action>")
@admin_required
def lead_action(lid, action):
    if action not in ("contacted", "invited", "closed", "new", "delete"):
        abort(404)
    d = dbm.get_db()
    row = d.execute("SELECT email FROM leads WHERE id=?", (lid,)).fetchone()
    if not row:
        abort(404)
    if action == "delete":
        d.execute("DELETE FROM leads WHERE id=?", (lid,))
        dbm.log_event("lead_delete", None, g.user["id"], {"email": row["email"]}, client_ip())
    else:
        d.execute("UPDATE leads SET status=?, updated_at=? WHERE id=?", (action, int(time.time()), lid))
        dbm.log_event("lead_" + action, None, g.user["id"], {"email": row["email"]}, client_ip())
    d.commit()
    return redirect(url_for("admin.leads", status=st_of(request)))


def st_of(req):
    return req.form.get("status", "")


@bp.get("/users")
@admin_required
def users():
    q = request.args.get("q", "").strip().lower()
    st = request.args.get("status", "")
    sql = ("SELECT u.*, (SELECT COUNT(*) FROM notes n WHERE n.user_id=u.id) notes, "
           "(SELECT COUNT(*) FROM events e WHERE e.user_id=u.id AND e.type IN ('shot_match','capture_key')) flags FROM users u WHERE 1=1")
    args = []
    if q:
        sql += " AND (u.email LIKE ? OR lower(u.name) LIKE ?)"; args += [f"%{q}%", f"%{q}%"]
    if st in ("active", "suspended"):
        sql += " AND u.status=?"; args.append(st)
    sql += " ORDER BY u.created_at DESC"
    rows = dbm.get_db().execute(sql, args).fetchall()
    return render_template("admin/users.html", rows=rows, q=q, st=st, tab="users")


@bp.route("/users/new", methods=["GET", "POST"])
@admin_required
def user_new():
    error, result = None, None
    form = dict(email="", name="", role=dbm.get_setting("default_role"), mode="generate", password="")
    if request.method == "POST":
        form.update(email=request.form.get("email", "").strip().lower(), name=request.form.get("name", "").strip(),
                    role=request.form.get("role", "user"), mode=request.form.get("mode", "generate"), password=request.form.get("password", ""))
        if not EMAIL.match(form["email"]):
            error = "Enter a valid email address."
        elif form["role"] not in ("user", "admin"):
            error = "Pick a role."
        elif dbm.get_db().execute("SELECT 1 FROM users WHERE email=?", (form["email"],)).fetchone():
            error = "That email already has an account."
        elif form["mode"] == "custom" and len(form["password"]) < dbm.get_setting("min_password_length"):
            error = f"Use at least {dbm.get_setting('min_password_length')} characters, or let the system generate one."
        else:
            pw = new_password(form["password"] if form["mode"] == "custom" else None)
            create_user(form["email"], form["name"], form["role"], pw, g.user["id"])
            result = dict(email=form["email"], name=form["name"], password=pw, must=dbm.get_setting("force_password_change"))
    return render_template("admin/user_new.html", error=error, result=result, form=form, tab="users", login_url=request.host_url + "login")


@bp.route("/users/bulk", methods=["GET", "POST"])
@admin_required
def user_bulk():
    results = None
    if request.method == "POST":
        results = []
        role = request.form.get("role", "user")
        for line in request.form.get("lines", "").splitlines():
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in re.split(r"[,\t;]", line, maxsplit=1)]
            email, name = parts[0].lower(), (parts[1] if len(parts) > 1 else "")
            if not EMAIL.match(email):
                results.append((email, name, None, "Not a valid email")); continue
            if dbm.get_db().execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                results.append((email, name, None, "Already has an account")); continue
            pw = new_password()
            create_user(email, name, role if role in ("user", "admin") else "user", pw, g.user["id"])
            results.append((email, name, pw, "Created"))
    return render_template("admin/user_bulk.html", results=results, tab="users", login_url=request.host_url + "login")


@bp.get("/users/<int:uid>")
@admin_required
def user_detail(uid):
    u = get_user(uid)
    d = dbm.get_db()
    ev = d.execute("SELECT e.*, a.email actor FROM events e LEFT JOIN users a ON a.id=e.actor_id WHERE e.user_id=? ORDER BY e.ts DESC LIMIT 40", (uid,)).fetchall()
    ev = [dict(e, d=json.loads(e["detail"]) if e["detail"] else {}) for e in ev]
    notes = d.execute("SELECT COUNT(*) c FROM notes WHERE user_id=?", (uid,)).fetchone()["c"]
    return render_template("admin/user_detail.html", u=u, ev=ev, notes=notes, tab="users", reset=None)


@bp.post("/users/<int:uid>/suspend")
@admin_required
def user_suspend(uid):
    u = get_user(uid)
    if u["id"] == g.user["id"]:
        flash("You cannot suspend yourself."); return redirect(url_for("admin.user_detail", uid=uid))
    if u["role"] == "admin" and active_admins() <= 1:
        flash("That is the last active admin."); return redirect(url_for("admin.user_detail", uid=uid))
    reason = request.form.get("reason", "").strip() or "Your account has been suspended by an administrator."
    suspend_user(uid, reason, g.user["id"])
    flash("Account suspended. They are signed out.")
    return redirect(url_for("admin.user_detail", uid=uid))


@bp.post("/users/<int:uid>/unsuspend")
@admin_required
def user_unsuspend(uid):
    get_user(uid)
    d = dbm.get_db()
    d.execute("UPDATE users SET status='active', suspended_reason=NULL, suspended_at=NULL, strikes=0 WHERE id=?", (uid,))
    d.commit()
    dbm.log_event("unsuspended", uid, g.user["id"], None, client_ip())
    flash("Account is active again.")
    return redirect(url_for("admin.user_detail", uid=uid))


@bp.post("/users/<int:uid>/reset-password")
@admin_required
def user_reset(uid):
    u = get_user(uid)
    custom = request.form.get("password", "")
    if custom and len(custom) < dbm.get_setting("min_password_length"):
        flash(f"Use at least {dbm.get_setting('min_password_length')} characters, or leave it empty to generate one.")
        return redirect(url_for("admin.user_detail", uid=uid))
    pw = new_password(custom or None)
    must = 1 if dbm.get_setting("force_password_change") else 0
    d = dbm.get_db()
    d.execute("UPDATE users SET password_hash=?, must_change_password=?, session_version=session_version+1 WHERE id=?", (hash_pw(pw), must, uid))
    d.commit()
    dbm.log_event("password_reset", uid, g.user["id"], None, client_ip())
    u = get_user(uid)
    ev = d.execute("SELECT e.*, a.email actor FROM events e LEFT JOIN users a ON a.id=e.actor_id WHERE e.user_id=? ORDER BY e.ts DESC LIMIT 40", (uid,)).fetchall()
    ev = [dict(e, d=json.loads(e["detail"]) if e["detail"] else {}) for e in ev]
    notes = d.execute("SELECT COUNT(*) c FROM notes WHERE user_id=?", (uid,)).fetchone()["c"]
    return render_template("admin/user_detail.html", u=u, ev=ev, notes=notes, tab="users",
                           reset=dict(password=pw, must=must, login_url=request.host_url + "login"))


@bp.post("/users/<int:uid>/profile")
@admin_required
def user_profile(uid):
    u = get_user(uid)
    name = request.form.get("name", "").strip()
    role = request.form.get("role", u["role"])
    if role not in ("user", "admin"):
        abort(400)
    if u["role"] == "admin" and role != "admin" and active_admins() <= 1:
        flash("That is the last active admin, so it cannot be changed to a user."); return redirect(url_for("admin.user_detail", uid=uid))
    d = dbm.get_db()
    d.execute("UPDATE users SET name=?, role=? WHERE id=?", (name, role, uid)); d.commit()
    dbm.log_event("user_updated", uid, g.user["id"], {"role": role}, client_ip())
    flash("Saved.")
    return redirect(url_for("admin.user_detail", uid=uid))


@bp.post("/users/<int:uid>/delete")
@admin_required
def user_delete(uid):
    u = get_user(uid)
    if u["id"] == g.user["id"]:
        flash("You cannot delete yourself."); return redirect(url_for("admin.user_detail", uid=uid))
    if u["role"] == "admin" and active_admins() <= 1:
        flash("That is the last active admin."); return redirect(url_for("admin.user_detail", uid=uid))
    if request.form.get("confirm", "").strip().lower() != u["email"]:
        flash("Type the person's email to confirm deleting."); return redirect(url_for("admin.user_detail", uid=uid))
    d = dbm.get_db()
    files = [r["filename"] for r in d.execute("SELECT filename FROM images WHERE user_id=?", (uid,)).fetchall()]
    d.execute("DELETE FROM users WHERE id=?", (uid,)); d.commit()
    for f in files:
        try: os.remove(os.path.join(current_app.config["UPLOAD_DIR"], str(uid), f))
        except OSError: pass
    dbm.log_event("user_deleted", None, g.user["id"], {"email": u["email"]}, client_ip())
    flash(f"Deleted {u['email']} and their notes.")
    return redirect(url_for("admin.users"))


@bp.get("/flagged/<int:eid>")
@admin_required
def flagged(eid):
    e = dbm.get_db().execute("SELECT * FROM events WHERE id=? AND type='shot_match'", (eid,)).fetchone()
    if not e:
        abort(404)
    det = json.loads(e["detail"] or "{}")
    fn = det.get("file")
    path = os.path.join(current_app.config["FLAGGED_DIR"], os.path.basename(fn or ""))
    if not fn or not os.path.exists(path):
        abort(404)
    return send_file(path, mimetype="image/png")


@bp.get("/events")
@admin_required
def events():
    t = request.args.get("type", "")
    page = max(1, request.args.get("page", 1, type=int))
    per = 50
    sql = "FROM events e LEFT JOIN users u ON u.id=e.user_id LEFT JOIN users a ON a.id=e.actor_id WHERE 1=1"
    args = []
    if t:
        sql += " AND e.type=?"; args.append(t)
    total = dbm.get_db().execute("SELECT COUNT(*) c " + sql, args).fetchone()["c"]
    rows = dbm.get_db().execute("SELECT e.*, u.email, a.email actor " + sql + " ORDER BY e.ts DESC LIMIT ? OFFSET ?", args + [per, (page - 1) * per]).fetchall()
    rows = [dict(r, d=json.loads(r["detail"]) if r["detail"] else {}) for r in rows]
    types = [r["type"] for r in dbm.get_db().execute("SELECT DISTINCT type FROM events ORDER BY type").fetchall()]
    return render_template("admin/events.html", rows=rows, types=types, t=t, page=page, pages=max(1, (total + per - 1) // per), tab="events")


@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        for k, (default, typ, label, help_) in dbm.SETTINGS.items():
            if typ == "bool":
                dbm.set_setting(k, "1" if request.form.get(k) else "0")
                continue
            v = request.form.get(k, "").strip()
            if typ == "int":
                try: v = str(max(0, int(v)))
                except ValueError: v = default
            elif typ.startswith("choice:"):
                if v not in typ.split(":", 1)[1].split(","): v = default
            elif not v:
                v = default
            dbm.set_setting(k, v)
        dbm.log_event("settings_saved", None, g.user["id"], None, client_ip())
        flash("Settings saved.")
        return redirect(url_for("admin.settings"))
    items = []
    for k, (default, typ, label, help_) in dbm.SETTINGS.items():
        items.append(dict(key=k, typ=typ, label=label, help=help_, value=dbm.get_setting(k), default=default,
                          options=typ.split(":", 1)[1].split(",") if typ.startswith("choice:") else None))
    return render_template("admin/settings.html", items=items, tab="settings")
