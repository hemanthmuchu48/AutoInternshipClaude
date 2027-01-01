"""Application tracking and AI-prepared drafts.

The platform never submits an application to a job site. Claude drafts; the user edits and approves; then the
user opens the posting, submits it themselves (or with the AutoInternship extension), and marks it applied here.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import APPLICATION_STATUSES, Application, ApplicationEvent, Internship, User, utcnow
from ..security import current_user, limiter
from ..services import ai, postings
from .profile import get_profile

router = APIRouter(prefix='/api/applications', tags=['applications'])
Status = Literal['saved', 'preparing', 'ready', 'applied', 'interviewing', 'offer', 'rejected', 'withdrawn']


def app_out(a: Application, full: bool = False) -> dict[str, Any]:
    d = {'id': a.id, 'internship_id': a.internship_id, 'company': a.company, 'title': a.title, 'url': a.url,
         'location': a.location, 'status': a.status, 'notes': a.notes,
         'follow_up_date': a.follow_up_date.isoformat() if a.follow_up_date else None,
         'applied_at': a.applied_at.isoformat() if a.applied_at else None, 'draft_state': a.draft_state,
         'approved_at': a.approved_at.isoformat() if a.approved_at else None,
         'created_at': a.created_at.isoformat(), 'updated_at': a.updated_at.isoformat()}
    if full:
        d.update(cover_letter=a.cover_letter, answers=a.answers or [],
                 events=[{'kind': e.kind, 'message': e.message, 'created_at': e.created_at.isoformat()} for e in a.events])
    return d


def _own(db: Session, user: User, app_id: int) -> Application:
    a = db.get(Application, app_id)
    if not a or a.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'Application not found.')
    return a


def _event(a: Application, kind: str, message: str) -> None:
    a.events.append(ApplicationEvent(kind=kind, message=message))


@router.get('')
def list_applications(user: User = Depends(current_user), db: Session = Depends(get_db),
                      status_: Status | None = Query(None, alias='status'), q: str = Query('', max_length=200)):
    stmt = select(Application).where(Application.user_id == user.id)
    if status_:
        stmt = stmt.where(Application.status == status_)
    if q.strip():
        like = f'%{q.strip()}%'
        stmt = stmt.where(or_(Application.company.ilike(like), Application.title.ilike(like)))
    rows = db.scalars(stmt.order_by(Application.updated_at.desc())).all()
    return {'items': [app_out(a) for a in rows]}


@router.get('/stats')
def stats(user: User = Depends(current_user), db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Application.status, func.count(Application.id))
                             .where(Application.user_id == user.id).group_by(Application.status)).all())
    return {'by_status': {s: counts.get(s, 0) for s in APPLICATION_STATUSES}, 'total': sum(counts.values())}


def _cell(v: object) -> str:
    """A CSV cell spreadsheets won't run as a formula (company and role names come from public lists)."""
    s = '' if v is None else str(v)
    return "'" + s if s[:1] in ('=', '+', '-', '@', '\t', '\r') else s


@router.get('/export.csv')
def export_csv(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Application).where(Application.user_id == user.id).order_by(Application.created_at)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Company', 'Role', 'Location', 'Status', 'Applied', 'Follow up', 'Link', 'Notes'])
    for a in rows:
        w.writerow([_cell(x) for x in (a.company, a.title, a.location, a.status,
                    a.applied_at.date().isoformat() if a.applied_at else '',
                    a.follow_up_date.isoformat() if a.follow_up_date else '', a.url, a.notes)])
    return StreamingResponse(iter([buf.getvalue()]), media_type='text/csv',
                             headers={'Content-Disposition': 'attachment; filename="applications.csv"'})


