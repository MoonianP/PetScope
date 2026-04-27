"""
test_detector.py — Unit tests for the PetDetector and CentroidTracker.

Tests use mock/stub objects to avoid requiring a real camera or YOLO model.
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import unittest
from unittest.mock import MagicMock, patch
import numpy as np

from core.detector import Detection, PetDetector, CAT_CLASS_ID, DOG_CLASS_ID
from core.tracker import CentroidTracker, Track


class TestDetection(unittest.TestCase):
    """Test the Detection dataclass."""

    def test_detection_creation(self):
        det = Detection(
            bbox=(10, 20, 100, 120),
            confidence=0.85,
            label="cat",
            class_id=CAT_CLASS_ID,
        )
        self.assertEqual(det.label, "cat")
        self.assertEqual(det.bbox, (10, 20, 100, 120))
        self.assertAlmostEqual(det.confidence, 0.85)

    def test_detection_dog(self):
        det = Detection(
            bbox=(50, 60, 200, 250),
            confidence=0.72,
            label="dog",
            class_id=DOG_CLASS_ID,
        )
        self.assertEqual(det.label, "dog")
        self.assertEqual(det.class_id, DOG_CLASS_ID)


class TestPetDetectorDraw(unittest.TestCase):
    """Test the draw method without needing a YOLO model."""

    def test_draw_returns_same_shape(self):
        detector = PetDetector.__new__(PetDetector)
        detector._frame_idx = 0
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        det = Detection(bbox=(50, 50, 200, 200), confidence=0.9,
                        label="cat", class_id=CAT_CLASS_ID)
        result = detector.draw(frame, [det])
        self.assertEqual(result.shape, frame.shape)
        # Frame should have been modified (not all zeros anymore)
        self.assertFalse(np.array_equal(result, frame))

    def test_draw_no_detections(self):
        detector = PetDetector.__new__(PetDetector)
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        result = detector.draw(frame, [])
        # No detections → frame unchanged
        self.assertTrue(np.array_equal(result, frame))


class TestCentroidTracker(unittest.TestCase):
    """Test the CentroidTracker."""

    def _make_det(self, bbox, label="cat"):
        return Detection(bbox=bbox, confidence=0.9,
                         label=label, class_id=CAT_CLASS_ID)

    def test_register_first_detection(self):
        tracker = CentroidTracker(frame_w=640, frame_h=480, pet_names=["Luna"])
        dets = [self._make_det((100, 100, 200, 200))]
        tracks = tracker.update(dets)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0].name, "Luna")

    def test_track_persists_across_frames(self):
        tracker = CentroidTracker(frame_w=640, frame_h=480, pet_names=["Luna"])
        det1 = self._make_det((100, 100, 200, 200))
        det2 = self._make_det((105, 105, 205, 205))  # slight movement
        tracker.update([det1])
        tracks = tracker.update([det2])
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0].name, "Luna")
        self.assertEqual(tracks[0].disappeared, 0)

    def test_track_disappears_on_no_detection(self):
        tracker = CentroidTracker(
            frame_w=640, frame_h=480, pet_names=["Luna"],
            max_disappeared=3,
        )
        tracker.update([self._make_det((100, 100, 200, 200))])
        for _ in range(4):
            tracker.update([])
        self.assertEqual(len(tracker._tracks), 0)

    def test_two_pets_tracked(self):
        tracker = CentroidTracker(frame_w=640, frame_h=480,
                                  pet_names=["Luna", "Biscuit"])
        dets = [
            self._make_det((10, 10, 100, 100), "cat"),
            self._make_det((400, 300, 500, 400), "dog"),
        ]
        tracks = tracker.update(dets)
        self.assertEqual(len(tracks), 2)
        names = {t.name for t in tracks}
        self.assertIn("Luna", names)
        self.assertIn("Biscuit", names)

    def test_fallback_name(self):
        """When more pets detected than named, fallback to 'Cat-N'."""
        tracker = CentroidTracker(frame_w=640, frame_h=480, pet_names=["Luna"])
        dets = [
            self._make_det((10, 10, 100, 100), "cat"),
            self._make_det((400, 300, 500, 400), "cat"),
        ]
        tracks = tracker.update(dets)
        names = {t.name for t in tracks}
        self.assertIn("Luna", names)
        self.assertTrue(any("Cat-" in n or n.startswith("cat") for n in names))


if __name__ == "__main__":
    unittest.main()
