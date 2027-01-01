from __future__ import annotations

import datetime as dt
import threading
from collections import OrderedDict
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import SessionLocal, get_db
from ..legacy import fi
from ..models import Application, DiscoveryRun, HiddenInternship, Internship, MatchResult, User, utcnow
from ..security import current_user, limiter
from ..services import ai, postings
from ..services.discovery import run_discovery
from ..services.matching import extract_skills, internship_dict, profile_context, score_internship
from ..services.notifications import notify_new_matches
from .profile import get_profile

router = APIRouter(prefix='/api', tags=['internships'])

# Per-user score cache: (user, profile version, data version) -> {internship_id: (score, reasons, concerns)}
_cache: OrderedDict[tuple, dict[int, tuple[int, list[str], list[str]]]] = OrderedDict()
_cache_lock = threading.Lock()


def _data_version(db: Session) -> tuple:
    return (db.scalar(select(func.max(DiscoveryRun.id))) or 0, db.scalar(select(func.count(Internship.id))) or 0,
            db.scalar(select(func.max(Internship.analyzed_at))))


def scores_for(user: User, db: Session, rows: list[Internship]) -> dict[int, tuple[int, list[str], list[str]]]:
    profile = get_profile(user, db)
    key = (user.id, profile.updated_at, _data_version(db))
    with _cache_lock:
        cached = _cache.get(key)
        if cached is not None:
            _cache.move_to_end(key)
    if cached is None:
        cached = {}
    ctx = None
    missing = [r for r in rows if r.id not in cached]
    if missing:
        ctx = profile_context(profile)
        for r in missing:
            cached[r.id] = score_internship(ctx, r)
        with _cache_lock:
            _cache[key] = cached
            _cache.move_to_end(key)
            while len(_cache) > 200:
                _cache.popitem(last=False)
    return cached


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


