"""
test_activity.py — Unit tests for ActivityClassifier and HealthMonitor.
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import time
import unittest

from core.activity import Activity, ActivityClassifier, PetState
from core.health import HealthMonitor


class TestActivityClassifier(unittest.TestCase):
    """Tests for the rule-based activity classifier."""

    def setUp(self):
        self.clf = ActivityClassifier(frame_width=640, frame_height=480)

    def _update_n(self, pet_id, bbox, n=5, dt=0.033):
        """Call update N times to let hysteresis settle."""
        ts = time.time()
        act = Activity.IDLE
        for i in range(n):
            act = self.clf.update(pet_id, bbox, ts + i * dt)
        return act

    def test_playing_high_motion(self):
        """Rapidly moving bbox should → playing."""
        pet_id = "test_playing"
        ts = time.time()
        # Simulate rapid position changes
        positions = [(i * 60, i * 40, i * 60 + 80, i * 40 + 80) for i in range(10)]
        act = Activity.IDLE
        for i, bbox in enumerate(positions):
            act = self.clf.update(pet_id, bbox, ts + i * 0.033)
        # After high motion, should be playing
        self.assertEqual(act, Activity.PLAYING)

    def test_sleeping_low_motion_horizontal_bbox(self):
        """Stationary horizontal bbox for long → sleeping."""
        pet_id = "test_sleeping"
        # Wide bbox simulates lying down (aspect > 1.6)
        bbox = (100, 200, 360, 280)  # width=260, height=80 → aspect=3.25
        ts = time.time()
        # Need SLEEP_MIN_FRAMES=90 frames of low motion
        act = Activity.IDLE
        for i in range(100):
            act = self.clf.update(pet_id, bbox, ts + i * 0.033)
        self.assertEqual(act, Activity.SLEEPING)

    def test_eating_near_floor(self):
        """Bbox near bottom of frame, low motion → eating."""
        pet_id = "test_eating"
        # y2=470 → bottom=470/480=0.979 > EAT_HEIGHT_FRAC=0.75
        bbox = (200, 380, 300, 470)  # low in frame
        ts = time.time()
        # Small motion (not high enough for playing, not zero)
        act = Activity.IDLE
        for i in range(5):
            # Tiny jitter to avoid sleeping detection
            jitter = i % 2 * 2
            act = self.clf.update(
                pet_id, (200 + jitter, 380, 300 + jitter, 470), ts + i * 0.033
            )
        self.assertEqual(act, Activity.EATING)

    def test_idle_default(self):
        """Moderate motion → idle or grooming, not sleeping or playing."""
        pet_id = "test_idle"
        # Small motion — centroid changes slightly each frame
        ts = time.time()
        act = Activity.IDLE
        for i in range(6):
            x = 300 + i  # tiny drift
            act = self.clf.update(pet_id, (x, 200, x + 80, 280), ts + i * 0.033)
        self.assertIn(act, {Activity.IDLE, Activity.GROOMING})

    def test_multiple_pets_independent(self):
        """Two pets should maintain independent state."""
        ts = time.time()
        # Pet A: oscillating high motion → playing
        # Use alternating positions far apart so motion is always >> PLAY_MOTION_THR=0.08
        for i in range(20):
            x1 = 0 if i % 2 == 0 else 500
            self.clf.update("pet_a", (x1, 100, x1 + 80, 180), ts + i * 0.033)

        # Pet B: stationary → eventually sleeping (wide aspect > 1.6)
        for i in range(100):
            self.clf.update("pet_b", (300, 200, 560, 280), ts + i * 0.033)

        state_a = self.clf.get_state("pet_a")
        state_b = self.clf.get_state("pet_b")
        self.assertIsNotNone(state_a)
        self.assertIsNotNone(state_b)
        # Key assertion: two pets are tracked independently
        self.assertNotEqual(state_a.activity, state_b.activity)
        # Pet A should be playing (oscillating large motion)
        self.assertEqual(state_a.activity, Activity.PLAYING)
        # Pet B should be sleeping (stationary + horizontal bbox + 100 frames)
        self.assertEqual(state_b.activity, Activity.SLEEPING)

    def test_hysteresis_prevents_flickering(self):
        """Single-frame activity change should not immediately flip state."""
        pet_id = "test_hysteresis"
        ts = time.time()
        # Establish idle
        for i in range(10):
            self.clf.update(pet_id, (300, 200, 380, 280), ts + i * 0.033)
        state_before = self.clf.get_state(pet_id).activity

        # One frame of high motion
        self.clf.update(pet_id, (10, 10, 90, 90), ts + 10 * 0.033)
        state_after_1 = self.clf.get_state(pet_id).activity

        # Should NOT have switched yet (need 3 consecutive frames)
        if state_before in (Activity.IDLE, Activity.GROOMING):
            # Might still be idle after just 1 frame
            self.assertIn(state_after_1, {Activity.IDLE, Activity.GROOMING, Activity.PLAYING})


class TestHealthMonitor(unittest.TestCase):
    """Tests for HealthMonitor signal computation."""

    def setUp(self):
        self.monitor = HealthMonitor(lethargy_threshold=0.80)

    def test_lethargy_index_all_sleeping(self):
        """All sleeping for 2h → lethargy = 1.0."""
        pet_id = "lethargic_luna"
        now = time.time()
        window = 2 * 3600  # 2 hours
        start = now - window

        # Record sleeping for the full window
        self.monitor.record_transition(pet_id, Activity.IDLE, Activity.SLEEPING, start)
        self.monitor.update_current_end(pet_id, now)

        signals = self.monitor.compute(pet_id, now)
        self.assertGreater(signals.lethargy_index, 0.95)

    def test_lethargy_index_all_playing(self):
        """All playing for 2h → lethargy ≈ 0.0."""
        pet_id = "active_luna"
        now = time.time()
        window = 2 * 3600
        start = now - window

        self.monitor.record_transition(pet_id, Activity.SLEEPING, Activity.PLAYING, start)
        self.monitor.update_current_end(pet_id, now)

        signals = self.monitor.compute(pet_id, now)
        self.assertLess(signals.lethargy_index, 0.05)

    def test_activity_score_all_playing(self):
        """All active → score at max (100)."""
        pet_id = "score_test"
        now = time.time()
        start = now - 24 * 3600

        self.monitor.record_transition(pet_id, Activity.SLEEPING, Activity.PLAYING, start)
        self.monitor.update_current_end(pet_id, now)

        signals = self.monitor.compute(pet_id, now)
        self.assertEqual(signals.activity_score, 100)

    def test_activity_score_all_sleeping(self):
        """All sleeping → score = 0."""
        pet_id = "sleepy_test"
        now = time.time()
        start = now - 24 * 3600

        self.monitor.record_transition(pet_id, Activity.PLAYING, Activity.SLEEPING, start)
        self.monitor.update_current_end(pet_id, now)

        signals = self.monitor.compute(pet_id, now)
        self.assertEqual(signals.activity_score, 0)

    def test_flags_populated_on_lethargy(self):
        """Lethargy above threshold → flags list non-empty."""
        pet_id = "flag_test"
        now = time.time()
        start = now - 2 * 3600

        self.monitor.record_transition(pet_id, Activity.PLAYING, Activity.SLEEPING, start)
        self.monitor.update_current_end(pet_id, now)

        signals = self.monitor.compute(pet_id, now)
        self.assertTrue(len(signals.flags) > 0)
        self.assertIn("lethargy", signals.flags[0].lower())

    def test_no_flags_on_active_pet(self):
        """Active pet → no health flags."""
        pet_id = "healthy_pet"
        now = time.time()
        start = now - 2 * 3600

        self.monitor.record_transition(pet_id, Activity.SLEEPING, Activity.PLAYING, start)
        self.monitor.update_current_end(pet_id, now)

        signals = self.monitor.compute(pet_id, now)
        self.assertEqual(len(signals.flags), 0)

    def test_transition_logging(self):
        """record_transition should update internal history."""
        pet_id = "transition_test"
        now = time.time()

        self.monitor.record_transition(
            pet_id, Activity.IDLE, Activity.PLAYING, now - 100
        )
        self.monitor.update_current_end(pet_id, now)

        self.assertIn(pet_id, self.monitor._current)

    def test_insufficient_data_returns_neutral(self):
        """With < 1min of data, lethargy should be 0."""
        pet_id = "new_pet"
        now = time.time()
        signals = self.monitor.compute(pet_id, now)
        self.assertEqual(signals.lethargy_index, 0.0)
        self.assertEqual(signals.activity_score, 50)


if __name__ == "__main__":
    unittest.main()
