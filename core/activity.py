"""
activity.py — Activity classification for detected pets.

Classifies each tracked pet into one of 5 activity states:
  sleeping | grooming | playing | eating | idle

Method: rule-based heuristics derived from bounding-box geometry and
motion history — no additional model required, runs instantly on CPU.

Research basis:
  • Hussain & Ali 2023 (Semantic Scholar) — 1D-CNN on accelerometer for cat
    activity (resting/walking/grooming etc.) with 98.9% accuracy
  • Animal Behavior Analysis survey (arXiv:2405.14002) — posture + motion key
  • Computer Vision for Red Fox postures (PMC8833490) — bbox aspect ratio
    distinguishes sitting/lying/standing
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Deque, Dict, Optional, Tuple


class Activity(str, Enum):
    SLEEPING = "sleeping"
    GROOMING = "grooming"
    PLAYING  = "playing"
    EATING   = "eating"
    IDLE     = "idle"


# Display colours (BGR) for dashboard overlays
ACTIVITY_COLOURS = {
    Activity.SLEEPING: (120,  60,  60),   # dark blue-grey
    Activity.GROOMING: (200, 130, 255),   # lavender
    Activity.PLAYING:  (  0, 200,  50),   # bright green
    Activity.EATING:   (  0, 200, 255),   # amber-yellow
    Activity.IDLE:     (180, 180, 180),   # grey
}

ACTIVITY_EMOJI = {
    Activity.SLEEPING: "💤",
    Activity.GROOMING: "🐾",
    Activity.PLAYING:  "⚡",
    Activity.EATING:   "🍽️",
    Activity.IDLE:     "😐",
}

# --- tuneable thresholds ---------------------------------------------------
HISTORY_WINDOW    = 30   # frames kept in motion history
SLEEP_MIN_FRAMES  = 90   # must be low-motion for N frames before → sleeping
PLAY_MOTION_THR   = 0.08 # normalised centroid delta to be "high motion"
GROOM_MOTION_THR  = 0.02 # small repetitive motion threshold
EAT_HEIGHT_FRAC   = 0.75 # bbox bottom must be in lower 25% of frame


@dataclass
class PetState:
    """Running state for one tracked pet."""
    pet_id: str
    activity: Activity = Activity.IDLE
    activity_start: float = field(default_factory=time.time)
    history: Deque[Tuple[float, float]] = field(
        default_factory=lambda: deque(maxlen=HISTORY_WINDOW)
    )  # centroid (cx_norm, cy_norm)
    low_motion_streak: int = 0
    last_transition_time: float = field(default_factory=time.time)
    duration_seconds: float = 0.0


class ActivityClassifier:
    """
    Stateful activity classifier for multiple pets.

    Call update() once per frame per detected pet.
    Call get_state() to retrieve current Activity for a pet_id.
    """

    def __init__(self, frame_width: int = 640, frame_height: int = 480):
        self._states: Dict[str, PetState] = {}
        self.frame_w = frame_width
        self.frame_h = frame_height

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update(
        self,
        pet_id: str,
        bbox: Tuple[int, int, int, int],
        timestamp: float,
    ) -> Activity:
        """
        Update activity state for a pet given its current bounding box.

        Args:
            pet_id:    Unique pet identifier (e.g. "Pet-1" or "Luna")
            bbox:      (x1, y1, x2, y2) in pixels
            timestamp: current epoch time

        Returns:
            Current Activity enum value
        """
        state = self._states.setdefault(pet_id, PetState(pet_id=pet_id))
        cx_n, cy_n, aspect = self._bbox_features(bbox)

        # Compute motion delta (normalised)
        motion = 0.0
        if state.history:
            prev_cx, prev_cy = state.history[-1]
            motion = ((cx_n - prev_cx) ** 2 + (cy_n - prev_cy) ** 2) ** 0.5

        state.history.append((cx_n, cy_n))

        new_activity = self._classify(state, motion, aspect, cy_n)
        self._apply_transition(state, new_activity, timestamp)
        return state.activity

    def get_state(self, pet_id: str) -> Optional[PetState]:
        return self._states.get(pet_id)

    def all_states(self) -> Dict[str, PetState]:
        return dict(self._states)

    def remove_pet(self, pet_id: str) -> None:
        self._states.pop(pet_id, None)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _bbox_features(
        self, bbox: Tuple[int, int, int, int]
    ) -> Tuple[float, float, float]:
        """Return normalised centroid (cx, cy) and aspect ratio (w/h)."""
        x1, y1, x2, y2 = bbox
        w = max(x2 - x1, 1)
        h = max(y2 - y1, 1)
        cx_n = ((x1 + x2) / 2) / self.frame_w
        cy_n = ((y1 + y2) / 2) / self.frame_h
        return cx_n, cy_n, w / h

    def _classify(
        self,
        state: PetState,
        motion: float,
        aspect: float,
        cy_norm: float,
    ) -> Activity:
        """
        Rule-based classifier using motion, bounding-box aspect ratio,
        and vertical position.

        Rules derived from:
          • aspect > 1.6 + very low motion → sleeping (horizontal, still)
          • near floor (cy_norm > EAT_HEIGHT_FRAC) + low motion → eating
          • high motion (> PLAY_MOTION_THR) → playing
          • small repetitive motion (< GROOM_MOTION_THR but > 0) → grooming
          • otherwise → idle
        """
        # Track low-motion streak for sleep detection
        if motion < GROOM_MOTION_THR:
            state.low_motion_streak = min(
                state.low_motion_streak + 1, SLEEP_MIN_FRAMES + 10
            )
        else:
            state.low_motion_streak = max(state.low_motion_streak - 5, 0)

        # Priority order matters
        if (
            state.low_motion_streak >= SLEEP_MIN_FRAMES
            and aspect > 1.6
        ):
            return Activity.SLEEPING

        if motion > PLAY_MOTION_THR:
            return Activity.PLAYING

        if cy_norm > EAT_HEIGHT_FRAC and motion < PLAY_MOTION_THR:
            return Activity.EATING

        if GROOM_MOTION_THR <= motion < PLAY_MOTION_THR:
            return Activity.GROOMING

        return Activity.IDLE

    def _apply_transition(
        self,
        state: PetState,
        new_activity: Activity,
        timestamp: float,
    ) -> None:
        """Apply hysteresis: require 3 consistent frames before switching."""
        if not hasattr(state, "_candidate"):
            state._candidate = new_activity  # type: ignore[attr-defined]
            state._candidate_count = 0       # type: ignore[attr-defined]

        if new_activity == state._candidate:  # type: ignore[attr-defined]
            state._candidate_count += 1       # type: ignore[attr-defined]
        else:
            state._candidate = new_activity   # type: ignore[attr-defined]
            state._candidate_count = 1        # type: ignore[attr-defined]

        if (
            state._candidate_count >= 3       # type: ignore[attr-defined]
            and state._candidate != state.activity  # type: ignore[attr-defined]
        ):
            state.activity = state._candidate  # type: ignore[attr-defined]
            state.last_transition_time = timestamp
            state.activity_start = timestamp
            state.duration_seconds = 0.0
        else:
            state.duration_seconds = timestamp - state.activity_start
