import io, os, re, time, uuid
from flask import Blueprint, g, jsonify, render_template, request, send_file, current_app, url_for
from PIL import Image, ImageOps, UnidentifiedImageError
from . import db as dbm
from . import login_required, suspend_user, client_ip, matcher

bp = Blueprint("notes", __name__)
ALLOWED = {"PNG", "JPEG", "WEBP", "GIF"}


def note_or_404(nid):
    n = dbm.get_db().execute("SELECT * FROM notes WHERE id=? AND user_id=?", (nid, g.user["id"])).fetchone()
    if not n:
        return None
    return n


def note_json(n, with_body=True):
    d = dbm.get_db()
    imgs = d.execute("SELECT id,width,height FROM images WHERE note_id=? ORDER BY id", (n["id"],)).fetchall()
    out = dict(id=n["id"], title=n["title"], chapter=n["chapter"], updated_at=n["updated_at"], created_at=n["created_at"],
               images=[dict(id=i["id"], url=url_for("notes.image_file", iid=i["id"]), w=i["width"], h=i["height"]) for i in imgs])
    if with_body:
        out["body"] = n["body"]
    else:
        out["snippet"] = re.sub(r"\s+", " ", n["body"])[:110]
        out["imgs"] = len(imgs)
    return out


@bp.get("/notes")
@login_required
def notes_page():
    return render_template("notes.html")


@bp.get("/api/notes")
@login_required
def list_notes():
    q = request.args.get("q", "").strip()
    sql, args = "SELECT * FROM notes WHERE user_id=?", [g.user["id"]]
    if q:
        sql += " AND (title LIKE ? OR body LIKE ?)"; args += [f"%{q}%", f"%{q}%"]
    sql += " ORDER BY updated_at DESC LIMIT 300"
    return jsonify([note_json(n, False) for n in dbm.get_db().execute(sql, args).fetchall()])


