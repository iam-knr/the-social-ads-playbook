# Build context: the repo root (the folder that holds build.py, reader/ and dist/).
# The book must be built first: python3 build.py --no-pdf  (creates dist/web)
# Base image policy: python 3.12 on Debian slim, pinned to the minor series. Bump it
# deliberately; pin by digest (@sha256:...) if the build must be bit-identical.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY reader/requirements.txt .
RUN pip install -r requirements.txt
COPY reader/app ./app
COPY reader/tools ./tools
COPY dist/ ./dist/
RUN python tools/make_fingerprints.py dist/web/assets/shots fingerprints.npz \
 && useradd --system --uid 10001 --home-dir /srv --shell /usr/sbin/nologin reader \
 && mkdir -p /data && chown -R reader:reader /srv /data
ENV BOOK_DIR=/srv/dist/web PREVIEW_DIR=/srv/dist/preview FINGERPRINTS=/srv/fingerprints.npz DATA_DIR=/data COOKIE_SECURE=1
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
USER reader
CMD ["gunicorn","-w","2","-b","0.0.0.0:8000","--timeout","60","app:create_app()"]
