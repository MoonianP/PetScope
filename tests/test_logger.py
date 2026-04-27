"""
test_logger.py — Unit tests for EventLogger (SQLite persistence layer).
"""

import os
import sys
import stat
import tempfile
import time
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.logger import EventLogger, ActivityEvent, AlertRecord


class TestEventLogger(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.db_path = self._tmp.name
        self.logger = EventLogger(db_path=self.db_path)

    def tearDown(self):
        try:
            os.unlink(self.db_path)
        except FileNotFoundError:
            pass

    # ── File permissions ──────────────────────────────────────────────────────

    def test_db_file_permissions_are_owner_only(self):
        """DB file must be chmod 600 (owner read/write only)."""
        mode = stat.S_IMODE(os.stat(self.db_path).st_mode)
        self.assertEqual(mode, 0o600, f"Expected 0o600, got {oct(mode)}")

    # ── log_event / recent_events ─────────────────────────────────────────────

    def test_log_and_retrieve_event(self):
        ts = time.time()
        self.logger.log_event("Luna", "sleeping", confidence=0.92,
                              bbox=(10, 20, 100, 80), timestamp=ts)
        events = self.logger.recent_events("Luna", limit=10)
        self.assertEqual(len(events), 1)
        ev = events[0]
        self.assertEqual(ev.pet_id, "Luna")
        self.assertEqual(ev.activity, "sleeping")
        self.assertAlmostEqual(ev.confidence, 0.92, places=2)
        self.assertEqual(ev.bbox_x1, 10)

    def test_log_activity_alias(self):
        """log_activity is an alias for log_event."""
        ts = time.time()
        self.logger.log_activity("Max", "playing", 0.85, (0, 0, 50, 50), ts)
        events = self.logger.recent_events("Max", limit=5)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].activity, "playing")

    def test_recent_events_limit(self):
        ts = time.time()
        for i in range(10):
            self.logger.log_event("Luna", "idle", timestamp=ts + i)
        events = self.logger.recent_events("Luna", limit=5)
        self.assertEqual(len(events), 5)

    def test_recent_events_empty_for_unknown_pet(self):
        events = self.logger.recent_events("ghost_pet")
        self.assertEqual(events, [])

    # ── all_pet_ids ───────────────────────────────────────────────────────────

    def test_all_pet_ids_returns_distinct_names(self):
        self.logger.log_event("Luna", "sleeping")
        self.logger.log_event("Max", "playing")
        self.logger.log_event("Luna", "idle")
        ids = self.logger.all_pet_ids()
        self.assertEqual(sorted(ids), ["Luna", "Max"])

    def test_all_pet_ids_empty_on_fresh_db(self):
        self.assertEqual(self.logger.all_pet_ids(), [])

    # ── get_today_events ──────────────────────────────────────────────────────

    def test_get_today_events_only_returns_today(self):
        now = time.time()
        yesterday = now - 86400
        self.logger.log_event("Luna", "sleeping", timestamp=yesterday)
        self.logger.log_event("Luna", "playing",  timestamp=now)
        today_events = self.logger.get_today_events("Luna")
        self.assertEqual(len(today_events), 1)
        self.assertEqual(today_events[0].activity, "playing")

    # ── log_alert / recent_db_alerts ─────────────────────────────────────────

    def test_log_and_retrieve_alert(self):
        ts = time.time()
        self.logger.log_alert("Luna", "warning", "lethargy",
                              "Luna inactive for 4h", timestamp=ts)
        alerts = self.logger.recent_db_alerts(limit=10)
        self.assertEqual(len(alerts), 1)
        a = alerts[0]
        self.assertEqual(a.pet_id, "Luna")
        self.assertEqual(a.severity, "warning")
        self.assertEqual(a.alert_type, "lethargy")
        self.assertIn("4h", a.message)

    def test_alert_filter_by_pet(self):
        self.logger.log_alert("Luna", "info",    "info", "msg1")
        self.logger.log_alert("Max",  "warning", "lethargy", "msg2")
        luna_alerts = self.logger.recent_db_alerts(pet_id="Luna")
        self.assertEqual(len(luna_alerts), 1)
        self.assertEqual(luna_alerts[0].pet_id, "Luna")

    def test_alerts_returned_newest_first(self):
        now = time.time()
        self.logger.log_alert("Luna", "info", "info", "first",  timestamp=now - 10)
        self.logger.log_alert("Luna", "info", "info", "second", timestamp=now)
        alerts = self.logger.recent_db_alerts()
        self.assertEqual(alerts[0].message, "second")

    # ── daily summary ─────────────────────────────────────────────────────────

    def test_today_summary_returns_none_when_absent(self):
        result = self.logger.today_summary("Luna")
        self.assertIsNone(result)

    def test_upsert_and_retrieve_daily_summary(self):
        from data.logger import DailySummary
        today = date.today().isoformat()
        summary = DailySummary(
            date=today,
            pet_id="Luna",
            sleep_seconds=3600.0,
            playing_seconds=1800.0,
            activity_score=72,
            lethargy_index=0.3,
            health_flags="",
        )
        self.logger.upsert_daily_summary(summary)
        retrieved = self.logger.today_summary("Luna")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.activity_score, 72)
        self.assertAlmostEqual(retrieved.sleep_seconds, 3600.0)

    def test_upsert_updates_existing_summary(self):
        from data.logger import DailySummary
        today = date.today().isoformat()
        s1 = DailySummary(date=today, pet_id="Luna", activity_score=60)
        self.logger.upsert_daily_summary(s1)
        s2 = DailySummary(date=today, pet_id="Luna", activity_score=80)
        self.logger.upsert_daily_summary(s2)
        retrieved = self.logger.today_summary("Luna")
        self.assertEqual(retrieved.activity_score, 80)


class TestEventLoggerEdgeCases(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.logger = EventLogger(db_path=self._tmp.name)
        self.db_path = self._tmp.name

    def tearDown(self):
        try:
            os.unlink(self.db_path)
        except FileNotFoundError:
            pass

    def test_log_event_without_bbox(self):
        self.logger.log_event("Luna", "grooming")
        events = self.logger.recent_events("Luna")
        self.assertEqual(len(events), 1)
        self.assertIsNone(events[0].bbox_x1)

    def test_multiple_pets_isolated(self):
        self.logger.log_event("Luna", "sleeping")
        self.logger.log_event("Max",  "playing")
        luna = self.logger.recent_events("Luna")
        maxx = self.logger.recent_events("Max")
        self.assertEqual(len(luna), 1)
        self.assertEqual(len(maxx), 1)
        self.assertEqual(luna[0].activity, "sleeping")
        self.assertEqual(maxx[0].activity, "playing")

    def test_events_for_date(self):
        yesterday = date.today() - timedelta(days=1)
        ts_yesterday = time.mktime(yesterday.timetuple()) + 3600
        self.logger.log_event("Luna", "idle",     timestamp=ts_yesterday)
        self.logger.log_event("Luna", "sleeping", timestamp=time.time())
        evs = self.logger.events_for_date("Luna", yesterday)
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0].activity, "idle")


if __name__ == "__main__":
    unittest.main()