@bp.post("/api/notes")
@login_required
def create_note():
    j = request.get_json(silent=True) or {}
    now = int(time.time())
    d = dbm.get_db()
    cur = d.execute("INSERT INTO notes(user_id,title,body,chapter,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                    (g.user["id"], (j.get("title") or "")[:200], (j.get("body") or "")[:200000], (j.get("chapter") or None), now, now))
    d.commit()
    return jsonify(note_json(note_or_404(cur.lastrowid)))


@bp.post("/api/notes/by-chapter")
@login_required
def note_by_chapter():
    j = request.get_json(silent=True) or {}
    ch = re.sub(r"[^a-z0-9\-]", "", (j.get("chapter") or "").lower())[:120]
    title = (j.get("title") or ch)[:200]
    if not ch:
        return jsonify(error="chapter"), 400
    d = dbm.get_db()
    n = d.execute("SELECT * FROM notes WHERE user_id=? AND chapter=? ORDER BY id LIMIT 1", (g.user["id"], ch)).fetchone()
    if not n:
        now = int(time.time())
        cur = d.execute("INSERT INTO notes(user_id,title,body,chapter,created_at,updated_at) VALUES(?,?,?,?,?,?)", (g.user["id"], f"Notes: {title}", "", ch, now, now))
        d.commit()
        n = note_or_404(cur.lastrowid)
    return jsonify(note_json(n))


@bp.get("/api/notes/<int:nid>")
@login_required
def get_note(nid):
    n = note_or_404(nid)
    return (jsonify(note_json(n)) if n else (jsonify(error="not_found"), 404))


@bp.put("/api/notes/<int:nid>")
@login_required
def update_note(nid):
    n = note_or_404(nid)
    if not n:
        return jsonify(error="not_found"), 404
    j = request.get_json(silent=True) or {}
    title = (j.get("title", n["title"]) or "")[:200]
    body = (j.get("body", n["body"]) or "")[:200000]
    d = dbm.get_db()
    d.execute("UPDATE notes SET title=?, body=?, updated_at=? WHERE id=?", (title, body, int(time.time()), nid))
    d.commit()
    return jsonify(ok=True, updated_at=int(time.time()))


@bp.delete("/api/notes/<int:nid>")
@login_required
def delete_note(nid):
    n = note_or_404(nid)
    if not n:
        return jsonify(error="not_found"), 404
    d = dbm.get_db()
    for r in d.execute("SELECT filename FROM images WHERE note_id=?", (nid,)).fetchall():
        try: os.remove(os.path.join(current_app.config["UPLOAD_DIR"], str(g.user["id"]), r["filename"]))
        except OSError: pass
    d.execute("DELETE FROM notes WHERE id=?", (nid,)); d.commit()
    return jsonify(ok=True)


@bp.post("/api/notes/<int:nid>/images")
@login_required
def upload_image(nid):
    n = note_or_404(nid)
    if not n:
        return jsonify(error="not_found"), 404
    f = request.files.get("file")
    if not f:
        return jsonify(error="No file received."), 400
    maxb = dbm.get_setting("max_image_mb") * 1024 * 1024
    raw = f.read(maxb + 1)
    if len(raw) > maxb:
        return jsonify(error=f"That image is larger than {dbm.get_setting('max_image_mb')} MB."), 413
    d = dbm.get_db()
    if d.execute("SELECT COUNT(*) c FROM images WHERE note_id=?", (nid,)).fetchone()["c"] >= dbm.get_setting("max_images_per_note"):
        return jsonify(error="This note has the most screenshots allowed."), 400
    try:
        im = Image.open(io.BytesIO(raw))
        if im.format not in ALLOWED:
            return jsonify(error="Use a PNG, JPG, WebP or GIF image."), 400
        im = ImageOps.exif_transpose(im)
        im.load()
        im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
        im.thumbnail((4000, 4000))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return jsonify(error="That file is not a usable image."), 400
    buf = io.BytesIO(); im.save(buf, "PNG", optimize=True); data = buf.getvalue()

    # Is this one of the book's own screenshots?
    threshold = dbm.get_setting("match_threshold")
    try:
        sid, score = matcher.match(data, threshold)
    except Exception:
        current_app.logger.exception("matcher failed"); sid, score = None, 0
    if sid:
        fn = f"{g.user['id']}-{int(time.time())}-{uuid.uuid4().hex[:8]}.png"
        with open(os.path.join(current_app.config["FLAGGED_DIR"], fn), "wb") as fh:
            fh.write(data)
        action = dbm.get_setting("match_action")
        eid = dbm.log_event("shot_match", g.user["id"], None, dict(matched=sid, score=score, file=fn, action=action, note=nid), client_ip())
        if action == "suspend":
            suspend_user(g.user["id"], "A screenshot from this book was added to your notes, which the terms do not allow.", None, dict(event=eid))
            return jsonify(suspended=True, redirect=url_for("auth.suspended")), 403
        return jsonify(error="Screenshots of this book's own pages cannot be added to notes."), 400

    udir = os.path.join(current_app.config["UPLOAD_DIR"], str(g.user["id"]))
    os.makedirs(udir, exist_ok=True)
    fn = uuid.uuid4().hex + ".png"
    with open(os.path.join(udir, fn), "wb") as fh:
        fh.write(data)
    cur = d.execute("INSERT INTO images(note_id,user_id,filename,mime,width,height,size,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (nid, g.user["id"], fn, "image/png", im.width, im.height, len(data), int(time.time())))
    d.execute("UPDATE notes SET updated_at=? WHERE id=?", (int(time.time()), nid)); d.commit()
    return jsonify(id=cur.lastrowid, url=url_for("notes.image_file", iid=cur.lastrowid), w=im.width, h=im.height)


@bp.get("/api/images/<int:iid>")
@login_required
def image_file(iid):
    r = dbm.get_db().execute("SELECT * FROM images WHERE id=? AND user_id=?", (iid, g.user["id"])).fetchone()
    if not r:
        return jsonify(error="not_found"), 404
    path = os.path.join(current_app.config["UPLOAD_DIR"], str(g.user["id"]), r["filename"])
    return send_file(path, mimetype="image/png", max_age=0)


@bp.delete("/api/images/<int:iid>")
@login_required
def delete_image(iid):
    d = dbm.get_db()
    r = d.execute("SELECT * FROM images WHERE id=? AND user_id=?", (iid, g.user["id"])).fetchone()
    if not r:
        return jsonify(error="not_found"), 404
    try: os.remove(os.path.join(current_app.config["UPLOAD_DIR"], str(g.user["id"]), r["filename"]))
    except OSError: pass
    d.execute("DELETE FROM images WHERE id=?", (iid,)); d.commit()
    return jsonify(ok=True)
