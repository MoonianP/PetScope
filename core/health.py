"""
health.py — Health signal computation for monitored pets.

Computes:
  • lethargy_index   — ratio of inactive time over last N hours
  • unusual_behaviour — z-score deviation from 7-day baseline
  • activity_score   — 0–100 daily activity score

Research basis:
  • Kim et al. 2024 (PMC10812422) — Dog Health Score via AI & multifaceted
    behavioural data; 87.5% alignment with vet diagnoses over 9-month study.
  • A System for Monitoring Animals (PMC11154535) — anomaly detection for
    hamsters using mask R-CNN + neural net; alerts on behavioural deviation.
  • Automated Pipeline for Cat Activity Detection (PMC11644777) — 1D-CNN
    with 98.9% accuracy; establishes that wearable/camera activity data can
    predict health outcomes when tracked over time.
"""

from __future__ import annotations

import logging
import statistics
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Tuple

from core.activity import Activity

logger = logging.getLogger(__name__)

# --- Configuration ---------------------------------------------------------
LETHARGY_WINDOW_HOURS  = 2.0    # rolling window for lethargy computation
BASELINE_WINDOW_DAYS   = 7      # days of history for anomaly baseline
ACTIVITY_SCORE_HOURS   = 24     # rolling 24h window for daily score
INACTIVE_ACTIVITIES    = {Activity.SLEEPING, Activity.IDLE}
ACTIVE_ACTIVITIES      = {Activity.PLAYING, Activity.GROOMING, Activity.EATING}


@dataclass
class HealthSignals:
    """Health snapshot for one pet at a point in time."""
    pet_id: str
    timestamp: float
    lethargy_index: float          # 0.0–1.0
    activity_score: int            # 0–100
    unusual_behaviour: bool
    unusual_zscore: float
    flags: List[str] = field(default_factory=list)


@dataclass
class _ActivityEvent:
    activity: Activity
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


