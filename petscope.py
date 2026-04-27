#!/usr/bin/env python3
"""
petscope.py — PetScope v1 main entry point.

Privacy-first, local pet monitoring and activity analysis.
All processing runs on your machine. No data leaves your home.

Usage:
    python petscope.py                    # use config.yaml
    python petscope.py --config my.yaml   # custom config
    python petscope.py --no-dashboard     # headless mode

Research citations embedded in module docstrings:
  See core/detector.py, core/activity.py, core/health.py for full refs.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Dict, Optional

import cv2
import numpy as np
import yaml

# ---------------------------------------------------------------------------
# ASCII banner
# ---------------------------------------------------------------------------
BANNER = r"""
  ___     _   ____
 | _ \___| |_/ ___|  __  ___  _ __   ___
 |  _/ -_)  _\__ \ / _|/ _ \| '_ \ / -_)
 |_| \___|\__|___/ \__|\___/| .__/ \___|
                             |_|
  🐾  Privacy-first local pet monitoring  v1.0
  ─────────────────────────────────────────────
"""

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("petscope")


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def load_config(path: str = "config.yaml") -> dict:
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    return cfg


# ---------------------------------------------------------------------------
# Main application class
# ---------------------------------------------------------------------------

class PetScope:
    """
    Orchestrates the full PetScope pipeline:
      Camera capture → Detection → Tracking → Activity → Health → Dashboard
    """

    def __init__(self, config: dict):
        self.cfg = config

        # Extract config values with defaults
        self.camera_source = config.get("camera", 0)
        pets_cfg = config.get("pets", [{"name": "Pet-1", "species": "cat"}])
        self.pet_names    = [p["name"] for p in pets_cfg]
        self.pet_species  = {p["name"]: p.get("species", "cat") for p in pets_cfg}

        alert_cfg = config.get("alerts", {})
        self.lethargy_threshold    = alert_cfg.get("lethargy_threshold", 0.80)
        self.inactive_alert_hours  = alert_cfg.get("inactive_alert_hours", 4)
        self.unusual_zscore        = alert_cfg.get("unusual_behaviour_zscore", 2.5)

        dash_cfg = config.get("dashboard", {})
        self.dash_host = dash_cfg.get("host", "127.0.0.1")
        self.dash_port = dash_cfg.get("port", 8080)

        model_cfg = config.get("model", {})
        self.model_path = model_cfg.get("detector", "yolov8n.pt")
        self.confidence = model_cfg.get("confidence", 0.45)

        log_cfg = config.get("logging", {})
        self.db_path    = log_cfg.get("db_path", "petscope.db")
        self.report_dir = log_cfg.get("report_dir", "reports")

        # Components (initialised in setup())
        self.detector    = None
        self.tracker     = None
        self.activity_cl = None
        self.health_mon  = None
        self.alert_mgr   = None
        self.event_logger = None
        self.report_gen  = None

        # Runtime state
        self._running = False
        self._last_pet_seen: float = time.time()
        self._prev_activities: Dict[str, str] = {}

    def setup(self) -> None:
        """Initialise all pipeline components."""
        from core.detector  import PetDetector
        from core.tracker   import CentroidTracker
        from core.activity  import ActivityClassifier
        from core.health    import HealthMonitor
        from ui.alerts      import AlertManager
        from data.logger    import EventLogger
        from data.reports   import ReportGenerator

        self.detector     = PetDetector(self.model_path, self.confidence)
        self.tracker      = CentroidTracker(pet_names=self.pet_names)
        self.activity_cl  = ActivityClassifier()
        self.health_mon   = HealthMonitor(
            lethargy_threshold=self.lethargy_threshold,
            unusual_zscore_threshold=self.unusual_zscore,
        )
        self.alert_mgr    = AlertManager(enable_desktop=True)
        self.event_logger = EventLogger(self.db_path)
        self.report_gen   = ReportGenerator(self.event_logger, self.report_dir)

        # Wire dashboard dependencies
        from ui.dashboard import init_dependencies
        init_dependencies(
            alert_manager=self.alert_mgr,
            event_logger=self.event_logger,
            report_gen=self.report_gen,
        )
        logger.info("All PetScope components initialised.")

    def start_dashboard(self) -> threading.Thread:
        """Launch FastAPI dashboard in a background daemon thread."""
        from ui.dashboard import run_dashboard
        t = threading.Thread(
            target=run_dashboard,
            kwargs={"host": self.dash_host, "port": self.dash_port},
            daemon=True,
            name="petscope-dashboard",
        )
        t.start()
        logger.info(
            f"Dashboard running at http://{self.dash_host}:{self.dash_port}"
        )
        return t

    def run(self, no_dashboard: bool = False, dashboard_only: bool = False) -> None:
        """Main capture-and-process loop."""
        self.setup()

        if not no_dashboard:
            self.start_dashboard()

        if dashboard_only:
            logger.warning(
                "Running in dashboard-only mode — no camera feed. "
                "Grant camera access and restart to enable live monitoring."
            )
            self._running = True
            try:
                while self._running:
                    time.sleep(1)
            except KeyboardInterrupt:
                logger.info("Shutting down PetScope (Ctrl+C)…")
            finally:
                self._running = False
            return

        from core.detector import open_camera
        try:
            cap = open_camera(self.camera_source)
        except RuntimeError as exc:
            logger.error(
                f"Camera unavailable: {exc}\n"
                "  ➜  To fix: System Settings → Privacy & Security → Camera → enable Terminal.\n"
                "  ➜  Falling back to dashboard-only mode (no live feed)."
            )
            self._running = True
            try:
                while self._running:
                    time.sleep(1)
            except KeyboardInterrupt:
                logger.info("Shutting down PetScope (Ctrl+C)…")
            finally:
                self._running = False
            return

        frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.activity_cl.frame_w = frame_w
        self.activity_cl.frame_h = frame_h
        self.tracker.frame_w = frame_w
        self.tracker.frame_h = frame_h

        self._running = True
        logger.info(
            f"PetScope started — camera={self.camera_source!r} "
            f"pets={self.pet_names} "
            f"dashboard=http://{self.dash_host}:{self.dash_port}"
        )

        frame_count = 0
        fps_timer   = time.time()

        try:
            while self._running:
                ret, frame = cap.read()
                if not ret:
                    logger.warning("Camera read failed — retrying…")
                    time.sleep(0.5)
                    continue

                now = time.time()
                frame_count += 1

                # --- Detection ---
                detections = self.detector.detect(frame, timestamp=now)

                # --- Tracking ---
                tracks = self.tracker.update(detections)

                if tracks:
                    self._last_pet_seen = now

                # --- Activity classification per track ---
                pet_states: Dict[str, dict] = {}
                for track in tracks:
                    # Find matching detection (by bbox proximity)
                    act = self.activity_cl.update(
                        pet_id=track.name,
                        bbox=track.bbox,
                        timestamp=now,
                    )

                    # Detect activity transitions and log them
                    prev = self._prev_activities.get(track.name)
                    if prev != act.value:
                        self.event_logger.log_event(
                            pet_id=track.name,
                            activity=act.value,
                            confidence=0.9,
                            bbox=track.bbox,
                            timestamp=now,
                        )
                        if prev is not None:
                            self.health_mon.record_transition(
                                track.name,
                                __import__("core.activity", fromlist=["Activity"]).Activity(prev),
                                act,
                                now,
                            )
                        self._prev_activities[track.name] = act.value

                    self.health_mon.update_current_end(track.name, now)

                    # Health signals
                    signals = self.health_mon.compute(track.name, now)

                    # Trigger alerts if needed
                    self._check_alerts(track.name, signals)

                    pet_states[track.name] = {
                        "activity": act.value,
                        "score":    signals.activity_score,
                        "flags":    signals.flags,
                        "lethargy": signals.lethargy_index,
                    }

                # --- No-pet-detected alert ---
                inactive_secs = now - self._last_pet_seen
                if inactive_secs > self.inactive_alert_hours * 3600:
                    from ui.alerts import AlertType
                    self.alert_mgr.trigger(
                        AlertType.NO_PET,
                        "System",
                        f"No pet detected for {inactive_secs/3600:.1f}h",
                    )

                # --- Annotate frame and push to dashboard ---
                annotated = self.detector.draw(frame, detections)
                self._overlay_activity(annotated, tracks, pet_states)
                _, jpeg = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 75])
                from ui.dashboard import set_frame, set_pet_states
                set_frame(jpeg.tobytes())
                set_pet_states(pet_states)

                # --- FPS logging ---
                if frame_count % 150 == 0:
                    elapsed = time.time() - fps_timer
                    fps = 150 / elapsed if elapsed > 0 else 0
                    logger.info(f"Pipeline FPS: {fps:.1f}")
                    fps_timer = time.time()

        except KeyboardInterrupt:
            logger.info("Shutting down PetScope (Ctrl+C)…")
        finally:
            self._running = False
            cap.release()
            logger.info("Camera released. Goodbye! 🐾")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _overlay_activity(
        self,
        frame: np.ndarray,
        tracks: list,
        pet_states: Dict[str, dict],
    ) -> None:
        """Overlay pet name and current activity on the annotated frame."""
        from core.activity import ACTIVITY_COLOURS, Activity
        for track in tracks:
            info = pet_states.get(track.name, {})
            act_str = info.get("activity", "idle")
            try:
                act = Activity(act_str)
                colour = ACTIVITY_COLOURS.get(act, (180, 180, 180))
                # BGR already — reverse for OpenCV text colour
            except ValueError:
                colour = (180, 180, 180)

            x1, y1, _, _ = track.bbox
            label = f"{track.name}: {act_str}"
            cv2.putText(
                frame, label, (x1, max(y1 - 24, 16)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, colour, 2, cv2.LINE_AA,
            )

    def _check_alerts(self, pet_id: str, signals) -> None:
        """Evaluate health signals and fire alerts as needed."""
        from ui.alerts import AlertType
        if signals.lethargy_index > self.lethargy_threshold:
            self.alert_mgr.trigger(
                AlertType.LETHARGY,
                pet_id,
                f"{pet_id} has been {signals.lethargy_index:.0%} inactive "
                f"over the last 2h (threshold: {self.lethargy_threshold:.0%})",
            )
        if signals.unusual_behaviour:
            self.alert_mgr.trigger(
                AlertType.UNUSUAL,
                pet_id,
                f"{pet_id} behaviour is unusual "
                f"(z-score={signals.unusual_zscore:.1f} vs 7-day baseline)",
            )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    print(BANNER)

    parser = argparse.ArgumentParser(
        description="PetScope — Privacy-first local pet monitoring"
    )
    parser.add_argument(
        "--config", default="config.yaml",
        help="Path to config.yaml (default: config.yaml)"
    )
    parser.add_argument(
        "--no-dashboard", action="store_true",
        help="Run without web dashboard (headless mode)"
    )
    parser.add_argument(
        "--dashboard-only", action="store_true",
        help="Start dashboard only — skip camera (useful when camera permission is not granted)"
    )
    args = parser.parse_args()

    config_path = args.config
    if not Path(config_path).exists():
        logger.error(f"Config file not found: {config_path}")
        sys.exit(1)

    cfg = load_config(config_path)

    pet_names = [p["name"] for p in cfg.get("pets", [])]
    dash_host = cfg.get("dashboard", {}).get("host", "127.0.0.1")
    dash_port = cfg.get("dashboard", {}).get("port", 8080)

    print(f"  🐱  Pets       : {', '.join(pet_names) or '(none configured)'}")
    print(f"  📷  Camera     : {cfg.get('camera', 0)}")
    print(f"  🌐  Dashboard  : http://{dash_host}:{dash_port}")
    print(f"  🔒  Privacy    : All local — no cloud, no tracking")
    print()

    app_instance = PetScope(cfg)
    app_instance.run(
        no_dashboard=args.no_dashboard,
        dashboard_only=args.dashboard_only,
    )


if __name__ == "__main__":
    main()
