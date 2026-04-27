"""
tracker.py — Simple centroid-based multi-pet tracker.

Maintains persistent pet identities across frames using nearest-centroid
matching. Assigns Pet-1, Pet-2, … or named pets from config.yaml.

Research basis:
  • APT-36K / APTv2 (arXiv:2312.15612) — animal pose tracking benchmark
    motivates the need for persistent identity across frames
  • Xu et al. 2024 — spatio-temporal transformer for animal visual tracking
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

MAX_DISAPPEARED = 30   # frames before a track is dropped
MAX_DISTANCE    = 0.25 # normalised centroid distance for association


@dataclass
class Track:
    """Active track for one pet."""
    track_id: int
    name: str
    label: str              # "cat" or "dog"
    centroid: Tuple[float, float]  # normalised (cx, cy)
    bbox: Tuple[int, int, int, int]
    disappeared: int = 0
    first_seen: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)


class CentroidTracker:
    """
    Lightweight centroid tracker — no external dependencies.

    Usage:
        tracker = CentroidTracker(frame_w=640, frame_h=480, pet_names=["Luna"])
        for frame in frames:
            detections = detector.detect(frame)
            tracks = tracker.update(detections)
    """

    def __init__(
        self,
        frame_w: int = 640,
        frame_h: int = 480,
        pet_names: Optional[List[str]] = None,
        max_disappeared: int = MAX_DISAPPEARED,
        max_distance: float = MAX_DISTANCE,
    ):
        self.frame_w = frame_w
        self.frame_h = frame_h
        self.pet_names = pet_names or []
        self.max_disappeared = max_disappeared
        self.max_distance = max_distance

        self._next_id = 1
        self._tracks: Dict[int, Track] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update(self, detections: list) -> List[Track]:
        """
        Update tracks with new detections.

        Args:
            detections: list of Detection objects from detector.py

        Returns:
            List of currently active Track objects
        """
        if not detections:
            # Mark all existing tracks as disappeared
            for track in self._tracks.values():
                track.disappeared += 1
            self._prune_lost()
            return list(self._tracks.values())

        # Compute input centroids (normalised)
        input_centroids = []
        for det in detections:
            x1, y1, x2, y2 = det.bbox
            cx = ((x1 + x2) / 2) / self.frame_w
            cy = ((y1 + y2) / 2) / self.frame_h
            input_centroids.append((cx, cy))

        if not self._tracks:
            # No existing tracks — register all
            for i, det in enumerate(detections):
                self._register(det, input_centroids[i])
        else:
            self._match_and_update(detections, input_centroids)

        self._prune_lost()
        return list(self._tracks.values())

    def get_track_by_id(self, track_id: int) -> Optional[Track]:
        return self._tracks.get(track_id)

    @property
    def active_tracks(self) -> List[Track]:
        return [t for t in self._tracks.values() if t.disappeared == 0]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _register(self, detection, centroid: Tuple[float, float]) -> Track:
        tid = self._next_id
        self._next_id += 1
        name = self._assign_name(tid, detection.label)
        track = Track(
            track_id=tid,
            name=name,
            label=detection.label,
            centroid=centroid,
            bbox=detection.bbox,
        )
        self._tracks[tid] = track
        logger.info(f"New track registered: {name} (id={tid})")
        return track

    def _assign_name(self, tid: int, label: str) -> str:
        """Use configured pet names in order; fall back to Pet-N."""
        idx = tid - 1
        if idx < len(self.pet_names):
            return self.pet_names[idx]
        return f"{label.capitalize()}-{tid}"

    def _match_and_update(self, detections: list, input_centroids: list) -> None:
        track_ids = list(self._tracks.keys())
        track_cents = [self._tracks[tid].centroid for tid in track_ids]

        # Build cost matrix
        cost = np.zeros((len(track_cents), len(input_centroids)))
        for r, tc in enumerate(track_cents):
            for c, ic in enumerate(input_centroids):
                cost[r, c] = ((tc[0] - ic[0]) ** 2 + (tc[1] - ic[1]) ** 2) ** 0.5

        # Greedy nearest-centroid matching (adequate for ≤5 pets)
        matched_rows, matched_cols = set(), set()
        rows = cost.min(axis=1).argsort()
        for r in rows:
            c = cost[r].argmin()
            if r in matched_rows or c in matched_cols:
                continue
            if cost[r, c] > self.max_distance:
                continue
            tid = track_ids[r]
            track = self._tracks[tid]
            track.centroid = input_centroids[c]
            track.bbox = detections[c].bbox
            track.disappeared = 0
            track.last_seen = time.time()
            matched_rows.add(r)
            matched_cols.add(c)

        # Unmatched tracks → increment disappeared
        for r, tid in enumerate(track_ids):
            if r not in matched_rows:
                self._tracks[tid].disappeared += 1

        # Unmatched detections → register as new tracks
        for c, det in enumerate(detections):
            if c not in matched_cols:
                self._register(det, input_centroids[c])

    def _prune_lost(self) -> None:
        lost = [
            tid for tid, t in self._tracks.items()
            if t.disappeared > self.max_disappeared
        ]
        for tid in lost:
            logger.info(f"Track lost: {self._tracks[tid].name} (id={tid})")
            del self._tracks[tid]
