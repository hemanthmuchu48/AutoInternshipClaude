"""Internship discovery: pull the public internship lists, deduplicate across them, and keep the shared
`internships` table current.

Only community-maintained public data files are read (raw.githubusercontent.com): no job board is scraped,
no login is used and no CAPTCHA is touched. Descriptions are fetched later, one posting at a time, from the
application sites' public job APIs (see services/postings.py).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading
from collections.abc import Callable, Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..legacy import fi
from ..models import DiscoveryRun, Internship, utcnow

log = logging.getLogger(__name__)

SOURCE_PRIORITY = {'SimplifyJobs': 0, 'speedyapply SWE': 1, 'speedyapply AI': 1, 'vanshb03': 2}
MAX_AGE_DAYS = 365  # ignore listings older than a year even if still marked active
KNOWN_KINDS = {'software', 'data', 'hardware', 'product', 'quant', 'other'}
_run_lock = threading.Lock()


def _ts(value: Any) -> dt.datetime | None:
    try:
        return dt.datetime.fromtimestamp(float(value), dt.timezone.utc).replace(tzinfo=None) if value else None
    except (TypeError, ValueError, OSError):
        return None


def normalize(row: dict[str, Any], source: str) -> dict[str, Any] | None:
    """One listing in the platform's shape, or None when it's closed, hidden, too old or unusable."""
    if not row.get('active', True) or not row.get('is_visible', True):
        return None
    company = ' '.join(str(row.get('company_name') or '').split())
    title = ' '.join(str(row.get('title') or '').split())
    url = str(row.get('url') or '').strip()
    if not company or not title or not url.startswith(('http://', 'https://')):
        return None
    if fi.GO_LINK.match(url):  # vanshb03 short links need a lookup per link; skip rather than hammer the service
        return None
    posted = _ts(row.get('date_posted'))
    if posted and (utcnow() - posted).days > MAX_AGE_DAYS:
        return None
    locations = [' '.join(str(l).split()) for l in (row.get('locations') or []) if str(l).strip()]
    terms = [t for t in (row.get('terms') or []) if t and t != 'N/A']
    return {
        'company': company, 'title': title, 'url': url, 'locations': locations,
        'is_remote': any('remote' in l.lower() for l in locations) or 'remote' in title.lower(),
        'category': str(row.get('category') or ''), 'terms': terms,
        'degrees': [d for d in (row.get('degrees') or []) if d],
        'sponsorship': str(row.get('sponsorship') or ''),
        'role_kinds': sorted(fi.role_types(title) & KNOWN_KINDS),
        'date_posted': posted, 'source': source,
    }


def listing_keys(item: dict[str, Any]) -> set[str]:
    """Every key that identifies the posting: its link's job IDs (fi.posting_keys) plus company and title."""
    keys = set(fi.posting_keys(item['url'], item['company']))
    name = fi.name_key(item['company'], item['title'])
    if name:
        keys.add(name)
    return keys


