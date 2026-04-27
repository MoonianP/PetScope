"""
detector.py — YOLOv8 pet detection module.

Detects cats and dogs in video frames using YOLOv8n (nano) for CPU-speed (~15 FPS).
Supports local webcam (int index) and RTSP streams.

Research basis:
  Arablouei et al. 2023 — wearable + MLP for livestock behavior classification
  Animal Behavior Analysis survey (arXiv:2405.14002) — YOLO recommended for real-time
  catAction (Hong & Shimtoku, ACM ACI 2024) — YOLOv5 for cat posture detection
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List, Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Optional ultralytics — graceful fallback when not installed
# ---------------------------------------------------------------------------
try:
    from ultralytics import YOLO  # type: ignore
    YOLO_AVAILABLE = True
except ImportError:
    YOLO_AVAILABLE = False
    print("⚠️  ultralytics not installed — detection disabled. Run: pip3 install ultralytics")

# COCO class IDs for cats and dogs
CAT_CLASS_ID = 15
DOG_CLASS_ID = 16
PET_CLASS_IDS = {CAT_CLASS_ID: "cat", DOG_CLASS_ID: "dog"}


@dataclass
class Detection:
    """A single pet detection result for one frame."""
    bbox: tuple          # (x1, y1, x2, y2) in pixels
    confidence: float
    label: str           # "cat" or "dog"
    class_id: int
    frame_idx: int = 0
    timestamp: float = 0.0


class PetDetector:
    """
    YOLOv8-based detector for cats and dogs.

    Usage:
        detector = PetDetector("yolov8n.pt", confidence=0.45)
        for frame in camera_frames:
            detections = detector.detect(frame)
    """

    def __init__(self, model_path: str = "yolov8n.pt", confidence: float = 0.45):
        self.model_path = model_path
        self.confidence = confidence
        self._model = None
        self._frame_idx = 0
        logger.info(f"PetDetector initialised — model={model_path} conf={confidence}")

    def _load_model(self):
        """Lazy-load the YOLO model on first use."""
        if not YOLO_AVAILABLE:
            logger.warning(
                "ultralytics not installed — running in mock mode (no detections). "
                "Run: pip3 install ultralytics"
            )
            self._model = "mock"
            return
        self._model = YOLO(self.model_path)
        logger.info(f"YOLO model loaded: {self.model_path}")

    def detect(self, frame: np.ndarray, timestamp: float = 0.0) -> List[Detection]:
        """
        Run detection on a single BGR frame.

        Args:
            frame: OpenCV BGR image array (H, W, 3)
            timestamp: epoch seconds for this frame

        Returns:
            List of Detection objects (cats and dogs only)
        """
        if self._model is None:
            self._load_model()

        self._frame_idx += 1
        detections: List[Detection] = []

        # Mock mode — ultralytics not installed
        if self._model == "mock":
            return detections

        try:
            results = self._model(
                frame,
                conf=self.confidence,
                classes=list(PET_CLASS_IDS.keys()),
                verbose=False,
            )

            for result in results:
                boxes = result.boxes
                if boxes is None:
                    continue
                for box in boxes:
                    cls_id = int(box.cls[0].item())
                    if cls_id not in PET_CLASS_IDS:
                        continue
                    x1, y1, x2, y2 = box.xyxy[0].tolist()
                    conf = float(box.conf[0].item())
                    detections.append(Detection(
                        bbox=(int(x1), int(y1), int(x2), int(y2)),
                        confidence=conf,
                        label=PET_CLASS_IDS[cls_id],
                        class_id=cls_id,
                        frame_idx=self._frame_idx,
                        timestamp=timestamp,
                    ))
        except Exception as exc:
            logger.warning(f"Detection error on frame {self._frame_idx}: {exc}")

        return detections

    def draw(self, frame: np.ndarray, detections: List[Detection]) -> np.ndarray:
        """
        Draw bounding boxes and labels on a copy of the frame.

        Returns:
            Annotated frame (BGR)
        """
        out = frame.copy()
        colour_map = {"cat": (255, 100, 0), "dog": (0, 165, 255)}
        for det in detections:
            x1, y1, x2, y2 = det.bbox
            colour = colour_map.get(det.label, (0, 255, 0))
            cv2.rectangle(out, (x1, y1), (x2, y2), colour, 2)
            label_text = f"{det.label} {det.confidence:.0%}"
            cv2.putText(
                out, label_text, (x1, max(y1 - 6, 0)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, colour, 1, cv2.LINE_AA,
            )
        return out


def open_camera(source: int | str) -> cv2.VideoCapture:
    """
    Open a local webcam or RTSP stream.

    Args:
        source: integer webcam index (0) or rtsp:// URL string

    Returns:
        cv2.VideoCapture object (caller must release it)
    """
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise RuntimeError(
            f"Could not open camera source: {source!r}. "
            "Check camera index or RTSP URL in config.yaml."
        )
    # Optimise buffer for low latency
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    logger.info(f"Camera opened: {source!r}")
    return cap
