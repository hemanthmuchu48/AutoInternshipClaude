# AutoInternship web platform

A web app built on this repository's internship tools. Students sign up, upload a resume, and get a dashboard of internships from the public SimplifyJobs, speedyapply and vanshb03 lists, deduplicated and scored against their profile. Claude analyzes postings, reviews fit and drafts applications. Nothing reaches an employer until the student reviews the draft, approves it and submits it on the employer's own site.

- **Backend:** FastAPI, SQLAlchemy 2 (SQLite by default, PostgreSQL supported), Anthropic Python SDK. Reuses `internship-application/scripts/find_internships.py` and `fetch_posting.py` as libraries.
- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS 4.
- **Deployment:** a single Docker image serves the API and the built frontend.

Architecture, the gaps it closes and the roadmap: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Features

| Area | What it does |
|---|---|
| Accounts | Email and password sign-up (scrypt hashes), httpOnly session cookie, password change (signs out other sessions), account deletion that removes every record and the resume file. |
| Profile & resume | Upload PDF, DOCX or TXT (5 MB). Claude reads it into a structured profile; without AI, a heuristic parser still finds contacts, links and skills. Profile fields match the Chrome extension's `profile.json`, so the profile exports straight to the extension. |
| Discovery | Pulls the public lists every 6 hours (and on demand), merges duplicates across lists by company + role + location + link keys, and marks postings closed when they leave every list. Students can add any posting by link (Greenhouse, Lever, Ashby, Workday and more; never LinkedIn). |
| Matching | Every posting gets a 0–100 score from role type, skills, location and work mode, term, freshness and eligibility (degree level, sponsorship), with the reasons and concerns shown. Claude's fit review adds strengths, gaps and talking points from the full description. |
| Search | Text search, company, location, skill, role type, remote, term, posted-within, minimum match; sort by match, newest or company; hide postings. Filters live in the URL. |
| Posting details | Fetches the full description and the form's questions from the employer's job board (1 request/second per site), screens eligibility (citizenship, clearance, degree, dates) against the profile, and runs a Claude role analysis. |
| Applications | Track and prepare: status pipeline (saved → preparing → ready → applied → interviewing → offer / rejected / withdrawn), follow-up dates, notes, timeline, CSV export. |
| AI drafts | Claude drafts a cover letter and answers to the form's questions using only facts from the profile. Missing facts become `[placeholders]` that block approval. |
| Approval gate | Approving needs an explicit "I read it and it's true" confirmation. Editing an approved draft resets it to a draft. An application with an unapproved draft can't be marked applied. The platform never submits anything. |
| Notifications | In-app alerts (and optional email digests) for new postings above each student's threshold, plus follow-up reminders. |

## Run it locally

Needs Python 3.11+ and Node 20.19+.

```powershell
cd platform/backend
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt     # macOS/Linux: .venv/bin/pip
copy .env.example .env                                # optional; add ANTHROPIC_API_KEY to enable AI
cd ../frontend
npm ci
npm run build
cd ../..
platform/backend/.venv/Scripts/python -m uvicorn app.main:app --app-dir platform/backend --port 8000
```

Open http://localhost:8000. The first discovery run starts a few seconds after launch and takes under a minute.

**Frontend development with hot reload:** keep the backend running on port 8000 and run `npm run dev` in `platform/frontend`. Then open http://localhost:5173 (Vite proxies `/api` to the backend).

**Enabling AI:** set `ANTHROPIC_API_KEY` in `platform/backend/.env`. Or sign in with `ant auth login` and set `AI_ENABLED=true`. The default model is `claude-opus-5-5` at `medium` effort. Requests opt into Anthropic's server-side refusal fallbacks (`fallbacks: "default"`): if Claude declines a request, the API retries it on a fallback model. Without AI, everything except resume AI parsing, role analysis, fit reviews and drafting still works.

## Tests

```powershell
cd platform/backend
.venv\Scripts\python -m pytest -q
cd ../frontend
npm run typecheck
```

The backend suite (25 tests) covers auth and CSRF, rate limiting, profile validation, resume parsing and upload checks, discovery deduplication and closing, filters and scoring, notifications, the AI endpoints (with a fake Anthropic client), the application approval gate, isolation between users, follow-up reminders, CSV safety and LinkedIn rejection. Tests never touch the network.

## Environment variables

