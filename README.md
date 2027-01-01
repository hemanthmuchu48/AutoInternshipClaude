<div align="center">

<img src="autointernship/icons/icon128.png" width="96" alt="AutoInternship logo">

# AutoInternship

**Find internships that fit you. Know why they fit. Apply with a draft you've approved.**

A full-stack internship platform that gathers thousands of openings, scores each one against your profile, drafts applications with Claude and tracks everything in one place.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React_19-20232A?logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS_4-06B6D4?logo=tailwindcss&logoColor=white)
![Claude](https://img.shields.io/badge/Claude_API-D97757?logo=anthropic&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)

[Quick start](#quick-start) · [Features](#features) · [How it works](#how-it-works) · [Status](#project-status) · [Docs](#documentation)

<img src="docs/images/dashboard.png" width="900" alt="Dashboard with profile strength, strong matches, new postings, top matches and the application pipeline">

</div>

## Why this exists

Internship hunting means checking several lists, rereading the same posting on each, guessing whether you fit, and losing track of where you applied. AutoInternship does the repetitive parts and leaves the decisions to you.

One refresh on 1 January 2027 loaded **5,341 open internships** and merged **1,999 duplicate listings**.

## Features

| | |
|---|---|
| **Automatic discovery** | Refreshes the public SimplifyJobs, speedyapply and vanshb03 lists every 6 hours, merges duplicates and retires closed postings. You can add others by link. |
| **Scores that explain themselves** | Every posting gets 0–100 for role, skills, location, term and freshness, with the reasons and concerns shown. |
| **Eligibility check** | Reads the full posting and flags citizenship, clearance, degree and date requirements against your profile. |
| **Resume to profile** | Upload a PDF, Word or text resume to fill in your profile. |
| **Claude role analysis and fit review** | Summarizes the role, then lays out your strengths, gaps and talking points. |
| **Claude application drafts** | Writes cover letters and answers from the facts in your profile. Anything missing becomes a `[placeholder]` for you to fill in. |
| **Application tracker** | Statuses from saved to offer, follow-up dates, notes, a timeline and CSV export. |
| **Alerts** | In-app alerts for strong new matches and due follow-ups, plus optional email digests. |

<table>
  <tr>
    <td width="50%"><img src="docs/images/discover.png" alt="Discover page with filters and scored internships"><br><b>Discover:</b> filter by company, location, skill, role, work mode, term and date.</td>
    <td width="50%"><img src="docs/images/posting.png" alt="Posting page with match score, eligibility check and score reasons"><br><b>Posting:</b> see your score, the reasons for it and your eligibility.</td>
  </tr>
  <tr>
    <td colspan="2" align="center"><img src="docs/images/application.png" width="70%" alt="Application workspace with a cover letter that needs review"><br><b>Application:</b> the draft must be approved before you can mark it submitted.</td>
  </tr>
</table>

<sub>Real postings with a fictional student. The screenshots were taken without an API key, so the Claude panels are switched off.</sub>

## You stay in control

- **The web app never submits an application.** You approve the draft, then submit it on the employer's site.
- **Unfinished drafts are blocked.** A leftover `[placeholder]` prevents approval, and editing an approved draft means approving it again.
- **Sources are respected.** It reads public lists and employers' job boards at no more than one request per second per site. It refuses LinkedIn links and never bypasses CAPTCHAs.
- **Sensitive answers stay private.** Gender, ethnicity, veteran and disability answers are never sent to Claude.

## Quick start

You need [Python 3.11+](https://www.python.org/downloads/) and [Node.js 20.19+](https://nodejs.org/).

**Windows (PowerShell)**

```powershell
git clone https://github.com/hemanthmuchu48/AutoInternshipClaude.git
cd AutoInternshipClaude
python -m venv platform/backend/.venv
platform/backend/.venv/Scripts/python -m pip install -r platform/backend/requirements.txt
npm --prefix platform/frontend ci
npm --prefix platform/frontend run build
platform/backend/.venv/Scripts/python -m uvicorn app.main:app --app-dir platform/backend --port 8000
```

**macOS and Linux:** use the same commands with `python3` for the venv step and `.venv/bin/python` in place of `.venv/Scripts/python`.

Open **http://localhost:8000** and create an account. The first set of internships loads in the background, usually in under a minute.

### Turn on Claude

Everything except the Claude features works without an API key. To enable them, copy `platform/backend/.env.example` to `platform/backend/.env`, set your key and restart:

```ini
ANTHROPIC_API_KEY=your-key-here
```

API usage is billed to your Anthropic account. Every setting is listed in the [platform guide](platform/README.md#environment-variables).

## How it works

```mermaid
flowchart LR
    A[Public internship lists] --> B[Merge duplicates]
    B --> C[(Database)]
    R[Resume and profile] --> D[Match score]
    C --> D
    D --> E[Claude review and draft]
    E --> F{You approve}
    F -- Edit --> E
    F -- Approved --> G[You submit on the employer's site]
    G --> H[Track and follow up]
```

| Layer | Built with |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4 |
| Backend | FastAPI, SQLAlchemy 2, Pydantic |
| Database | SQLite by default; PostgreSQL through `DATABASE_URL` |
| AI | Anthropic Python SDK with structured outputs |
| Security | scrypt password hashes, httpOnly session cookies, CSRF checks, rate limits, strict CSP |

```text
platform/                 The web app
  backend/                FastAPI API, matching, discovery, AI and tests
  frontend/               React app
internship-application/   Claude skill; its scripts also power the web app's discovery
internship-tracker/       Claude skill that maintains a tracker spreadsheet
autointernship/           Chrome extension that fills application forms
```

## Project status

| Area | Status |
|---|---|
| Backend | 25 automated tests pass on Python 3.12 |
| Main user flows | Checked in a browser with live postings, including phone-width layouts |
| Claude features | Implemented and tested with a simulated client; **not yet run against the live API** |
| PostgreSQL and email | Supported in code; not yet tested against live services |
| Docker | Dockerfile included; **image not yet built or tested** |

Next up: live Claude testing, database migrations, password reset and a direct handoff to the Chrome extension. See the [full roadmap](platform/docs/ARCHITECTURE.md#roadmap).

### Run the tests

```powershell
platform/backend/.venv/Scripts/python -m pip install -r platform/backend/requirements-dev.txt
platform/backend/.venv/Scripts/python -m pytest platform/backend/tests -q
npm --prefix platform/frontend run typecheck
```

## Documentation

- [Platform guide](platform/README.md): configuration, deployment and API
- [Architecture and roadmap](platform/docs/ARCHITECTURE.md): design decisions and what comes next
- [Claude skills and Chrome extension](docs/SKILLS_AND_EXTENSION.md): the desktop workflow for tailoring resumes and filling forms. Unlike the web app, it can submit for you if you ask it to.

## Credits

This is a fork of [AutoInternshipClaude](https://github.com/pqthangv/AutoInternshipClaude) by [Thang Phung](https://github.com/pqthangv), who created the Claude skills, the job-board scripts and the Chrome extension. This fork adds the web platform. Internship data comes from the community lists by [SimplifyJobs](https://github.com/SimplifyJobs/Summer2027-Internships), [speedyapply](https://github.com/speedyapply/2027-SWE-College-Jobs) and [vanshb03](https://github.com/vanshb03/Summer2027-Internships).

## License

[MIT](LICENSE). Not affiliated with or endorsed by Anthropic.
