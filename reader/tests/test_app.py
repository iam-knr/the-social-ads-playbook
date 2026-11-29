import io, os, re, sys, tempfile, glob
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
d = tempfile.mkdtemp()
book_dir = os.environ.get("BOOK_DIR") or os.path.join(d, "web")
shots_dir = os.path.join(book_dir, "assets", "shots")
fp = os.path.join(d, "fp.npz")
if not os.path.isdir(shots_dir):
    # No real book on disk: build the sample one so the whole flow is exercised.
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import make_dev_book
    make_dev_book.main(book_dir, fp)
os.environ.update(DATA_DIR=d, SECRET_KEY="x"*32, ADMIN_EMAIL="admin@t.com", ADMIN_PASSWORD="AdminPass12345",
                  BOOK_DIR=book_dir, FINGERPRINTS=os.environ.get("FINGERPRINTS") or fp)
from app import create_app
from PIL import Image
app = create_app(); c = app.test_client()

def tok(client):
    r = client.get("/login"); return re.search(r'name="csrf" value="([^"]+)"', r.text).group(1) if hasattr(r,'text') else re.search(r'name="csrf" value="([^"]+)"', r.get_data(as_text=True)).group(1)
def login(client, e, p):
    t = tok(client); return client.post("/login", data=dict(email=e, password=p, csrf=t), follow_redirects=False)

# unauth gating
assert c.get("/book/index.html").status_code in (302, 401), "book open!"
assert c.get("/dashboard").status_code in (302, 401)
# admin login
r = login(c, "admin@t.com", "AdminPass12345"); print("admin login", r.status_code, r.headers.get("Location"))
t = re.search(r'name="csrf" value="([^"]+)"', c.get("/set-password").get_data(as_text=True)).group(1)
c.post("/set-password", data=dict(csrf=t, current="AdminPass12345", new="AdminNewPass123", confirm="AdminNewPass123"))
c = app.test_client(); login(c, "admin@t.com", "AdminNewPass123")
r = c.get("/admin/users"); assert r.status_code == 200, r.status_code
# create user
t = re.search(r'name="csrf" value="([^"]+)"', c.get("/admin/users/new").get_data(as_text=True)).group(1)
r = c.post("/admin/users/new", data=dict(csrf=t, email="u@t.com", name="Uma", role="user", mode="generate"))
html = r.get_data(as_text=True); pw = re.search(r'id="pw">([^<]+)<', html).group(1); print("created, pw len", len(pw))
for p in ("/admin/events", "/admin/settings", "/admin/users/bulk", "/admin/users/2"):
    assert c.get(p).status_code == 200, p
