"""
pose.py — Pose keypoint extraction for detected pets.

Uses YOLOv8-pose (if available) or falls back to bounding-box-derived
pseudo-keypoints for CPU-friendly operation.

Research basis:
  • SuperAnimal (Ye et al., Nature Communications 2024, arXiv:2203.07436)
    — foundation model for 45+ species, 10-100x more data-efficient than
    prior transfer learning; establishes 17 anatomical keypoints for quadrupeds.
  • APT-36K / APTv2 (arXiv:2312.15612) — large-scale animal pose benchmark
    with tracking; 36K frames across 30 species.
  • Fast animal pose estimation (PMC6899221) — DeepLabCut-style
    markerless tracking at video rates.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

# 17 SuperAnimal-Quadruped keypoint names (in order)
SUPERANIMAL_KEYPOINTS = [
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "throat", "withers",
    "front_left_paw", "front_right_paw",
    "elbow_left", "elbow_right",
    "back_left_paw", "back_right_paw",
    "knee_left", "knee_right",
    "tail_base", "tail_tip",
]


@dataclass
class PoseResult:
    """Keypoints for one detected pet."""
    pet_id: str
    keypoints: Dict[str, Tuple[float, float]]  # name → (x_norm, y_norm)
    confidence: Dict[str, float]               # name → confidence score
    is_estimated: bool = False                 # True if bbox-derived fallback


class PoseEstimator:
    """
    Pose estimator with graceful fallback.

    Priority:
      1. YOLOv8-pose model (yolov8n-pose.pt) — real keypoints
      2. Geometric fallback from bounding box — estimated keypoints

    The fallback allows PetScope to function fully without the pose model
    and enables the activity classifier to still use body-axis orientation.
    """

    def __init__(self, model_path: str = "yolov8n-pose.pt"):
        self.model_path = model_path
        self._model = None
        self._use_fallback = False

    def _try_load_model(self) -> bool:
        """Attempt to load pose model; set fallback flag on failure."""
        if self._use_fallback:
            return False
        try:
            from ultralytics import YOLO  # type: ignore
            self._model = YOLO(self.model_path)
            logger.info(f"Pose model loaded: {self.model_path}")
            return True
        except Exception as exc:
            logger.warning(
                f"Pose model unavailable ({exc}). "
                "Using geometric bbox fallback — pose data will be estimated."
            )
            self._use_fallback = True
            return False

    def estimate(
        self,
        frame: np.ndarray,
        pet_id: str,
        bbox: Tuple[int, int, int, int],
    ) -> PoseResult:
        """
        Estimate pose for one pet in a frame.

        Returns PoseResult with keypoints (real or estimated).
        """
        if self._model is None and not self._use_fallback:
            self._try_load_model()

        if not self._use_fallback and self._model is not None:
            return self._yolo_pose(frame, pet_id, bbox)
        return self._bbox_fallback(pet_id, bbox, frame.shape)

    # ------------------------------------------------------------------
    def _yolo_pose(
        self,
        frame: np.ndarray,
        pet_id: str,
        bbox: Tuple[int, int, int, int],
    ) -> PoseResult:
        """Extract keypoints using YOLOv8-pose."""
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = bbox
        crop = frame[max(y1-10, 0):y2+10, max(x1-10, 0):x2+10]

        kpts: Dict[str, Tuple[float, float]] = {}
        confs: Dict[str, float] = {}

        try:
            results = self._model(crop, verbose=False)
            if results and results[0].keypoints is not None:
                kp_data = results[0].keypoints.xyn[0]  # normalised to crop
                kp_conf = results[0].keypoints.conf[0] if results[0].keypoints.conf is not None else None
                for i, name in enumerate(SUPERANIMAL_KEYPOINTS[:len(kp_data)]):
                    kx, ky = float(kp_data[i][0]), float(kp_data[i][1])
                    # Convert crop-normalised → frame-normalised
                    abs_x = (x1 + kx * (x2 - x1)) / w
                    abs_y = (y1 + ky * (y2 - y1)) / h
                    kpts[name] = (abs_x, abs_y)
                    confs[name] = float(kp_conf[i]) if kp_conf is not None else 1.0
        except Exception as exc:
            logger.debug(f"YOLOv8-pose inference error: {exc}")
            return self._bbox_fallback(pet_id, bbox, frame.shape)

        return PoseResult(pet_id=pet_id, keypoints=kpts, confidence=confs, is_estimated=False)

    def _bbox_fallback(
        self,
        pet_id: str,
        bbox: Tuple[int, int, int, int],
        shape: Tuple[int, ...],
    ) -> PoseResult:
        """
        Estimate anatomical landmarks from bounding box geometry.

        Quadruped body-axis model:
          nose ≈ top-centre; tail ≈ bottom; paws ≈ bottom corners.
        """
        h, w = shape[:2]
        x1, y1, x2, y2 = bbox
        bw, bh = (x2 - x1) / w, (y2 - y1) / h
        cx = (x1 + x2) / (2 * w)
        cy = (y1 + y2) / (2 * h)
        left  = x1 / w
        right = x2 / w
        top   = y1 / h
        bot   = y2 / h

        kpts = {
            "nose":             (cx,              top + bh * 0.10),
            "left_eye":         (cx - bw * 0.12,  top + bh * 0.08),
            "right_eye":        (cx + bw * 0.12,  top + bh * 0.08),
            "left_ear":         (cx - bw * 0.18,  top + bh * 0.02),
            "right_ear":        (cx + bw * 0.18,  top + bh * 0.02),
            "throat":           (cx,              top + bh * 0.22),
            "withers":          (cx,              top + bh * 0.30),
            "elbow_left":       (left + bw*0.15,  top + bh * 0.55),
            "elbow_right":      (right- bw*0.15,  top + bh * 0.55),
            "front_left_paw":   (left + bw*0.10,  bot - bh * 0.05),
            "front_right_paw":  (right- bw*0.10,  bot - bh * 0.05),
            "knee_left":        (left + bw*0.18,  top + bh * 0.70),
            "knee_right":       (right- bw*0.18,  top + bh * 0.70),
            "back_left_paw":    (left + bw*0.12,  bot),
            "back_right_paw":   (right- bw*0.12,  bot),
            "tail_base":        (cx,              top + bh * 0.80),
            "tail_tip":         (cx,              bot + bh * 0.15),
        }
        confs = {k: 0.3 for k in kpts}  # low confidence = estimated

        return PoseResult(
            pet_id=pet_id, keypoints=kpts, confidence=confs, is_estimated=True
        )

    def body_axis_angle(self, pose: PoseResult) -> Optional[float]:
        """
        Compute head-to-tail body axis angle in degrees.
        0° = horizontal right, 90° = vertical down.
        """
        nose = pose.keypoints.get("nose")
        tail = pose.keypoints.get("tail_base")
        if nose is None or tail is None:
            return None
        dx = tail[0] - nose[0]
        dy = tail[1] - nose[1]
        import math
        return math.degrees(math.atan2(dy, dx))
