# syntax=docker/dockerfile:1
# Images de base figées par empreinte : Dependabot propose les mises à jour (voir .github/dependabot.yml).

# 1. Interface : construite par Vite ; seul le dossier dist/ passe dans l'image finale (ni Node.js ni node_modules).
FROM node:26-slim@sha256:0266f6c9d930c7e62881a56f737231ea23fc02b0e96703da0784a09032f71389 AS interface
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2. Application Python
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# INSTALL_BROWSER=false : image « slim » sans Chrome ni Weston (EpsilonSoft indisponible, le reste fonctionne).
ARG INSTALL_BROWSER=true
ARG VERSION=dev
ARG REVISION=unknown

LABEL org.opencontainers.image.title="Bunko" \
      org.opencontainers.image.description="Bibliothèque de mangas auto-hébergée" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}"

# Google Chrome, le même navigateur qu'une session de bureau. Le paquet Debian chromium est reconnu autrement.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates tini \
    && if [ "$INSTALL_BROWSER" = true ]; then \
         apt-get install -y --no-install-recommends weston fonts-dejavu-core libgtk-3-0t64 libdbus-glib-1-2 wget \
         && wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb \
         && apt-get install -y --no-install-recommends /tmp/chrome.deb \
         && rm /tmp/chrome.deb; \
       fi \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-browser.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && if [ "$INSTALL_BROWSER" = true ]; then \
         pip install --no-cache-dir -r requirements-browser.txt; \
       fi


COPY src ./src
COPY --from=interface /build/dist ./frontend/dist
COPY docker/entrypoint.sh /usr/local/bin/bunko-entrypoint

ENV PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    HOME=/home/bunko \
    MANGA_DATA=/data \
    MANGA_LIBRARY_DIR=/library \
    BUNKO_HOST=0.0.0.0 \
    BUNKO_PORT=8000 \
    PUID=568 \
    PGID=568

RUN mkdir -p /data /library /home/bunko
VOLUME ["/data", "/library"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('BUNKO_PORT', '8000'), timeout=4)"]

ENTRYPOINT ["tini", "--", "bunko-entrypoint"]
CMD ["python", "-m", "bunko"]
