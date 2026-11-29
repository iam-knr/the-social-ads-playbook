# Deploy on the Hostinger VPS

Login-only reader. No GitHub Pages. The book is served only after sign-in.

## 1. One time: GitHub
1. Keep the repo PRIVATE (the book is paid content).
2. Put this `reader/` folder in the repo root next to `build.py`.
3. `.github/workflows/reader.yml` is already in place inside `reader/`. Copy the whole folder as is.
4. Push to main. Actions builds the book and publishes the image to ghcr.io (private package).

## 2. One time: VPS (Ubuntu, Docker installed)
    mkdir -p /opt/reader && cd /opt/reader
    # copy docker-compose.yml and .env.example here
    cp .env.example .env && nano .env      # set SECRET_KEY, ADMIN_EMAIL, ADMIN_PASSWORD
    echo YOUR_GITHUB_TOKEN | docker login ghcr.io -u iam-knr --password-stdin   # token with read:packages
    docker compose pull && docker compose up -d

SECRET_KEY: `python3 -c "import secrets;print(secrets.token_hex(32))"`

## 3. HTTPS
Point a subdomain (for example read.adsmentor.in) to the VPS IP. Use `deploy/nginx.conf.example`, then `certbot --nginx -d read.adsmentor.in`.

## 4. First sign-in
Open the site, sign in with ADMIN_EMAIL and ADMIN_PASSWORD. You are asked to set your own password. Then Admin > Users > Add user.

## Updating the book
Push to main. On the VPS: `docker compose pull && docker compose up -d`. Users and notes live in the `reader-data` volume and are kept.

## Rollback
Every build is pushed twice: `:latest` and `:<git sha>`. Rolling back is redeploying an earlier sha; the data volume is untouched.

    docker compose ps --format '{{.Image}}'                 # what is running now
    docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' $(docker compose images -q reader)
    # start the previous build (any sha from the Actions run or from `docker image ls`)
    docker pull ghcr.io/iam-knr/ebook-reader:<sha>
    docker tag  ghcr.io/iam-knr/ebook-reader:<sha> ghcr.io/iam-knr/ebook-reader:latest
    docker compose up -d --no-deps reader
    docker compose logs --tail=50 reader && curl -fsS http://127.0.0.1:8000/healthz

To pin a version permanently, put the sha in `.env` as `READER_TAG=<sha>` (`docker compose` already reads it) and `docker compose pull && docker compose up -d`.
If the database has to go back too, restore the last backup (previous section) before starting the old image - the schema only moves forward.

The container runs as uid 10001 (`reader`), not root. A `reader-data` volume created by an older root image is root-owned, so once after the first non-root deploy:

    docker compose run --rm --user root reader chown -R 10001:10001 /data

## Backup
    docker run --rm -v reader_reader-data:/d -v $PWD:/b alpine tar czf /b/reader-backup.tgz -C /d .

## Lost password
Admin > Users > Manage > Reset password. A temporary password is shown once. If the admin loses theirs: `docker compose exec reader python -c "from app import create_app;from app import db,hash_pw;a=create_app();ctx=a.app_context();ctx.push();d=db.get_db();d.execute('UPDATE users SET password_hash=?,must_change_password=1,session_version=session_version+1 WHERE email=?',(hash_pw('TempPass-12345'),'kailas@adsmentor.in'));d.commit()"`

## What the protections do and do not do
- Book pages need a login and carry the reader's email as a faint watermark. Print and save shortcuts are blocked (strike limit in Admin > Settings).
- Screenshots are deliberately not blocked: pressing PrintScreen records a `capture_key` event and suspends the account on the spot. The reader is told why and gets the support email.
- Book screenshots uploaded to notes are matched against the book's own images (SIFT). A match suspends the account and keeps the upload for review.
- Only an admin restores access: Admin > Users > (user) > Reactivate account. Admin > Users > Flagged lists the matched uploads.
- A browser cannot see an operating system screenshot on every platform, or a phone camera. Treat this as a deterrent, with the watermark as the way to trace a leak.

## Public pages
- `/` is public: hero, chapter previews in a popup, and the "Request your copy" form (paperback or digital). Requests land in Admin > Copy requests.
- `/preview/<slug>` serves the free sample chapters from `PREVIEW_DIR` (default: the `preview/` folder beside `dist/web`). Build them with the book; they are plain HTML with no reader overlay.
- Nothing public touches the paid pages: `/book/...` still requires sign-in.
- Local dev needs `COOKIE_SECURE=0` (plain http drops Secure cookies). `dev.sh` sets it for you; production keeps the default `1` behind HTTPS.