All are optional in development. In production, `SECRET_KEY` is required.

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | `production` requires `SECRET_KEY`, turns on secure cookies, and hides the API docs and CORS. |
| `SECRET_KEY` | dev: random, kept in `data/.dev_secret_key` | Signs session tokens. Use 32+ random characters: `python -c "import secrets; print(secrets.token_urlsafe(48))"`. |
| `DATABASE_URL` | `sqlite:///platform/backend/data/app.db` | Any SQLAlchemy URL. For PostgreSQL, install `psycopg[binary]` and use `postgresql+psycopg://user:pass@host/db`. |
| `TOKEN_HOURS` | `168` | Session length. |
| `COOKIE_SECURE` | `true` in production | Send the session cookie over HTTPS only. |
| `CORS_ORIGINS` | `http://localhost:5173` | Allowed origins in development (the Vite dev server). Production serves the frontend from the same origin and allows none. |
| `ANTHROPIC_API_KEY` | none | Enables the Claude features. |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Model for every AI call. |
| `AI_EFFORT` | `medium` | `low`, `medium`, `high`, `xhigh` or `max`. |
| `AI_ENABLED` | auto | `true` forces AI on (for example with an `ant auth login` profile and no key); `false` forces it off. |
| `UPLOAD_DIR` | `platform/backend/data/uploads` | Where resumes are stored (one folder per user, random file names). |
| `MAX_UPLOAD_MB` | `5` | Resume size limit. |
| `DISCOVERY_ENABLED` | `true` | Background list refresh and follow-up reminders. |
| `DISCOVERY_INTERVAL_HOURS` | `6` | How often the lists refresh. |
| `NOTIFY_MIN_SCORE` | `70` | Default alert threshold for new accounts. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | none, `587` | Optional email digests (STARTTLS). Email is off unless `SMTP_HOST` and `SMTP_FROM` are set. |
| `FRONTEND_DIST` | `platform/frontend/dist` | The built React app served at `/`. |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Read by uvicorn: proxies whose `X-Forwarded-For` is trusted. Set it to your reverse proxy's address. |

## Deploy

```powershell
docker build -t autointernship .
docker run -d -p 8000:8000 -v autointernship-data:/data -e SECRET_KEY=<random 48 chars> -e ANTHROPIC_API_KEY=<key> autointernship
```

The image has not been built or tested yet, so check it before relying on it. Build from the repository root (the image includes `internship-application/scripts`). The image runs as a non-root user, stores the SQLite database and resumes in the `/data` volume, and has a health check on `/api/health`.

Before going live:

- Put it behind HTTPS (any reverse proxy or a platform's load balancer) and set `FORWARDED_ALLOW_IPS` to the proxy.
- Run **one** app process. The discovery scheduler and the rate limiter live in memory. To scale out, move discovery to a single worker (or a cron job calling `POST /api/discovery/run`) and the rate limiter to Redis.
- For more than a handful of concurrent users, use PostgreSQL. Tables are created on startup. Add Alembic before changing the schema of a live database.
- Back up `/data`: it holds the database and the resumes.

## API

All endpoints are under `/api`, return JSON, and need the session cookie except register, login and health. Unsafe methods need the `X-Requested-With: fetch` header (CSRF protection). Interactive docs: `/api/docs` (development only).

| Endpoint | Purpose |
|---|---|
| `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` | Sessions |
| `POST /auth/change-password`, `DELETE /auth/account` | Account |
| `GET/PUT /profile`, `POST/GET/DELETE /profile/resume`, `GET /profile/export` | Profile and resume |
| `GET/PUT /settings` | Notification settings |
| `GET /internships`, `GET /internships/facets`, `GET /internships/{id}` | Search and details |
| `POST /internships/{id}/refresh`, `/analyze`, `/match`; `POST/DELETE /internships/{id}/hide` | Posting actions |
| `POST /internships/from-url` | Add a posting by link |
| `GET /discovery/status`, `POST /discovery/run` | List refresh |
| `GET/POST /applications`, `GET /applications/stats`, `GET /applications/export.csv` | Applications |
| `GET/PATCH/DELETE /applications/{id}`, `POST /applications/{id}/draft`, `/approve`, `/discard-draft` | One application |
| `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/read-all`, `DELETE /notifications/{id}` | Alerts |
| `GET /dashboard`, `GET /health` | Overview, health check |

## Ground rules the code enforces

- Only public lists and employers' own job boards are read, politely (1 request/second per site, cached). LinkedIn links are refused. Nothing logs in to job sites, solves CAPTCHAs or bypasses bot checks.
- Nothing is ever submitted to an employer. Students submit on the employer's site themselves, after approving the draft.
- AI drafts use only facts from the student's profile. Posting text is passed to Claude as untrusted data, and gender, ethnicity, veteran and disability answers are never sent to Claude.
- API keys and secrets come only from environment variables.
