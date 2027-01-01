from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = 'users'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(120), default='')
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)  # bump to sign out every session
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)

    # Notification preferences
    notify_in_app: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_email: Mapped[bool] = mapped_column(Boolean, default=False)
    notify_min_score: Mapped[int] = mapped_column(Integer, default=70)

    profile: Mapped['Profile'] = relationship(back_populates='user', uselist=False, cascade='all, delete-orphan')


class Profile(Base):
    """One per user. `data` keeps the AutoInternship extension's profile fields (see
    internship-application/references/profile-template.json) so it can be exported for the extension."""
    __tablename__ = 'profiles'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), unique=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    interests: Mapped[list[str]] = mapped_column(JSON, default=list)
    role_types: Mapped[list[str]] = mapped_column(JSON, default=list)        # software, data, hardware, product, quant
    preferred_locations: Mapped[list[str]] = mapped_column(JSON, default=list)
    remote_preference: Mapped[str] = mapped_column(String(20), default='any')  # any | remote | hybrid | onsite
    target_term: Mapped[str] = mapped_column(String(40), default='')          # e.g. "Summer 2027"
    resume_text: Mapped[str] = mapped_column(Text, default='')
    resume_filename: Mapped[str] = mapped_column(String(255), default='')
    resume_path: Mapped[str] = mapped_column(String(500), default='')
    resume_uploaded_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    resume_parsed_by: Mapped[str] = mapped_column(String(20), default='')     # ai | heuristic
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates='profile')


class Internship(Base):
    """A posting found by discovery (shared by all users), deduplicated across sources."""
    __tablename__ = 'internships'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(String(500), unique=True)
    keys: Mapped[list[str]] = mapped_column(JSON, default=list)  # every key that identifies this posting
    company: Mapped[str] = mapped_column(String(255), index=True)
    title: Mapped[str] = mapped_column(String(500))
    url: Mapped[str] = mapped_column(String(2000))
    locations: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_remote: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[str] = mapped_column(String(80), default='')
    role_kinds: Mapped[list[str]] = mapped_column(JSON, default=list)
    terms: Mapped[list[str]] = mapped_column(JSON, default=list)
    degrees: Mapped[list[str]] = mapped_column(JSON, default=list)
    sponsorship: Mapped[str] = mapped_column(String(80), default='')
    sources: Mapped[list[str]] = mapped_column(JSON, default=list)
    date_posted: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    first_seen: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    last_seen: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    manual: Mapped[bool] = mapped_column(Boolean, default=False)  # added by a user from a link

    # Filled on demand from the application site's public job data
    description: Mapped[str] = mapped_column(Text, default='')
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # pay, deadline, questions, site...
    fetched_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    fetch_error: Mapped[str] = mapped_column(Text, default='')

    # AI analysis of the description (not user specific)
    analysis: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    analyzed_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class MatchResult(Base):
    """Claude's compatibility assessment of one user for one internship."""
    __tablename__ = 'match_results'
    __table_args__ = (UniqueConstraint('user_id', 'internship_id'),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    internship_id: Mapped[int] = mapped_column(ForeignKey('internships.id', ondelete='CASCADE'))
    score: Mapped[int] = mapped_column(Integer)
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    profile_updated_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class HiddenInternship(Base):
    __tablename__ = 'hidden_internships'
    __table_args__ = (UniqueConstraint('user_id', 'internship_id'),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    internship_id: Mapped[int] = mapped_column(ForeignKey('internships.id', ondelete='CASCADE'))


APPLICATION_STATUSES = ('saved', 'preparing', 'ready', 'applied', 'interviewing', 'offer', 'rejected', 'withdrawn')


class Application(Base):
    __tablename__ = 'applications'
    __table_args__ = (Index('ix_app_user_status', 'user_id', 'status'),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    internship_id: Mapped[int | None] = mapped_column(ForeignKey('internships.id', ondelete='SET NULL'), nullable=True)
    company: Mapped[str] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(String(500))
    url: Mapped[str] = mapped_column(String(2000), default='')
    location: Mapped[str] = mapped_column(String(500), default='')
    status: Mapped[str] = mapped_column(String(20), default='saved')
    notes: Mapped[str] = mapped_column(Text, default='')
    follow_up_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    applied_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    # Draft prepared with Claude; the user edits and approves it before anything is sent anywhere.
    cover_letter: Mapped[str] = mapped_column(Text, default='')
    answers: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)  # [{question, answer}]
    draft_state: Mapped[str] = mapped_column(String(20), default='none')        # none | draft | approved
    approved_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    events: Mapped[list['ApplicationEvent']] = relationship(
        back_populates='application', cascade='all, delete-orphan', order_by='ApplicationEvent.created_at')


class ApplicationEvent(Base):
    __tablename__ = 'application_events'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey('applications.id', ondelete='CASCADE'), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)

    application: Mapped[Application] = relationship(back_populates='events')


class Notification(Base):
    __tablename__ = 'notifications'
    __table_args__ = (Index('ix_notif_user_read', 'user_id', 'read'),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default='')
    link: Mapped[str] = mapped_column(String(500), default='')
    internship_id: Mapped[int | None] = mapped_column(ForeignKey('internships.id', ondelete='SET NULL'), nullable=True)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class DiscoveryRun(Base):
    __tablename__ = 'discovery_runs'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default='running')  # running | ok | partial | failed
    added: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    deactivated: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)
