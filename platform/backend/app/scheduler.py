"""Background jobs in a daemon thread: discovery every DISCOVERY_INTERVAL_HOURS, follow-up reminders hourly.

Run a single web process with the scheduler (or set DISCOVERY_ENABLED=false on extra replicas and run one
worker with it on), so lists aren't downloaded several times.
"""
from __future__ import annotations

import logging
import threading
import time

from sqlalchemy import select

from .config import settings
from .db import SessionLocal
from .models import DiscoveryRun, utcnow
from .services.discovery import run_discovery
from .services.notifications import follow_up_reminders, notify_new_matches

log = logging.getLogger(__name__)
_stop = threading.Event()
_thread: threading.Thread | None = None


def _due() -> bool:
    with SessionLocal() as db:
        last = db.scalars(select(DiscoveryRun).where(DiscoveryRun.status != 'running')
                          .order_by(DiscoveryRun.id.desc())).first()
        return not last or (utcnow() - last.started_at).total_seconds() >= settings.discovery_interval_hours * 3600


def _loop() -> None:
    last_reminders = 0.0
    while not _stop.is_set():
        try:
            if _due():
                with SessionLocal() as db:
                    run_discovery(db, after_run=notify_new_matches)
            if time.monotonic() - last_reminders > 3600:
                with SessionLocal() as db:
                    follow_up_reminders(db)
                last_reminders = time.monotonic()
        except Exception:
            log.exception('scheduler tick failed')
        _stop.wait(300)


def start() -> None:
    global _thread
    if not settings.discovery_enabled or (_thread and _thread.is_alive()):
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name='discovery-scheduler', daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()
