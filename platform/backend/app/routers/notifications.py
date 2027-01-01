from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Application, DiscoveryRun, Internship, Notification, User, utcnow
from ..security import current_user
from ..services.matching import internship_dict
from .internships import run_out, scores_for
from .profile import completeness, get_profile

router = APIRouter(prefix='/api', tags=['notifications'])


def n_out(n: Notification) -> dict:
    return {'id': n.id, 'kind': n.kind, 'title': n.title, 'body': n.body, 'link': n.link, 'read': n.read,
            'created_at': n.created_at.isoformat()}


@router.get('/notifications')
def list_notifications(user: User = Depends(current_user), db: Session = Depends(get_db),
                       unread_only: bool = False, limit: int = Query(50, ge=1, le=200)):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(~Notification.read)
    rows = db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit)).all()
    unread = db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id, ~Notification.read))
    return {'items': [n_out(n) for n in rows], 'unread': unread or 0}


@router.post('/notifications/{notification_id}/read')
def mark_read(notification_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if not n or n.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, 'Notification not found.')
    n.read = True
    db.commit()
    return n_out(n)


@router.post('/notifications/read-all')
def mark_all_read(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == user.id).values(read=True))
    db.commit()
    return {'ok': True}


@router.delete('/notifications/{notification_id}')
def delete_notification(notification_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(delete(Notification).where(Notification.id == notification_id, Notification.user_id == user.id))
    db.commit()
    return {'ok': True}


@router.get('/dashboard')
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    profile = get_profile(user, db)
    counts = dict(db.execute(select(Application.status, func.count(Application.id))
                             .where(Application.user_id == user.id).group_by(Application.status)).all())
    active = list(db.scalars(select(Internship).where(Internship.active)))
    tracked = set(db.scalars(select(Application.internship_id).where(Application.user_id == user.id)))
    scores = scores_for(user, db, active)
    top = sorted((r for r in active if r.id not in tracked), key=lambda r: -scores[r.id][0])[:5]
    week_ago = utcnow() - dt.timedelta(days=7)
    due = db.scalars(select(Application).where(Application.user_id == user.id, Application.follow_up_date.is_not(None),
                                               Application.follow_up_date <= dt.date.today() + dt.timedelta(days=3),
                                               Application.status.in_(('applied', 'interviewing')))
                     .order_by(Application.follow_up_date)).all()
    last = db.scalars(select(DiscoveryRun).order_by(DiscoveryRun.id.desc())).first()
    return {
        'name': user.name,
        'profile': completeness(profile),
        'applications': {'by_status': counts, 'total': sum(counts.values()),
                         'awaiting_review': counts.get('preparing', 0), 'ready': counts.get('ready', 0)},
        'top_matches': [internship_dict(r, *scores[r.id]) for r in top],
        'new_this_week': sum(1 for r in active if (r.date_posted or r.first_seen) and (r.date_posted or r.first_seen) >= week_ago),
        'strong_matches': sum(1 for r in active if scores[r.id][0] >= 70 and r.id not in tracked),
        'active_internships': len(active),
        'follow_ups': [{'id': a.id, 'company': a.company, 'title': a.title,
                        'follow_up_date': a.follow_up_date.isoformat()} for a in due],
        'discovery': run_out(last),
        'unread_notifications': db.scalar(select(func.count(Notification.id)).where(
            Notification.user_id == user.id, ~Notification.read)) or 0,
    }