# user flow
u = app.test_client()
r = login(u, "u@t.com", pw); print("user login ->", r.headers.get("Location"))
r = u.get("/book/index.html"); print("book before pw change", r.status_code, r.headers.get("Location"))
t = re.search(r'name="csrf" value="([^"]+)"', u.get("/set-password").get_data(as_text=True)).group(1)
r = u.post("/set-password", data=dict(csrf=t, current=pw, current_password=pw, new="MyOwnPass12345", new_password="MyOwnPass12345", confirm="MyOwnPass12345", confirm_password="MyOwnPass12345"), follow_redirects=True)
print("setpw", r.status_code, "Dashboard" in r.get_data(as_text=True)[:3000] or r.request.path)
u2 = app.test_client(); r = login(u2, "u@t.com", "MyOwnPass12345"); print("relogin new pw ->", r.status_code, r.headers.get("Location"))
u = u2
r = u.get("/book/index.html"); assert r.status_code == 200; assert b"am-root" in r.data; print("book served with overlay")
assert b"u@t.com" in r.data
csrf = re.search(rb'data-csrf="([^"]+)"', r.data).group(1).decode()
H = {"X-CSRF-Token": csrf}
n = u.post("/api/notes", json=dict(title="T", body="hello"), headers=H).get_json(); print("note", n["id"])
# external image passes
buf = io.BytesIO(); Image.effect_noise((400, 300), 80).convert("RGB").save(buf, "PNG"); buf.seek(0)
r = u.post(f"/api/notes/{n['id']}/images", data={"file": (buf, "a.png")}, headers=H); print("external", r.status_code, r.get_json())
# internal shot -> suspend
shot = sorted(glob.glob(os.path.join(shots_dir, "*.png")))[5]
r = u.post(f"/api/notes/{n['id']}/images", data={"file": (open(shot, "rb"), "s.png")}, headers=H); print("internal", r.status_code, r.get_json())
r = u.get("/book/index.html", follow_redirects=False); print("after suspend book ->", r.status_code, r.headers.get("Location"))
r = u.get("/suspended"); print("suspended page has support:", b"kailas@adsmentor.in" in r.data)
# admin sees flag + reactivates
r = c.get("/admin/users/2"); print("admin sees shot_match:", b"shot_match" in r.data)
t = re.search(r'name="csrf" value="([^"]+)"', r.get_data(as_text=True)).group(1)
print("unsuspend", c.post("/admin/users/2/unsuspend", data=dict(csrf=t)).status_code)
# a screenshot suspends at once (no blocking in the browser)
u3 = app.test_client(); login(u3, "u@t.com", "MyOwnPass12345")
r = u3.get("/book/index.html"); tok = re.search(rb'data-csrf="([^"]+)"', r.data).group(1).decode()
r = u3.post("/api/event", json=dict(kind="PrintScreen", page="/book/index.html"), headers={"X-CSRF-Token": tok})
print("PrintScreen ->", r.status_code, r.get_json())
assert r.get_json().get("suspended") is True
print("book after screenshot ->", u3.get("/book/index.html").headers.get("Location"))
print("admin reactivates ->", c.post("/admin/users/2/unsuspend", data=dict(csrf=t)).status_code)
# reset pw
r = c.post("/admin/users/2/reset-password", data=dict(csrf=t)); print("reset", r.status_code, b"New temporary password" in r.data)
# csrf enforced
print("no csrf ->", app.test_client().post("/login", data=dict(email="a", password="b")).status_code)
# self suspend blocked, last admin
r = c.post("/admin/users/1/suspend", data=dict(csrf=t), follow_redirects=True); print("self-suspend blocked:", b"cannot suspend yourself" in r.data)
# public landing, preview and copy request
pub = app.test_client()
r = pub.get("/"); assert r.status_code == 200 and b"kailas@adsmentor.in" in r.data, "landing"
r = pub.get("/preview/preview-1"); assert r.status_code == 200 and b"Free preview" in r.data, "preview"
assert pub.get("/preview/../../etc/passwd").status_code == 404
t = re.search(r'name="csrf" value="([^"]+)"', pub.get("/").get_data(as_text=True)).group(1)
r = pub.post("/request", data=dict(csrf=t, name="Ravi", email="ravi@t.com", intent="digital", phone="99"))
print("request ->", r.status_code, r.headers.get("Location"))
r = pub.post("/request", data=dict(csrf=t, name="X", email="bad", intent="digital"))
print("bad request blocked:", r.status_code == 400)
r = c.get("/admin/leads"); assert b"ravi@t.com" in r.data and b"Digital only" in r.data; print("lead in admin panel")

# regression: two gunicorn workers booting together on an empty database must both start
# (this crashed with UNIQUE constraint failed: users.email before bootstrap_admin was idempotent)
import multiprocessing as mp
def _boot(dirp, barrier, q):
    os.environ.update(DATA_DIR=dirp, ADMIN_EMAIL="boot@t.com", ADMIN_PASSWORD="T" + os.urandom(8).hex())
    barrier.wait()
    try:
        create_app()
        q.put("ok")
    except Exception as e:
        q.put(f"err {e!r}")
ctx_mp = mp.get_context("fork")
bd = tempfile.mkdtemp(); barrier = ctx_mp.Barrier(2); q = ctx_mp.Queue()
ps = [ctx_mp.Process(target=_boot, args=(bd, barrier, q)) for _ in range(2)]
[p.start() for p in ps]; [p.join(60) for p in ps]
boot_results = sorted(q.get(timeout=5) for _ in ps)
print("concurrent bootstrap ->", boot_results)

checks = {
    "suspended page has support": b"kailas@adsmentor.in" in u.get("/suspended").data,
    "admin sees shot_match": b"shot_match" in c.get("/admin/users/2").data,
    "concurrent bootstrap both start": boot_results == ["ok", "ok"],
}
failed = [k for k, ok in checks.items() if not ok]
print("OK" if not failed else "FAILED: " + ", ".join(failed))
sys.exit(1 if failed else 0)
