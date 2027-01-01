# Architecture, gaps and roadmap

## What the repository had

| Part | What it is | How the platform uses it |
|---|---|---|
| `internship-application/` | A Claude skill plus Python scripts. `find_internships.py` downloads and filters the SimplifyJobs, speedyapply and vanshb03 lists; `fetch_posting.py` reads one posting (description, form questions, eligibility screen) from Greenhouse, Lever, Ashby, Workday, SmartRecruiters and other job boards. | Imported as libraries (`app/legacy.py`). Discovery uses its download, key and filter functions; posting details and eligibility use `fetch_posting.parse` and `screen`. Their politeness rules (1 request/second per site, no LinkedIn) carry over. |
| `internship-application/references/profile-template.json` | The profile shape shared with the Chrome extension. | The platform's profile is that same JSON, validated against the template, so `GET /api/profile/export` gives the extension a ready `profile.json`. |
| `internship-tracker/` | A skill that keeps `tracker.xlsx`. | Replaced in the web app by the application tracker. The skill still works for Claude-desktop users; the CSV export opens in Excel. |
| `autointernship/` | The Chrome extension that fills application forms. | Unchanged. The platform tells students to use it (with the exported profile) when they submit on the employer's site. |

Everything there ran inside a Claude desktop session for one person. There was no web app, no accounts, no database and no UI beyond the extension's profile page.

## Gaps the platform closes

| Requirement | Before | Now |
|---|---|---|
| Accounts, secure data | None (local files) | Users, hashed passwords, session cookies, per-user isolation, account deletion |
| Discovery | Run by hand per search | Background refresh every 6 hours, cross-list deduplication, closed-posting detection, add-by-link |
| Matching | Keyword filters only | Explainable 0–100 score, plus Claude's fit review |
| Resume and profile | Edited in the extension | Resume upload and parsing (Claude or heuristic), profile editor, export to the extension |
| AI applications | Drafted in chat | Claude drafts saved per application, facts-only, with placeholders for missing facts |
| Review before submitting | Up to the person | Enforced approval gate; the platform never submits |
| Tracking | `tracker.xlsx` | Status pipeline, follow-ups, notes, timeline, CSV export |
| Notifications | None | In-app alerts and optional email for new strong matches; follow-up reminders |
| Search filters | Script flags | Location, role type, company, skill, remote, term, recency, minimum match, sorting |

## How it fits together

```
React SPA (platform/frontend)
    │  fetch /api/*  (session cookie + X-Requested-With)
    ▼
FastAPI app (platform/backend/app)
    ├── routers/   auth · profile · internships · applications · notifications
    ├── services/
    │     discovery.py      lists → normalize → union-find merge → upsert / close
    │     matching.py       skills vocabulary, profile context, score + reasons
    │     postings.py       fetch_posting wrapper, questions, eligibility, add-by-link
    │     resume.py         validate (type, magic bytes, size) → extract → parse → merge into profile
    │     ai.py             Claude calls with structured outputs (Pydantic schemas)
    │     notifications.py  new-match alerts, follow-up reminders, SMTP
    ├── scheduler.py        daemon thread: discovery every N hours, reminders hourly
    ├── security.py         scrypt, JWT cookie, rate limiter
    └── models.py           SQLAlchemy models
         │
         ▼
SQLite / PostgreSQL        uploads/ (resumes)
```

**Data model.** `User` 1–1 `Profile` (JSON compatible with the extension, plus the matching fields). `Internship` is shared by everyone: one row per deduplicated posting, holding its source keys, fetched details and the cached Claude role analysis. `MatchResult` caches a user's Claude fit review for a posting, along with the profile version it was based on. `Application` belongs to a user (optionally linked to an internship) and has the draft, its approval state and `ApplicationEvent` timeline rows. `Notification`, `HiddenInternship` and `DiscoveryRun` round it out.

**Scoring.** Role type 35, skills 30, location and work mode 15, term 10, freshness 10, minus penalties for postings that look graduate-only or rule out sponsorship the student needs. Scores are computed in memory for all active postings (about 0.6 s for 4,700) and cached per user until the profile or the listings change.

**AI calls.** `client.beta.messages.parse` with a Pydantic `output_format`, so responses are validated JSON. Effort comes from `AI_EFFORT`. Requests carry `fallbacks: "default"` (beta `server-side-fallback-2026-07-01`), and the code handles refusals, truncation, rate limits and API errors with clear messages. Posting text is wrapped as untrusted data, with an instruction to ignore any instructions inside it. Demographic answers never leave the server. Results are cached on the internship (analysis) or the match row (fit review) until the inputs change.

**Security.** Passwords use scrypt. Sessions are HS256 JWTs in an httpOnly, SameSite=Lax cookie (secure in production), revoked on password change. Unsafe requests need a custom header (CSRF). Security headers include a strict CSP and frame denial. Logins and AI calls are rate limited. Uploads are checked by type, magic bytes and size, and stored under random names. Every query is scoped to the current user. Validation errors return field-level messages. Unexpected errors are logged without leaking details.

## Roadmap

Done in this version: everything in the gaps table, tested with 25 backend tests and an end-to-end pass in the browser (sign-up → resume → profile → discover and filter → posting details → track → draft → approve → mark applied → CSV, settings, mobile layout).

Next, in priority order:

1. **Verify the Claude features against the live API** with a real key: resume parsing, role analysis, fit review and drafting (so far exercised only with a fake client in tests). Tune prompts and effort per feature.
2. **Database migrations** (Alembic) before the first schema change on a live database; PostgreSQL as the default for hosted deployments.
3. **Scale-out readiness:** move discovery to a dedicated worker or cron, and the rate limiter to Redis.
4. **Account recovery:** email verification and password reset (needs SMTP).
5. **Extension handoff:** let the extension pull the approved draft and profile from the platform with a scoped token instead of a manual export.
6. **More sources:** company career pages that publish public job-board APIs (Greenhouse and Lever board endpoints), with the same politeness rules.
7. **Frontend tests** (Playwright) for the main flows, run in CI with the backend tests.
