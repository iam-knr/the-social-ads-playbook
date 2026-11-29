# Ebook reader

A login-only reader for a paid book: public landing page with free chapter previews, a
"request your copy" form, per-chapter notes, and screenshot tracing that suspends an
account until an admin restores it.

## Layout

```
reader/
  app/            Flask app (auth, book serving, notes, admin, public pages)
  app/templates/  Jinja templates (landing, preview, reader shell, admin)
  app/static/     app.css, landing.css, book-guard.js, notes.js
  tools/          make_fingerprints.py, make_dev_book.py (sample book for dev/test)
  tests/test_app.py  end-to-end smoke test
  dev.sh          local server on :8000
  DEPLOY.md       VPS + Docker + GitHub Actions deploy
dist/web          built book (git-ignored) - produced by the private build.py
dist/preview      free sample chapters used by the landing page
```

## Run locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r reader/requirements.txt
cd reader && ./dev.sh
```

With no book present, `dev.sh` generates a sample one first, prints a dev admin
password, and serves on http://127.0.0.1:8000. The real book: run the private
`build.py`, then `BOOK_DIR=../dist/web ./dev.sh`.

## Test

```bash
.venv/bin/python reader/tests/test_app.py
```

Builds a throwaway sample book in a temp dir, then checks sign-in, forced password
change, gating, watermarked pages, notes, screenshot matching, suspension, admin
reactivate/reset, CSRF rejection, and the public landing, preview and request form.

## Public flow

- `/` landing, chapter previews in a popup, request form (paperback vs digital), support email.
- `POST /request` upserts a row in `leads`; admin reads them under Admin > Copy requests.
- `/preview/<slug>` renders a sample chapter from `PREVIEW_DIR`. Plain HTML, no overlay,
  nothing from the paid book.

## Screenshot policy

Screenshots are not blocked. PrintScreen records the event and suspends the account at
once; print/save stay strike-based (`capture_key_strikes`, default 1). Book screenshots
pasted into notes are matched against the book's own images (SIFT) and suspend the
account. Only an admin restores access (Admin > Users > Reactivate). Pages carry a faint
email watermark so a leak can be traced to an account.

## Deploy

See `reader/DEPLOY.md`. Short version: push to the private repo, GitHub Actions builds
the image, `docker compose pull && docker compose up -d` on the VPS.