class CreateIn(BaseModel):
    internship_id: int | None = None
    company: str = Field('', max_length=255)
    title: str = Field('', max_length=500)
    url: str = Field('', max_length=2000)
    location: str = Field('', max_length=500)
    status: Status = 'saved'
    notes: str = Field('', max_length=10000)

    @model_validator(mode='after')
    def need_target(self):  # noqa: ANN201
        if not self.internship_id and not (self.company.strip() and self.title.strip()):
            raise ValueError('Choose an internship, or give a company and a role.')
        if self.url and not self.url.startswith(('http://', 'https://')):
            raise ValueError('The link must start with http:// or https://')
        return self


@router.post('', status_code=201)
def create_application(body: CreateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.internship_id:
        it = db.get(Internship, body.internship_id)
        if not it:
            raise HTTPException(status.HTTP_404_NOT_FOUND, 'Internship not found.')
        existing = db.scalar(select(Application).where(Application.user_id == user.id,
                                                       Application.internship_id == it.id))
        if existing:
            raise HTTPException(status.HTTP_409_CONFLICT, 'This internship is already in your applications.')
        a = Application(user_id=user.id, internship_id=it.id, company=it.company, title=it.title, url=it.url,
                        location=', '.join(it.locations or [])[:500], status=body.status, notes=body.notes)
    else:
        dup = db.scalar(select(Application).where(Application.user_id == user.id,
                                                  func.lower(Application.company) == body.company.strip().lower(),
                                                  func.lower(Application.title) == body.title.strip().lower()))
        if dup:
            raise HTTPException(status.HTTP_409_CONFLICT, f'You already track {dup.title} at {dup.company}.')
        a = Application(user_id=user.id, company=body.company.strip(), title=body.title.strip(), url=body.url.strip(),
                        location=body.location.strip(), status=body.status, notes=body.notes)
    if a.status == 'applied':
        a.applied_at = utcnow()
    _event(a, 'created', f'Added as {a.status}')
    db.add(a)
    db.commit()
    return app_out(a, full=True)


@router.get('/{app_id}')
def get_application(app_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own(db, user, app_id)
    out = app_out(a, full=True)
    questions: list[str] = []
    if a.internship_id:
        it = db.get(Internship, a.internship_id)
        if it:
            questions = postings.written_questions(it)
            out['internship'] = {'id': it.id, 'active': it.active, 'apply_url': (it.details or {}).get('apply_url') or it.url,
                                 'has_description': bool(it.description)}
    out['posting_questions'] = questions
    return out


class UpdateIn(BaseModel):
    status: Status | None = None
    notes: str | None = Field(None, max_length=10000)
    follow_up_date: dt.date | None = None
    clear_follow_up: bool = False
    location: str | None = Field(None, max_length=500)
    url: str | None = Field(None, max_length=2000)
    cover_letter: str | None = Field(None, max_length=20000)
    answers: list[dict[str, str]] | None = Field(None, max_length=40)


@router.patch('/{app_id}')
def update_application(app_id: int, body: UpdateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own(db, user, app_id)
    if body.status and body.status != a.status:
        if body.status == 'applied' and a.draft_state == 'draft':
            raise HTTPException(status.HTTP_409_CONFLICT,
                                'Approve or discard the AI draft before marking this application as applied.')
        _event(a, 'status', f'{a.status} → {body.status}')
        a.status = body.status
        if body.status == 'applied' and not a.applied_at:
            a.applied_at = utcnow()
            if not a.follow_up_date:
                a.follow_up_date = dt.date.today() + dt.timedelta(days=14)
    if body.notes is not None:
        a.notes = body.notes
    if body.clear_follow_up:
        a.follow_up_date = None
    elif body.follow_up_date:
        a.follow_up_date = body.follow_up_date
    if body.location is not None:
        a.location = body.location
    if body.url is not None:
        if body.url and not body.url.startswith(('http://', 'https://')):
            raise HTTPException(422, 'The link must start with http:// or https://')
        a.url = body.url
    edited_draft = False
    if body.cover_letter is not None and body.cover_letter != a.cover_letter:
        a.cover_letter, edited_draft = body.cover_letter, True
    if body.answers is not None:
        clean = [{'question': str(x.get('question', ''))[:2000], 'answer': str(x.get('answer', ''))[:10000]}
                 for x in body.answers if str(x.get('question', '')).strip()]
        if clean != (a.answers or []):
            a.answers, edited_draft = clean, True
    if edited_draft:
        if a.draft_state == 'approved':
            _event(a, 'draft', 'Draft edited after approval: needs approval again')
        a.draft_state = 'draft' if (a.cover_letter or a.answers) else 'none'
        a.approved_at = None
    db.commit()
    return app_out(a, full=True)


@router.delete('/{app_id}')
def delete_application(app_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own(db, user, app_id)
    db.delete(a)
    db.commit()
    return {'ok': True}


class DraftIn(BaseModel):
    questions: list[str] = Field(default_factory=list, max_length=20)
    include_posting_questions: bool = True
    tone: Literal['professional', 'enthusiastic', 'concise', 'conversational'] = 'professional'
    instructions: str = Field('', max_length=2000)


@router.post('/{app_id}/draft')
def generate_draft(app_id: int, body: DraftIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own(db, user, app_id)
    profile = get_profile(user, db)
    if not (profile.resume_text or profile.skills or (profile.data or {}).get('work')):
        raise HTTPException(422,
                            'Upload a resume or fill in your profile first, so the draft has real facts to use.')
    limiter.check(f'ai:{user.id}', 30, 3600)
    posting_text = ''
    questions = [q.strip()[:1000] for q in body.questions if q.strip()]
    if a.internship_id:
        it = db.get(Internship, a.internship_id)
        if it:
            if not it.description:
                postings.fetch_details(db, it)
            posting_text = it.description
            if body.include_posting_questions:
                questions = list(dict.fromkeys(postings.written_questions(it) + questions))
    if not posting_text:
        posting_text = f'(No description available.) Role: {a.title} at {a.company}. Location: {a.location or "not listed"}.'
    try:
        draft = ai.draft_application(ai.profile_text(profile.data, profile.skills, profile.resume_text), a.company,
                                     a.title, posting_text, questions, body.tone,
                                     (profile.data or {}).get('writingStyle', ''), body.instructions)
    except ai.AIError as e:
        raise HTTPException(e.status, str(e))
    a.cover_letter = draft.cover_letter
    a.answers = [x.model_dump() for x in draft.answers]
    a.draft_state, a.approved_at = 'draft', None
    if a.status == 'saved':
        a.status = 'preparing'
    _event(a, 'draft', f'AI draft generated ({len(a.answers)} answers)')
    db.commit()
    out = app_out(a, full=True)
    out['notes_for_candidate'] = draft.notes_for_candidate
    return out


class ApproveIn(BaseModel):
    confirm: bool


@router.post('/{app_id}/approve')
def approve_draft(app_id: int, body: ApproveIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own(db, user, app_id)
    if not body.confirm:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, 'Confirm that you reviewed the draft.')
    if not (a.cover_letter.strip() or a.answers):
        raise HTTPException(status.HTTP_409_CONFLICT, 'There is no draft to approve yet.')
    if '[' in a.cover_letter and ']' in a.cover_letter or any('[' in x.get('answer', '') and ']' in x.get('answer', '')
                                                               for x in a.answers or []):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            'The draft still has [placeholders]. Fill them in or remove them before approving.')
    a.draft_state, a.approved_at = 'approved', utcnow()
    if a.status in ('saved', 'preparing'):
        a.status = 'ready'
    _event(a, 'approved', 'You reviewed and approved the draft')
    db.commit()
    return app_out(a, full=True)


@router.post('/{app_id}/discard-draft')
def discard_draft(app_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own(db, user, app_id)
    a.cover_letter, a.answers, a.draft_state, a.approved_at = '', [], 'none', None
    _event(a, 'draft', 'Draft discarded')
    db.commit()
    return app_out(a, full=True)
