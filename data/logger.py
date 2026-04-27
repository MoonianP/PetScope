"""
logger.py — SQLite event logger for PetScope.

Tables:
  events        — activity transitions (not every frame)
  daily_summary — rolled-up daily stats per pet
  alerts        — alert history with severity classification

Research basis:
  • Kim et al. 2024 (PMC10812422) — long-term (9-month) behavioural logging
    enables health score computation; motivates durable local storage.
"""

from __future__ import annotations

import logging
import os
import time
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

from sqlalchemy import (
    Column, Float, Integer, String, Text,
    create_engine, text,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ORM models
# ---------------------------------------------------------------------------

class Base(DeclarativeBase):
    pass


class ActivityEvent(Base):
    __tablename__ = "events"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    timestamp   = Column(Float,   nullable=False, index=True)
    pet_id      = Column(String,  nullable=False, index=True)
    activity    = Column(String,  nullable=False)
    confidence  = Column(Float,   nullable=True)
    bbox_x1     = Column(Integer, nullable=True)
    bbox_y1     = Column(Integer, nullable=True)
    bbox_x2     = Column(Integer, nullable=True)
    bbox_y2     = Column(Integer, nullable=True)

    def __repr__(self) -> str:
        return (
            f"<ActivityEvent id={self.id} pet={self.pet_id} "
            f"activity={self.activity} ts={self.timestamp:.0f}>"
        )


class DailySummary(Base):
    __tablename__ = "daily_summary"

    id               = Column(Integer, primary_key=True, autoincrement=True)
    date             = Column(String,  nullable=False, index=True)   # YYYY-MM-DD
    pet_id           = Column(String,  nullable=False, index=True)
    sleep_seconds    = Column(Float,   default=0.0)
    idle_seconds     = Column(Float,   default=0.0)
    grooming_seconds = Column(Float,   default=0.0)
    playing_seconds  = Column(Float,   default=0.0)
    eating_seconds   = Column(Float,   default=0.0)
    activity_score   = Column(Integer, default=50)
    lethargy_index   = Column(Float,   default=0.0)
    health_flags     = Column(Text,    default="")

    def __repr__(self) -> str:
        return f"<DailySummary {self.date} {self.pet_id} score={self.activity_score}>"


class AlertRecord(Base):
    """Persistent alert storage."""
    __tablename__ = "alerts"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    timestamp   = Column(Float,  nullable=False, index=True)
    pet_id      = Column(String, nullable=False, index=True)
    severity    = Column(String, nullable=False)   # critical / warning / info
    alert_type  = Column(String, nullable=False)
    message     = Column(Text,   nullable=False)

    def __repr__(self) -> str:
        return (
            f"<AlertRecord id={self.id} pet={self.pet_id} "
            f"severity={self.severity} type={self.alert_type}>"
        )


# ---------------------------------------------------------------------------
# EventLogger
# ---------------------------------------------------------------------------

class EventLogger:
    """
    Thread-safe SQLite logger.  Logs only activity *transitions*, not every
    frame — keeps DB size manageable over months.

    Usage::

        el = EventLogger("petscope.db")
        el.log_event("Luna", "sleeping", confidence=0.9, bbox=(10,20,100,80))
        # OR the shorthand (positional args):
        el.log_activity("Luna", "sleeping", 0.9, (10,20,100,80))

        events = el.get_today_events("Luna")
        el.log_alert("Luna", "warning", "lethargy", "Luna has been inactive 4h")
    """

    def __init__(self, db_path: str = "petscope.db"):
        self.db_path = db_path
        connect_args = {"check_same_thread": False}
        self._engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args=connect_args,
            echo=False,
        )
        Base.metadata.create_all(self._engine)
        self._Session = sessionmaker(bind=self._engine)
        # Restrict DB file to owner read/write — it contains activity and health data.
        db_file = Path(db_path)
        if db_file.exists():
            os.chmod(db_path, 0o600)
        logger.info(f"EventLogger initialised: {db_path}")

    # ------------------------------------------------------------------
    # Session context manager
    # ------------------------------------------------------------------

    @contextmanager
    def _session(self):
        s: Session = self._Session()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    # ------------------------------------------------------------------
    # Activity events
    # ------------------------------------------------------------------

    def log_event(
        self,
        pet_id:     str,
        activity:   str,
        confidence: Optional[float] = None,
        bbox:       Optional[tuple] = None,
        timestamp:  Optional[float] = None,
    ) -> None:
        """
        Log one activity transition event.

        Args:
            pet_id:     Pet name or track ID
            activity:   Activity label string
            confidence: Detection confidence (0–1)
            bbox:       (x1, y1, x2, y2) bounding box
            timestamp:  Epoch seconds (defaults to now)
        """
        if timestamp is None:
            timestamp = time.time()

        ev = ActivityEvent(
            timestamp=timestamp,
            pet_id=pet_id,
            activity=activity,
            confidence=confidence,
        )
        if bbox is not None and len(bbox) == 4:
            ev.bbox_x1, ev.bbox_y1, ev.bbox_x2, ev.bbox_y2 = bbox

        with self._session() as s:
            s.add(ev)

        logger.debug(f"Logged: {pet_id} → {activity}")

    def log_activity(
        self,
        pet_id:     str,
        activity:   str,
        confidence: Optional[float] = None,
        bbox:       Optional[tuple] = None,
        timestamp:  Optional[float] = None,
    ) -> None:
        """Convenience alias for log_event (positional-friendly signature)."""
        self.log_event(
            pet_id=pet_id,
            activity=activity,
            confidence=confidence,
            bbox=bbox,
            timestamp=timestamp,
        )

    # ------------------------------------------------------------------
    # Alerts
    # ------------------------------------------------------------------

    def log_alert(
        self,
        pet_id:     str,
        severity:   str,
        alert_type: str,
        message:    str,
        timestamp:  Optional[float] = None,
    ) -> None:
        """
        Persist an alert to the alerts table.

        Args:
            pet_id:     Pet name / ID
            severity:   "critical" | "warning" | "info"
            alert_type: e.g. "lethargy", "health_flag"
            message:    Human-readable description
            timestamp:  Epoch seconds (defaults to now)
        """
        if timestamp is None:
            timestamp = time.time()

        rec = AlertRecord(
            timestamp=timestamp,
            pet_id=pet_id,
            severity=severity,
            alert_type=alert_type,
            message=message,
        )
        with self._session() as s:
            s.add(rec)
        logger.debug(f"Alert logged: {pet_id} [{severity}] {alert_type}")

    def recent_db_alerts(
        self, pet_id: Optional[str] = None, limit: int = 50
    ) -> List[AlertRecord]:
        """Return recent alert records from DB, newest first."""
        with self._session() as s:
            q = s.query(AlertRecord)
            if pet_id:
                q = q.filter_by(pet_id=pet_id)
            rows = q.order_by(AlertRecord.timestamp.desc()).limit(limit).all()
            s.expunge_all()
            return rows

    # ------------------------------------------------------------------
    # Daily summary
    # ------------------------------------------------------------------

    def upsert_daily_summary(self, summary: DailySummary) -> None:
        """Insert or replace a daily summary row."""
        with self._session() as s:
            existing = (
                s.query(DailySummary)
                .filter_by(date=summary.date, pet_id=summary.pet_id)
                .first()
            )
            if existing:
                existing.sleep_seconds    = summary.sleep_seconds
                existing.idle_seconds     = summary.idle_seconds
                existing.grooming_seconds = summary.grooming_seconds
                existing.playing_seconds  = summary.playing_seconds
                existing.eating_seconds   = summary.eating_seconds
                existing.activity_score   = summary.activity_score
                existing.lethargy_index   = summary.lethargy_index
                existing.health_flags     = summary.health_flags
            else:
                s.add(summary)

    def today_summary(self, pet_id: str) -> Optional[DailySummary]:
        """Return today's summary row for a pet (or None)."""
        today = date.today().isoformat()
        with self._session() as s:
            row = (
                s.query(DailySummary)
                .filter_by(date=today, pet_id=pet_id)
                .first()
            )
            if row:
                s.expunge(row)
            return row

    def summary_for_date(
        self, pet_id: str, for_date: "date"
    ) -> Optional[DailySummary]:
        """Return summary for a specific date."""
        with self._session() as s:
            row = (
                s.query(DailySummary)
                .filter_by(date=for_date.isoformat(), pet_id=pet_id)
                .first()
            )
            if row:
                s.expunge(row)
            return row

    # ------------------------------------------------------------------
    # Event queries
    # ------------------------------------------------------------------

    def recent_events(
        self, pet_id: str, limit: int = 100
    ) -> List[ActivityEvent]:
        """Return the most recent N events for a pet."""
        with self._session() as s:
            rows = (
                s.query(ActivityEvent)
                .filter_by(pet_id=pet_id)
                .order_by(ActivityEvent.timestamp.desc())
                .limit(limit)
                .all()
            )
            s.expunge_all()
            return rows

    def get_today_events(self, pet_id: str) -> List[ActivityEvent]:
        """Return all activity events for *pet_id* recorded today."""
        today    = date.today()
        day_start = datetime(today.year, today.month, today.day).timestamp()
        day_end   = day_start + 86400

        with self._session() as s:
            rows = (
                s.query(ActivityEvent)
                .filter(
                    ActivityEvent.pet_id == pet_id,
                    ActivityEvent.timestamp >= day_start,
                    ActivityEvent.timestamp < day_end,
                )
                .order_by(ActivityEvent.timestamp.asc())
                .all()
            )
            s.expunge_all()
            return rows

    def events_for_date(
        self, pet_id: str, for_date: "date"
    ) -> List[ActivityEvent]:
        """Return all events for a pet on the given date."""
        day_start = datetime(for_date.year, for_date.month, for_date.day).timestamp()
        day_end   = day_start + 86400
        with self._session() as s:
            rows = (
                s.query(ActivityEvent)
                .filter(
                    ActivityEvent.pet_id == pet_id,
                    ActivityEvent.timestamp >= day_start,
                    ActivityEvent.timestamp < day_end,
                )
                .order_by(ActivityEvent.timestamp.asc())
                .all()
            )
            s.expunge_all()
            return rows

    def all_pet_ids(self) -> List[str]:
        """Return list of distinct pet_ids seen in events."""
        with self._session() as s:
            rows = s.execute(
                text("SELECT DISTINCT pet_id FROM events ORDER BY pet_id")
            ).fetchall()
            return [r[0] for r in rows]
