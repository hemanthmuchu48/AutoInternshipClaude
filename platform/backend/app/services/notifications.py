"""In-app notifications (and optional email) for new postings that match a user well, and follow-up reminders."""
from __future__ import annotations

import datetime as dt
import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..models import Application, HiddenInternship, Internship, Notification, User, utcnow
from .matching import profile_context, score_internship

log = logging.getLogger(__name__)
MAX_PER_RUN = 10


def notify_new_matches(db: Session, new_ids: list[int]) -> int:
    """After discovery: tell each opted-in user about the best new postings above their threshold."""
    if not new_ids:
        return 0
    postings = db.scalars(select(Internship).where(Internship.id.in_(new_ids), Internship.active)).all()
    users = db.scalars(select(User).options(selectinload(User.profile))
                       .where(User.is_active, (User.notify_in_app | User.notify_email))).all()
    created = 0
    for user in users:
        if not user.profile:
            continue
        ctx = profile_context(user.profile)
        if not (ctx.skills or ctx.wanted):  # nothing to match on yet
            continue
        hidden = set(db.scalars(select(HiddenInternship.internship_id).where(HiddenInternship.user_id == user.id)))
        scored = []
        for it in postings:
            if it.id in hidden:
                continue
            s, reasons, _ = score_internship(ctx, it)
            if s >= user.notify_min_score:
                scored.append((s, it, reasons))
        scored.sort(key=lambda x: -x[0])
        top = scored[:MAX_PER_RUN]
        if not top:
            continue
        if user.notify_in_app:
            for s, it, reasons in top:
                db.add(Notification(user_id=user.id, kind='new_match', internship_id=it.id,
                                    title=f'{s}% match: {it.title} at {it.company}',
                                    body='; '.join(reasons[:3]), link=f'/internships/{it.id}'))
                created += 1
            if len(scored) > len(top):
                db.add(Notification(user_id=user.id, kind='new_match_summary',
                                    title=f'{len(scored) - len(top)} more new matches',
                                    body='Open Discover and sort by match to see them.', link='/discover?sort=match'))
                created += 1
        if user.notify_email and settings.email_enabled:
            lines = [f'- {s}% {it.title} at {it.company}: {it.url}' for s, it, _ in top]
            send_email(user.email, f'{len(scored)} new internship matches',
                       'New internships matching your profile:\n\n' + '\n'.join(lines))
    db.commit()
    return created


def follow_up_reminders(db: Session) -> int:
    """Once a day: a reminder for each application whose follow-up date is today or past, once."""
    today = dt.date.today()
    apps = db.scalars(select(Application).where(Application.follow_up_date.is_not(None),
                                                Application.follow_up_date <= today,
                                                Application.status.in_(('applied', 'interviewing')))).all()
    created = 0
    for app in apps:
        link = f'/applications/{app.id}'
        exists = db.scalar(select(Notification.id).where(Notification.user_id == app.user_id, Notification.link == link,
                                                         Notification.kind == 'follow_up',
                                                         Notification.created_at >= utcnow() - dt.timedelta(days=7)))
        if exists:
            continue
        db.add(Notification(user_id=app.user_id, kind='follow_up', link=link,
                            title=f'Follow up with {app.company}',
                            body=f'Your follow-up date for {app.title} has arrived.'))
        created += 1
    db.commit()
    return created


def send_email(to: str, subject: str, body: str) -> bool:
    if not settings.email_enabled:
        return False
    msg = EmailMessage()
    msg['From'], msg['To'], msg['Subject'] = settings.smtp_from, to, subject
    msg.set_content(body + '\n\nYou can turn these emails off in Settings.')
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as s:
            s.starttls()
            if settings.smtp_user:
                s.login(settings.smtp_user, settings.smtp_password)
            s.send_message(msg)
        return True
    except Exception:
        log.exception('email to user failed')
        return False
