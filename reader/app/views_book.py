import functools, io, os, re, time, html
from flask import Blueprint, g, request, current_app, abort, send_file, Response, jsonify, url_for, redirect
from PIL import Image, ImageDraw, ImageFont
from . import db as dbm
from . import login_required, suspend_user, client_ip

bp = Blueprint("book", __name__)
TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)


def safe_path(p):
    base = os.path.realpath(current_app.config["BOOK_DIR"])
    full = os.path.realpath(os.path.join(base, p))
    if not (full == base or full.startswith(base + os.sep)) or not os.path.isfile(full):
        abort(404)
    return full


@functools.lru_cache(maxsize=96)
def _watermarked(path, mtime, text):
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    size = max(12, min(w, h) // 22)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", size)
    except OSError:
        font = ImageFont.load_default()
    tw = int(ImageDraw.Draw(layer).textlength(text, font=font)) + 20
    tile = Image.new("RGBA", (tw, size * 2), (0, 0, 0, 0))
    ImageDraw.Draw(tile).text((10, size // 2), text, font=font, fill=(90, 90, 90, 46))
    tile = tile.rotate(24, expand=True, resample=Image.BICUBIC)
    for y in range(-tile.height, h + tile.height, int(tile.height * 1.5)):
        for x in range(-tile.width, w + tile.width, int(tile.width * 1.2)):
            layer.alpha_composite(tile, (x, y)) if 0 <= x < w and 0 <= y < h else layer.paste(tile, (x, y), tile)
    out = Image.alpha_composite(im, layer).convert("RGB")
    b = io.BytesIO(); out.save(b, "PNG", optimize=False)
    return b.getvalue()


def inject(page_html, path):
    u = g.user
    m = TITLE_RE.search(page_html)
    title = html.unescape(m.group(1)).split(" | ")[0] if m else ""
    slug = os.path.splitext(os.path.basename(path))[0]
    root = (f'<div id="am-root" hidden data-email="{html.escape(u["email"])}" data-chapter="{html.escape(slug)}" '
            f'data-title="{html.escape(title)}" data-csrf="{html.escape(__import__("flask").session.get("csrf", ""))}" '
            f'data-wm="{1 if dbm.get_setting("watermark") else 0}" data-support="{html.escape(dbm.get_setting("support_email"))}" '
            f'data-dash="{url_for("auth.dashboard")}" data-notes="{url_for("notes.notes_page")}"></div>')
    tags = (f'<link rel="stylesheet" href="/static/book-overlay.css"><script src="/static/book-guard.js" defer></script>')
    if "</body>" in page_html:
        return page_html.replace("</body>", root + tags + "</body>", 1)
    return page_html + root + tags


@bp.get("/read")
@login_required
def read():
    """One entry point for the book, so navigation never dead-ends."""
    idx = os.path.join(current_app.config["BOOK_DIR"], "index.html")
    if os.path.isfile(idx):
        return redirect("/book/index.html")
    return render_template("not_ready.html"), 200


@bp.get("/book/")
@login_required
def book_root():
    return redirect("/book/index.html")


@bp.get("/book/<path:p>")
@login_required
def book(p):
    full = safe_path(p)
    ext = os.path.splitext(full)[1].lower()
    if ext == ".html":
        with open(full, encoding="utf-8") as fh:
            body = inject(fh.read(), p)
        # Remember the page so the dashboard can offer "continue reading".
        d = dbm.get_db()
        d.execute("UPDATE users SET last_page=?, last_seen_at=? WHERE id=?",
                  (f"/book/{p}", int(time.time()), g.user["id"]))
        d.commit()
        return Response(body, mimetype="text/html")
    if ext == ".png" and "/shots/" in "/" + p.replace("\\", "/") and dbm.get_setting("watermark"):
        data = _watermarked(full, os.path.getmtime(full), g.user["email"])
        return Response(data, mimetype="image/png")
    return send_file(full, max_age=0)


@bp.post("/api/event")
@login_required
def event():
    j = request.get_json(silent=True) or {}
    kind = (j.get("kind") or "")[:40]
    if kind not in ("PrintScreen", "print", "save", "copy"):
        return jsonify(ok=True)
    limit = dbm.get_setting("capture_key_strikes")
    d = dbm.get_db()
    d.execute("UPDATE users SET strikes=strikes+1 WHERE id=?", (g.user["id"],)); d.commit()
    strikes = d.execute("SELECT strikes FROM users WHERE id=?", (g.user["id"],)).fetchone()["strikes"]
    dbm.log_event("capture_key", g.user["id"], None, dict(kind=kind, page=(j.get("page") or "")[:200], strikes=strikes), client_ip())
    if kind == "PrintScreen":
        # Screenshots are not blocked in the browser; the account is paused instead.
        suspend_user(g.user["id"], "A screenshot of the book was taken. Access is paused until support restores it.", None, dict(kind=kind))
        return jsonify(suspended=True, redirect=url_for("auth.suspended"))
    if limit and strikes >= limit:
        suspend_user(g.user["id"], "Printing or capturing the book's pages is not allowed.", None, dict(kind=kind))
        return jsonify(suspended=True, redirect=url_for("auth.suspended"))
    return jsonify(ok=True, strikes=strikes, limit=limit)
