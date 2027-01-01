"""Posting details from the application site's public job data (via fetch_posting.py), plus the eligibility
screen. One posting per request, one request a second per site, no browser, never LinkedIn."""
from __future__ import annotations

import datetime as dt
import logging
from typing import Any

from sqlalchemy.orm import Session

from ..legacy import fi, fp
from ..models import Internship, utcnow

log = logging.getLogger(__name__)
REFRESH_AFTER = dt.timedelta(days=3)


def fetch_details(db: Session, it: Internship, force: bool = False) -> Internship:
    if it.fetched_at and not force and utcnow() - it.fetched_at < REFRESH_AFTER and (it.description or it.fetch_error):
        return it
    site, ids = fp.parse(it.url)
    try:
        if not site:
            raise fp.Failed("This site doesn't publish its job data. Open the posting to read it.")
        if not ids:
            raise fp.Failed(f"Couldn't read the posting's ID from this {site.title()} link. Open the posting to read it.")
        p = fp.SITES[site](ids)
        if not p.get('description'):
            raise fp.Failed('The site returned no description. Open the posting to read it.')
        it.description = p['description']
        it.details = {
            'site': site, 'location': p.get('location') or '', 'deadline': str(p.get('deadline') or ''),
            'pay': p.get('pay') or '', 'posted': str(p.get('posted') or ''), 'apply_url': p.get('apply_url') or '',
            'questions': [{'label': q['label'], 'required': bool(q['required']), 'kind': q['kind'],
                           'options': list(q.get('options') or [])[:30]} for q in p.get('questions') or []],
            'company_name': p.get('company') or '', 'role_name': p.get('role') or '',
        }
        it.fetch_error = ''
    except fp.Closed:
        it.active = False
        it.fetch_error = 'This posting has closed: the site says it no longer exists.'
    except fp.Failed as e:
        it.fetch_error = str(e)
    except Exception as e:  # a site changed its format: report, don't crash the page
        log.warning('posting fetch failed for %s: %s', it.url, e)
        it.fetch_error = "Couldn't read this posting's details. Open the posting to read it."
    it.fetched_at = utcnow()
    db.commit()
    return it


def written_questions(it: Internship) -> list[str]:
    """The form's free-text questions (Greenhouse and Ashby publish their forms), minus the cover-letter field."""
    out = []
    for q in (it.details or {}).get('questions') or []:
        label = (q.get('label') or '').strip()
        if q.get('kind') == 'text box' and label and 'cover letter' not in label.lower():
            out.append(label)
    return out


def eligibility(it: Internship, profile_data: dict[str, Any]) -> dict[str, Any] | None:
    """fetch_posting.py's screen: 'skip' when the posting plainly rules the user out, 'check' when a person should
    judge, else 'ok', with the sentences behind it. None when there's no description to screen."""
    if not it.description:
        return None
    try:
        status = fp.user_status(profile_data or {})
        p = {'company': it.company, 'role': it.title, 'location': ', '.join(it.locations or []),
             'description': it.description, 'questions': (it.details or {}).get('questions') or [],
             'deadline': (it.details or {}).get('deadline'), 'url': it.url}
        verdict, why = fp.screen(p, status)
        return {'verdict': verdict, 'reasons': why or []}
    except Exception as e:
        log.info('eligibility screen unavailable for %s: %s', it.id, e)
        return None


def create_from_url(db: Session, url: str) -> Internship:
    """A posting the user adds by link. It joins the shared table (deduplicated by its keys)."""
    keys = sorted(fi.posting_keys(url))
    if not keys:
        raise ValueError('That doesn\'t look like a job posting link.')
    for row in db.query(Internship).all():
        if set(row.keys or []) & set(keys):
            return row
    it = Internship(dedupe_key=keys[0], keys=keys, company='', title='', url=url, sources=['added by you'], manual=True)
    db.add(it)
    db.flush()
    fetch_details(db, it, force=True)
    d = it.details or {}
    it.company = d.get('company_name') or fi.bare_name(url.split('/')[2]) or 'Unknown company'
    it.title = d.get('role_name') or 'Internship'
    if d.get('location'):
        it.locations = [d['location']]
        it.is_remote = 'remote' in d['location'].lower()
    it.role_kinds = sorted(fi.role_types(it.title) & {'software', 'data', 'hardware', 'product', 'quant', 'other'})
    name = fi.name_key(it.company, it.title)
    if name:
        it.keys = sorted(set(it.keys) | {name})
    db.commit()
    return it
