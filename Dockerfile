# AutoInternship web platform: one image serving the API and the built React app.
#   docker build -t autointernship .
#   docker run -p 8000:8000 -e SECRET_KEY=... -e ANTHROPIC_API_KEY=... -v autointernship-data:/data autointernship
# Build from the repository root: the backend reuses internship-application/scripts.

# ---- Frontend build ----
FROM node:24-alpine AS frontend
WORKDIR /build
COPY platform/frontend/package.json platform/frontend/package-lock.json ./
RUN npm ci
COPY platform/frontend/ ./
RUN npm run build

# ---- Runtime ----
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    DATABASE_URL=sqlite:////data/app.db \
    UPLOAD_DIR=/data/uploads \
    FRONTEND_DIST=/app/platform/frontend/dist \
    FORWARDED_ALLOW_IPS=127.0.0.1
WORKDIR /app

COPY platform/backend/requirements.txt platform/backend/requirements.txt
RUN pip install --no-cache-dir -r platform/backend/requirements.txt

COPY internship-application/scripts internship-application/scripts
COPY internship-application/references internship-application/references
COPY platform/backend/app platform/backend/app
COPY --from=frontend /build/dist platform/frontend/dist

RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown app /data
USER app
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"

# One worker: the discovery scheduler runs inside the process (see platform/README.md before scaling out).
# Behind a reverse proxy, set FORWARDED_ALLOW_IPS to the proxy's address so rate limits see real client IPs.
CMD ["uvicorn", "app.main:app", "--app-dir", "platform/backend", "--host", "0.0.0.0", "--port", "8000"]
