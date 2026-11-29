"""Public pages: the landing page, the copy request form and chapter previews.

None of this touches the paid book. Previews are separate HTML files built with
the book, so a visitor reads a chapter without an account and without any of the
reader overlay.
"""
import json
import os
import re
import time

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for

from . import db as dbm
from . import client_ip

bp = Blueprint("site", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
INTENTS = {
    "paperback": "Bought the paperback",
    "digital": "Digital only",
    "both": "Both / not decided",
}
SLUG_RE = re.compile(r"^[a-z0-9-]+$")


def preview_chapters():
    """Chapter previews, read from PREVIEW_DIR (a build artefact, not the book)."""
    root = current_app.config["PREVIEW_DIR"]
    manifest = os.path.join(root, "index.json")
    chapters = []
    if os.path.isfile(manifest):
        try:
            with open(manifest, encoding="utf-8") as fh:
                for item in json.load(fh):
                    slug = str(item.get("slug", ""))
                    if SLUG_RE.match(slug) and os.path.isfile(os.path.join(root, slug + ".html")):
                        chapters.append({"slug": slug, "title": item.get("title") or slug,
                                         "teaser": item.get("teaser", "")})
        except (OSError, ValueError):
            chapters = []
    return chapters


@bp.get("/")
def landing():
    chapters = preview_chapters()
    d = dbm.get_db()
    requests_count = d.execute("SELECT COUNT(*) c FROM leads").fetchone()["c"]
    return render_template("landing.html", chapters=chapters, intents=INTENTS,
                           requests_count=requests_count, sent=request.args.get("sent") == "1",
                           thanks=request.args.get("thanks") == "1")


@bp.get("/preview/<slug>")
def preview(slug):
    if not SLUG_RE.match(slug or ""):
        abort(404)
    root = current_app.config["PREVIEW_DIR"]
    path = os.path.join(root, slug + ".html")
    if not os.path.isfile(path):
        abort(404)
    with open(path, encoding="utf-8") as fh:
        body = fh.read()
    chapters = preview_chapters()
    title = next((c["title"] for c in chapters if c["slug"] == slug), slug)
    idx = next((i for i, c in enumerate(chapters) if c["slug"] == slug), 0)
    prev_c = chapters[idx - 1] if idx > 0 else None
    next_c = chapters[idx + 1] if idx + 1 < len(chapters) else None
    return render_template("preview.html", body=body, title=title, slug=slug,
                           chapters=chapters, prev_c=prev_c, next_c=next_c)


@bp.post("/request")
def request_copy():
    name = (request.form.get("name") or "").strip()[:120]
    email = (request.form.get("email") or "").strip().lower()[:200]
    phone = (request.form.get("phone") or "").strip()[:40]
    intent = (request.form.get("intent") or "").strip()
    message = (request.form.get("message") or "").strip()[:2000]
    if not name or not EMAIL_RE.match(email) or intent not in INTENTS:
        return render_template("landing.html", chapters=preview_chapters(), intents=INTENTS,
                               requests_count=0, sent=False, thanks=False,
                               error="Please add your name, a valid email and pick one option.",
                               form=dict(name=name, email=email, phone=phone, intent=intent, message=message)), 400
    d = dbm.get_db()
    now = int(time.time())
    d.execute("""INSERT INTO leads(name,email,phone,intent,message,status,ip,created_at,updated_at)
                 VALUES(?,?,?,?,?, 'new', ?,?,?)
                 ON CONFLICT(email) DO UPDATE SET name=excluded.name, phone=excluded.phone,
                   intent=excluded.intent, message=excluded.message, updated_at=excluded.updated_at""",
              (name, email, phone, intent, message, client_ip(), now, now))
    d.commit()
    dbm.log_event("lead_request", None, None, {"email": email, "intent": intent}, client_ip())
    return redirect(url_for("site.landing", thanks="1") + "#request")


@bp.get("/support")
def support():
    return redirect(url_for("site.landing") + "#support")
