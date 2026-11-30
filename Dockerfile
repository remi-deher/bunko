FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends chromium weston ca-certificates fonts-dejavu-core && rm -rf /var/lib/apt/lists/* && ln -s /usr/bin/chromium /usr/bin/google-chrome-stable
RUN apt-get update && apt-get install -y --no-install-recommends xvfb && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN python -c "import urllib.request; urllib.request.urlretrieve('https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb','/tmp/chrome.deb')" && rm /usr/bin/google-chrome-stable && apt-get update && apt-get install -y --no-install-recommends /tmp/chrome.deb && rm -f /tmp/chrome.deb && rm -rf /var/lib/apt/lists/*
COPY . .
RUN mkdir -p /home/manga && chown -R 1000:1000 /app /home/manga
ENV PYTHONPATH=/app/src HOME=/home/manga MANGA_DATA=/data XDG_RUNTIME_DIR=/tmp/manga-runtime PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "mkdir -p /tmp/manga-runtime && chmod 700 /tmp/manga-runtime && exec uvicorn rayon.api.app:app --host 0.0.0.0 --port 8000"]