class HealthMonitor:
    """
    Computes health signals per pet from activity event history.

    Usage:
        monitor = HealthMonitor()
        # Called whenever an activity transition occurs:
        monitor.record_transition(pet_id, old_activity, new_activity, timestamp)
        # Called to retrieve latest health snapshot:
        signals = monitor.compute(pet_id, now)
    """

    def __init__(
        self,
        lethargy_threshold: float = 0.80,
        unusual_zscore_threshold: float = 2.5,
    ):
        self.lethargy_threshold = lethargy_threshold
        self.unusual_zscore_threshold = unusual_zscore_threshold

        # pet_id → deque of ActivityEvent (ordered, pruned to 7 days)
        self._history: Dict[str, Deque[_ActivityEvent]] = defaultdict(
            lambda: deque(maxlen=10_000)
        )
        # pet_id → current in-progress event
        self._current: Dict[str, _ActivityEvent] = {}

    # ------------------------------------------------------------------

    def record_transition(
        self,
        pet_id: str,
        old_activity: Activity,
        new_activity: Activity,
        timestamp: float,
    ) -> None:
        """Call whenever the activity classifier changes state for a pet."""
        # Close the previous event
        if pet_id in self._current:
            ev = self._current[pet_id]
            ev.end = timestamp
            if ev.duration > 0:
                self._history[pet_id].append(ev)

        # Start a new event
        self._current[pet_id] = _ActivityEvent(
            activity=new_activity,
            start=timestamp,
            end=timestamp,
        )

    def update_current_end(self, pet_id: str, timestamp: float) -> None:
        """Extend the current event's end to 'now' (call each frame)."""
        if pet_id in self._current:
            self._current[pet_id].end = timestamp

    def compute(self, pet_id: str, now: Optional[float] = None) -> HealthSignals:
        """Compute all health signals for one pet."""
        if now is None:
            now = time.time()

        history = list(self._history[pet_id])

        # Include in-progress current event
        if pet_id in self._current:
            cur = self._current[pet_id]
            history.append(_ActivityEvent(cur.activity, cur.start, now))

        lethargy = self._lethargy_index(history, now)
        score    = self._activity_score(history, now)
        zscore, unusual = self._unusual_behaviour(history, now)

        flags: List[str] = []
        if lethargy > self.lethargy_threshold:
            flags.append(
                f"High lethargy index: {lethargy:.0%} inactive "
                f"over last {LETHARGY_WINDOW_HOURS:.0f}h"
            )
        if unusual:
            flags.append(
                f"Unusual behaviour detected (z-score={zscore:.1f})"
            )

        return HealthSignals(
            pet_id=pet_id,
            timestamp=now,
            lethargy_index=lethargy,
            activity_score=score,
            unusual_behaviour=unusual,
            unusual_zscore=zscore,
            flags=flags,
        )

    # ------------------------------------------------------------------
    # Signal computation helpers
    # ------------------------------------------------------------------

    def _lethargy_index(
        self, history: List[_ActivityEvent], now: float
    ) -> float:
        """
        Fraction of the last LETHARGY_WINDOW_HOURS spent in inactive states.
        """
        window_start = now - LETHARGY_WINDOW_HOURS * 3600
        inactive_sec = 0.0
        total_sec    = 0.0

        for ev in history:
            if ev.end < window_start:
                continue
            start = max(ev.start, window_start)
            end   = min(ev.end, now)
            dur   = max(end - start, 0)
            total_sec += dur
            if ev.activity in INACTIVE_ACTIVITIES:
                inactive_sec += dur

        if total_sec < 60:   # < 1 min of data — not enough to judge
            return 0.0
        return inactive_sec / total_sec

    def _activity_score(
        self, history: List[_ActivityEvent], now: float
    ) -> int:
        """
        0–100 score: proportion of last 24h spent in active states,
        scaled so a typical 8h/day active pet scores ~60–70.
        """
        window_start = now - ACTIVITY_SCORE_HOURS * 3600
        active_sec = 0.0
        total_sec  = 0.0

        for ev in history:
            if ev.end < window_start:
                continue
            start = max(ev.start, window_start)
            end   = min(ev.end, now)
            dur   = max(end - start, 0)
            total_sec += dur
            if ev.activity in ACTIVE_ACTIVITIES:
                active_sec += dur

        if total_sec < 60:
            return 50  # neutral default
        raw = active_sec / total_sec  # 0.0–1.0
        # Map: 0% active → 0, 33% active → 100 (cats sleep ~16h/day)
        return min(100, int(raw / 0.33 * 100))

    def _unusual_behaviour(
        self, history: List[_ActivityEvent], now: float
    ) -> Tuple[float, bool]:
        """
        Compare today's hourly activity distribution to 7-day baseline.
        Returns (z_score, is_unusual).
        """
        if not history:
            return 0.0, False

        def hourly_active_fraction(events: List[_ActivityEvent], start: float, end: float) -> float:
            active = sum(
                max(min(ev.end, end) - max(ev.start, start), 0)
                for ev in events
                if ev.activity in ACTIVE_ACTIVITIES
            )
            window = end - start
            return active / window if window > 0 else 0.0

        today_start = now - 24 * 3600
        today_frac = hourly_active_fraction(history, today_start, now)

        # Build 7-day daily fractions for baseline
        baseline_fracs = []
        for d in range(2, BASELINE_WINDOW_DAYS + 1):
            day_end   = now - (d - 1) * 86400
            day_start = now - d * 86400
            frac = hourly_active_fraction(history, day_start, day_end)
            if frac > 0:  # only include days with data
                baseline_fracs.append(frac)

        if len(baseline_fracs) < 3:
            return 0.0, False  # not enough history

        mean = statistics.mean(baseline_fracs)
        std  = statistics.stdev(baseline_fracs)

        if std < 1e-6:
            return 0.0, False

        zscore  = abs(today_frac - mean) / std
        unusual = zscore > self.unusual_zscore_threshold

        return zscore, unusual
