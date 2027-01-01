"""The skill's scripts, reused as libraries so the platform and the skills read listings, roles, places and
duplicate postings the same way.

- find_internships.py: the public internship lists (SimplifyJobs, speedyapply, vanshb03), role and location
  reading, and the posting keys used for duplicate detection.
- fetch_posting.py: each application site's public job data (Greenhouse, Lever, Ashby, Workday, ...), fetched
  politely (one request a second per site, never LinkedIn), and the eligibility screen.
"""
from __future__ import annotations

import sys

from .config import REPO_DIR

SCRIPTS_DIR = REPO_DIR / 'internship-application' / 'scripts'
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import fetch_posting as fp  # noqa: E402
import find_internships as fi  # noqa: E402

__all__ = ['fi', 'fp']