@router.get('/internships')
def list_internships(
    user: User = Depends(current_user), db: Session = Depends(get_db),
    q: str = Query('', max_length=200), company: str = Query('', max_length=200),
    location: str = Query('', max_length=100), role: str = Query('', max_length=20),
    skill: str = Query('', max_length=60), remote: bool | None = None, term: str = Query('', max_length=40),
    posted_within: int | None = Query(None, ge=1, le=365), min_score: int = Query(0, ge=0, le=100),
    sort: Literal['match', 'newest', 'company'] = 'match', include_hidden: bool = False,
    page: int = Query(1, ge=1, le=10000), page_size: int = Query(20, ge=1, le=100),
):
    stmt = select(Internship).where(Internship.active)
    if q.strip():
        like = f'%{q.strip()}%'
        stmt = stmt.where(or_(Internship.title.ilike(like), Internship.company.ilike(like)))
    if company.strip():
        stmt = stmt.where(Internship.company.ilike(f'%{company.strip()}%'))
    if remote is True:
        stmt = stmt.where(Internship.is_remote)
    elif remote is False:
        stmt = stmt.where(~Internship.is_remote)
    if posted_within:
        stmt = stmt.where(Internship.date_posted >= utcnow() - dt.timedelta(days=posted_within))
    rows = list(db.scalars(stmt))

    if location.strip():
        rows = [r for r in rows if fi.location_match(r.locations or [], [location.strip()])
                or any(location.strip().lower() in l.lower() for l in r.locations or [])]
    if role:
        rows = [r for r in rows if role in (r.role_kinds or [])]
    if term.strip():
        rows = [r for r in rows if any(term.strip().lower() == t.lower() for t in r.terms or [])]
    if skill.strip():
        s = skill.strip().lower()
        rows = [r for r in rows if s in r.title.lower()
                or any(s == x.lower() for x in extract_skills(f'{r.title} {r.description or ""}'))
                or any(s == x.lower() for x in ((r.analysis or {}).get('required_skills') or []))]
    hidden = set(db.scalars(select(HiddenInternship.internship_id).where(HiddenInternship.user_id == user.id)))
    if not include_hidden:
        rows = [r for r in rows if r.id not in hidden]

    scores = scores_for(user, db, rows)
    if min_score:
        rows = [r for r in rows if scores[r.id][0] >= min_score]
    if sort == 'match':
        rows.sort(key=lambda r: (-scores[r.id][0], -(r.date_posted.timestamp() if r.date_posted else 0)))
    elif sort == 'newest':
        rows.sort(key=lambda r: -(r.date_posted.timestamp() if r.date_posted else 0))
    else:
        rows.sort(key=lambda r: (r.company.lower(), r.title.lower()))

    total = len(rows)
    chunk = rows[(page - 1) * page_size: page * page_size]
    ids = [r.id for r in chunk]
    apps = {a.internship_id: a for a in db.scalars(select(Application).where(Application.user_id == user.id,
                                                                            Application.internship_id.in_(ids)))}
    ai_scores = {m.internship_id: m.score for m in db.scalars(select(MatchResult).where(
        MatchResult.user_id == user.id, MatchResult.internship_id.in_(ids)))}
    items = [internship_dict(r, *scores[r.id], extra={
        'hidden': r.id in hidden, 'ai_score': ai_scores.get(r.id),
        'application': {'id': apps[r.id].id, 'status': apps[r.id].status} if r.id in apps else None}) for r in chunk]
    return {'items': items, 'total': total, 'page': page, 'page_size': page_size,
            'pages': max(1, -(-total // page_size))}


@router.get('/internships/facets')
def facets(user: User = Depends(current_user), db: Session = Depends(get_db)):
    total = db.scalar(select(func.count(Internship.id)).where(Internship.active)) or 0
    remote = db.scalar(select(func.count(Internship.id)).where(Internship.active, Internship.is_remote)) or 0
    top = db.execute(select(Internship.company, func.count(Internship.id).label('n')).where(Internship.active)
                     .group_by(Internship.company).order_by(func.count(Internship.id).desc()).limit(30)).all()
    terms: dict[str, int] = {}
    for (t,) in db.execute(select(Internship.terms).where(Internship.active)):
        for x in t or []:
            terms[x] = terms.get(x, 0) + 1
    return {'total': total, 'remote': remote, 'companies': [{'name': c, 'count': n} for c, n in top],
            'terms': sorted(terms, key=lambda k: -terms[k])[:8],
            'roles': ['software', 'data', 'hardware', 'product', 'quant']}


def _get(db: Session, internship_id: int) -> Internship:
    it = db.get(Internship, internship_id)
    if not it:
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'Internship not found.')
    return it


def detail_out(it: Internship, user: User, db: Session) -> dict[str, Any]:
    profile = get_profile(user, db)
    score, reasons, concerns = score_internship(profile_context(profile), it)
    match = db.scalar(select(MatchResult).where(MatchResult.user_id == user.id, MatchResult.internship_id == it.id))
    app = db.scalar(select(Application).where(Application.user_id == user.id, Application.internship_id == it.id))
    hidden = db.scalar(select(HiddenInternship.id).where(HiddenInternship.user_id == user.id,
                                                         HiddenInternship.internship_id == it.id))
    return internship_dict(it, score, reasons, concerns, extra={
        'description': it.description, 'details': it.details or {}, 'fetch_error': it.fetch_error,
        'fetched_at': it.fetched_at.isoformat() if it.fetched_at else None,
        'analysis': it.analysis, 'eligibility': postings.eligibility(it, profile.data or {}),
        'ai_match': ({**match.result, 'score': match.score, 'created_at': match.created_at.isoformat(),
                      'stale': bool(match.profile_updated_at and profile.updated_at and profile.updated_at > match.profile_updated_at)}
                     if match else None),
        'application': {'id': app.id, 'status': app.status} if app else None, 'hidden': bool(hidden),
        'questions': postings.written_questions(it),
    })


@router.get('/internships/{internship_id}')
def get_internship(internship_id: int, fetch: bool = True, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    it = _get(db, internship_id)
    if fetch and not it.fetched_at:
        postings.fetch_details(db, it)
    return detail_out(it, user, db)


@router.post('/internships/{internship_id}/refresh')
def refresh_internship(internship_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    limiter.check(f'refresh:{user.id}', 30, 600)
    it = postings.fetch_details(db, _get(db, internship_id), force=True)
    return detail_out(it, user, db)


def _ai_guard(user: User) -> None:
    limiter.check(f'ai:{user.id}', 30, 3600)


@router.post('/internships/{internship_id}/analyze')
def analyze_internship(internship_id: int, force: bool = False, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    it = _get(db, internship_id)
    if it.analysis and not force:
        return detail_out(it, user, db)
    _ai_guard(user)
    if not it.description:
        postings.fetch_details(db, it, force=True)
    if not it.description:
        raise HTTPException(422,
                            it.fetch_error or 'No description is available to analyze for this posting.')
    try:
        result = ai.analyze_posting(it.company, it.title, it.description)
    except ai.AIError as e:
        raise HTTPException(e.status, str(e))
    it.analysis, it.analyzed_at = result.model_dump(), utcnow()
    db.commit()
    clear_cache()
    return detail_out(it, user, db)


@router.post('/internships/{internship_id}/match')
def ai_match(internship_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    it = _get(db, internship_id)
    profile = get_profile(user, db)
    if not (profile.resume_text or profile.skills):
        raise HTTPException(422,
                            'Add skills or upload a resume first, so there is something to compare.')
    _ai_guard(user)
    if not it.description:
        postings.fetch_details(db, it, force=True)
    posting_text = it.description or (f'(Description unavailable. Location: {", ".join(it.locations or [])}; '
                                      f'terms: {", ".join(it.terms or [])}; category: {it.category})')
    try:
        result = ai.assess_match(ai.profile_text(profile.data, profile.skills, profile.resume_text),
                                 it.company, it.title, posting_text)
    except ai.AIError as e:
        raise HTTPException(e.status, str(e))
    match = db.scalar(select(MatchResult).where(MatchResult.user_id == user.id, MatchResult.internship_id == it.id))
    if not match:
        match = MatchResult(user_id=user.id, internship_id=it.id, score=result.score)
        db.add(match)
    match.score, match.result = result.score, result.model_dump(exclude={'score'})
    match.profile_updated_at, match.created_at = profile.updated_at, utcnow()
    db.commit()
    return detail_out(it, user, db)


@router.post('/internships/{internship_id}/hide')
def hide(internship_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _get(db, internship_id)
    if not db.scalar(select(HiddenInternship.id).where(HiddenInternship.user_id == user.id,
                                                       HiddenInternship.internship_id == internship_id)):
        db.add(HiddenInternship(user_id=user.id, internship_id=internship_id))
        db.commit()
    return {'ok': True}


@router.delete('/internships/{internship_id}/hide')
def unhide(internship_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(HiddenInternship).where(HiddenInternship.user_id == user.id,
                                                   HiddenInternship.internship_id == internship_id))
    if row:
        db.delete(row)
        db.commit()
    return {'ok': True}


class FromUrlIn(BaseModel):
    url: str = Field(min_length=10, max_length=2000, pattern=r'^https?://')


@router.post('/internships/from-url', status_code=201)
def add_from_url(body: FromUrlIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    limiter.check(f'from-url:{user.id}', 20, 3600)
    if 'linkedin.com' in body.url.lower():
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "LinkedIn links aren't supported (its terms forbid automated reading). Use the company's own posting link.")
    try:
        it = postings.create_from_url(db, body.url.strip())
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    clear_cache()
    return detail_out(it, user, db)


# ---------- Discovery ----------

def _run_bg() -> None:
    with SessionLocal() as db:
        run_discovery(db, after_run=notify_new_matches)
    clear_cache()


def run_out(r: DiscoveryRun | None) -> dict[str, Any] | None:
    if not r:
        return None
    return {'id': r.id, 'status': r.status, 'started_at': r.started_at.isoformat(),
            'finished_at': r.finished_at.isoformat() if r.finished_at else None, 'added': r.added,
            'updated': r.updated, 'deactivated': r.deactivated, 'duplicates': r.duplicates, 'errors': r.errors or []}


@router.get('/discovery/status')
def discovery_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    last = db.scalars(select(DiscoveryRun).order_by(DiscoveryRun.id.desc())).first()
    total = db.scalar(select(func.count(Internship.id)).where(Internship.active)) or 0
    return {'last_run': run_out(last), 'active_internships': total}


@router.post('/discovery/run', status_code=202)
def discovery_run(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    limiter.check('discovery-run', 6, 3600)  # shared: lists are refreshed for everyone
    last = db.scalars(select(DiscoveryRun).order_by(DiscoveryRun.id.desc())).first()
    if last and last.status == 'running' and (utcnow() - last.started_at).total_seconds() < 1800:
        return {'started': False, 'message': 'A refresh is already running.', 'last_run': run_out(last)}
    threading.Thread(target=_run_bg, name='discovery-manual', daemon=True).start()
    return {'started': True, 'message': 'Refreshing internship lists. This takes about a minute.'}