def merge_listings(items: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Group listings that share any key (union-find), keeping the highest-priority source's fields.

    Returns (merged postings, number of duplicates folded in)."""
    ordered = sorted(items, key=lambda x: SOURCE_PRIORITY.get(x['source'], 9))
    groups: list[dict[str, Any]] = []
    key_owner: dict[str, int] = {}
    duplicates = 0
    for item in ordered:
        keys = listing_keys(item)
        owners = sorted({key_owner[k] for k in keys if k in key_owner})
        if not owners:
            groups.append({**item, 'keys': set(keys), 'sources': [item['source']]})
            idx = len(groups) - 1
        else:
            duplicates += 1
            idx = owners[0]
            g = groups[idx]
            for other in owners[1:]:  # this listing joins two groups: fold the later one in
                o = groups[other]
                if o is None:
                    continue
                g['keys'] |= o['keys']
                g['sources'] = list(dict.fromkeys(g['sources'] + o['sources']))
                for k in o['keys']:
                    key_owner[k] = idx
                groups[other] = None  # type: ignore[call-overload]
            g['keys'] |= keys
            g['sources'] = list(dict.fromkeys(g['sources'] + [item['source']]))
            g['locations'] = list(dict.fromkeys(g['locations'] + item['locations']))
            g['terms'] = g['terms'] or item['terms']
            g['degrees'] = g['degrees'] or item['degrees']
            g['sponsorship'] = g['sponsorship'] or item['sponsorship']
            g['is_remote'] = g['is_remote'] or item['is_remote']
            if item['date_posted'] and (not g['date_posted'] or item['date_posted'] > g['date_posted']):
                g['date_posted'] = item['date_posted']
        for k in keys:
            key_owner[k] = idx
    merged = [g for g in groups if g is not None]
    return merged, duplicates


def fetch_sources() -> tuple[list[dict[str, Any]], list[dict[str, str]], set[str]]:
    """(normalized listings, failures, names of sources that loaded)."""
    items: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    ok: set[str] = set()

    def load(url: str, cache: str, name: str, repo: str) -> bytes:
        """The list's bytes. fi.download falls back to an older copy when the site is down: its postings still
        count, but the list isn't marked as loaded, so nothing is closed on the strength of old data."""
        data, copy_from = fi.download(url, cache)
        if copy_from:
            failed.append({'source': repo, 'error': f"The list didn't answer; used the copy from {copy_from}."})
        else:
            ok.add(name)
        return data

    try:
        for row in json.loads(load(fi.SOURCE, fi.SIMPLIFY_CACHE, 'SimplifyJobs', fi.REPO)):
            n = normalize(row, 'SimplifyJobs')
            if n:
                items.append(n)
    except Exception as e:  # network, JSON or layout change: report it, keep the other lists
        ok.discard('SimplifyJobs')
        failed.append({'source': fi.REPO, 'error': str(e)[:300]})
    for src in fi.SPEEDY:
        try:
            rows = fi.speedy_rows(load(src['url'], src['cache'], src['name'], src['repo']).decode('utf-8', 'replace'), src)
            if not rows:
                raise ValueError('no table rows found (the page layout may have changed)')
            for row in rows:
                n = normalize(row, src['name'])
                if n:
                    items.append(n)
        except Exception as e:
            ok.discard(src['name'])
            failed.append({'source': src['repo'], 'error': str(e)[:300]})
    try:
        for row in fi.vansh_rows(json.loads(load(fi.VANSH['url'], fi.VANSH['cache'], fi.VANSH['name'], fi.VANSH['repo']))):
            n = normalize(row, fi.VANSH['name'])
            if n:
                items.append(n)
    except Exception as e:
        ok.discard(fi.VANSH['name'])
        failed.append({'source': fi.VANSH['repo'], 'error': str(e)[:300]})
    return items, failed, ok


def upsert(db: Session, merged: list[dict[str, Any]], loaded_sources: set[str]) -> tuple[list[int], int, int]:
    """Write merged postings. Returns (ids of new postings, updated count, deactivated count)."""
    now = utcnow()
    existing = db.scalars(select(Internship)).all()
    by_key: dict[str, Internship] = {}
    for row in existing:
        for k in row.keys or [row.dedupe_key]:
            by_key[k] = row
    seen: set[int] = set()
    new_rows: list[Internship] = []
    updated = 0
    for g in merged:
        keys = sorted(g['keys'])
        row = next((by_key[k] for k in keys if k in by_key), None)
        fields = {k: g[k] for k in ('company', 'title', 'url', 'locations', 'is_remote', 'category', 'terms', 'degrees',
                                    'sponsorship', 'role_kinds', 'date_posted')}
        if row is None:
            row = Internship(dedupe_key=keys[0], keys=keys, sources=g['sources'], first_seen=now, last_seen=now,
                             active=True, **fields)
            db.add(row)
            new_rows.append(row)
            for k in keys:
                by_key[k] = row
        else:
            row.keys = sorted(set(row.keys or []) | set(keys))
            row.sources = list(dict.fromkeys((row.sources or []) + g['sources']))
            row.last_seen = now
            row.active = True
            if not row.manual:
                for k, v in fields.items():
                    if v not in (None, '', []):
                        setattr(row, k, v)
            updated += 1
            if row.id:
                seen.add(row.id)
    db.flush()
    deactivated = 0
    for row in existing:
        if row.id in seen or row.manual or not row.active:
            continue
        # Only close a posting when every list it came from loaded this time and none still has it.
        if set(row.sources or []) <= loaded_sources:
            row.active = False
            deactivated += 1
    db.commit()
    return [r.id for r in new_rows], updated, deactivated


def run_discovery(db: Session, after_run: Callable[[Session, list[int]], None] | None = None,
                  fetcher: Callable[[], tuple[list[dict[str, Any]], list[dict[str, str]], set[str]]] = fetch_sources
                  ) -> DiscoveryRun:
    """One discovery pass. Only one runs at a time; a second call while one runs returns the running record."""
    if not _run_lock.acquire(blocking=False):
        running = db.scalars(select(DiscoveryRun).order_by(DiscoveryRun.id.desc())).first()
        if running:
            return running
        raise RuntimeError('A discovery run is already in progress.')
    run = DiscoveryRun()
    db.add(run)
    db.commit()
    try:
        items, failed, loaded = fetcher()
        merged, duplicates = merge_listings(items)
        new_ids, updated, deactivated = upsert(db, merged, loaded) if merged else ([], 0, 0)
        run.added, run.updated, run.deactivated, run.duplicates = len(new_ids), updated, deactivated, duplicates
        run.errors = failed
        run.status = 'failed' if not loaded else ('partial' if failed else 'ok')
        run.finished_at = utcnow()
        db.commit()
        if after_run and new_ids:
            try:
                after_run(db, new_ids)
            except Exception:
                log.exception('notifying users after discovery failed')
        log.info('discovery: +%d new, %d updated, %d closed, %d duplicates, %d sources failed',
                 len(new_ids), updated, deactivated, duplicates, len(failed))
        return run
    except Exception as e:
        db.rollback()
        run.status, run.finished_at = 'failed', utcnow()
        run.errors = (run.errors or []) + [{'source': 'discovery', 'error': str(e)[:300]}]
        db.commit()
        log.exception('discovery failed')
        return run
    finally:
        _run_lock.release()
