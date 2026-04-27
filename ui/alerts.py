"""
alerts.py — Alert system for PetScope.

Delivers alerts via:
  1. Python logging (always)
  2. macOS desktop notification via osascript (if on macOS)
  3. Extensible: add email/webhook via extra_handlers

Alert types:
  • LETHARGY      — >80% inactive for configured hours
  • UNUSUAL       — z-score anomaly vs 7-day baseline
  • NO_PET        — no pet detected for >2h
  • HEALTH_FLAG   — custom health signal
  • INFO          — informational notice

Severity mapping:
  🔴 critical  — HEALTH_FLAG
  🟡 warning   — LETHARGY, UNUSUAL, NO_PET
  🟢 info      — INFO

Research basis:
  • A System for Monitoring Animals (PMC11154535) — alert-on-anomaly
    paradigm for cage animals using mask R-CNN + neural net.
  • Samsung Vision AI (CES 2025) — commercial validation of real-time
    pet behaviour alerting motivates PetScope's local-first approach.
"""

from __future__ import annotations

import logging
import platform
import subprocess
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Deque, Dict, List, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Alert type & severity
# ---------------------------------------------------------------------------

class AlertType(str, Enum):
    LETHARGY    = "lethargy"
    UNUSUAL     = "unusual_behaviour"
    NO_PET      = "no_pet_detected"
    HEALTH_FLAG = "health_flag"
    INFO        = "info"


SEVERITY_MAP: Dict[AlertType, str] = {
    AlertType.LETHARGY:    "warning",
    AlertType.UNUSUAL:     "warning",
    AlertType.NO_PET:      "warning",
    AlertType.HEALTH_FLAG: "critical",
    AlertType.INFO:        "info",
}

SEVERITY_EMOJI: Dict[str, str] = {
    "critical": "🔴",
    "warning":  "🟡",
    "info":     "🟢",
}


# ---------------------------------------------------------------------------
# Alert dataclass
# ---------------------------------------------------------------------------

@dataclass
class Alert:
    """Structured alert record."""
    alert_type: AlertType
    pet_id:     str
    message:    str
    timestamp:  float = field(default_factory=time.time)
    severity:   str   = field(init=False)
    sent:       bool  = False

    def __post_init__(self) -> None:
        self.severity = SEVERITY_MAP.get(self.alert_type, "info")

    @property
    def emoji(self) -> str:
        return SEVERITY_EMOJI.get(self.severity, "🟢")

    def to_dict(self) -> dict:
        return {
            "type":     self.alert_type.value,
            "severity": self.severity,
            "pet":      self.pet_id,
            "message":  self.message,
            "ts":       self.timestamp,
            "emoji":    self.emoji,
        }


# ---------------------------------------------------------------------------
# AlertManager
# ---------------------------------------------------------------------------

class AlertManager:
    """
    Central alert dispatcher for PetScope.

    Maintains a ring-buffer of the last ``history_size`` alerts (default 100).
    Each alert type has a per-pet cooldown to avoid flooding.

    Usage::

        am = AlertManager()
        am.trigger(AlertType.LETHARGY, "Luna", "Luna has been inactive 4h")
        recent = am.recent_alerts(20)
    """

    # Minimum seconds between repeated alerts of the same type per pet
    COOLDOWN: Dict[AlertType, float] = {
        AlertType.LETHARGY:    3600,   # 1 hour
        AlertType.UNUSUAL:     7200,   # 2 hours
        AlertType.NO_PET:      3600,   # 1 hour
        AlertType.HEALTH_FLAG: 1800,   # 30 min
        AlertType.INFO:        0,      # no cooldown
    }

    def __init__(
        self,
        enable_desktop: bool = True,
        history_size:   int  = 100,
        extra_handlers: Optional[List[Callable[[Alert], None]]] = None,
    ) -> None:
        self.enable_desktop = enable_desktop and platform.system() == "Darwin"
        self.history_size   = history_size
        self.extra_handlers = extra_handlers or []

        self._last_sent: Dict[str, float] = {}       # key: f"{pet_id}:{alert_type}"
        self._history:   Deque[Alert]     = deque(maxlen=history_size)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def trigger(
        self,
        alert_type: AlertType,
        pet_id:     str,
        message:    str,
    ) -> Optional[Alert]:
        """
        Fire an alert, respecting per-type cooldown periods.

        Returns the Alert if dispatched, None if suppressed by cooldown.
        """
        key      = f"{pet_id}:{alert_type}"
        last     = self._last_sent.get(key, 0.0)
        cooldown = self.COOLDOWN.get(alert_type, 0)

        if time.time() - last < cooldown:
            logger.debug(f"Alert suppressed (cooldown): {key}")
            return None

        alert = Alert(alert_type=alert_type, pet_id=pet_id, message=message)
        self._dispatch(alert)
        self._last_sent[key] = time.time()
        self._history.append(alert)
        return alert

    def recent_alerts(self, limit: int = 20) -> List[Alert]:
        """Return the most recent *limit* alerts (newest last)."""
        history = list(self._history)
        return history[-limit:] if limit > 0 else history

    def all_alerts(self) -> List[Alert]:
        """Return all stored alerts (up to history_size)."""
        return list(self._history)

    def clear(self) -> None:
        """Clear the alert history."""
        self._history.clear()

    def alert_counts(self) -> Dict[str, int]:
        """Return a dict mapping severity → count for current history."""
        counts: Dict[str, int] = {"critical": 0, "warning": 0, "info": 0}
        for a in self._history:
            counts[a.severity] = counts.get(a.severity, 0) + 1
        return counts

    # ------------------------------------------------------------------
    # Dispatch internals
    # ------------------------------------------------------------------

    def _dispatch(self, alert: Alert) -> None:
        """Send alert via all configured channels."""
        self._log(alert)
        if self.enable_desktop:
            self._macos_notify(alert)
        for handler in self.extra_handlers:
            try:
                handler(alert)
            except Exception as exc:
                logger.warning(f"Alert handler error: {exc}")
        alert.sent = True

    def _log(self, alert: Alert) -> None:
        prefix = f"[{alert.emoji} {alert.alert_type.value.upper()}] {alert.pet_id}"
        msg    = f"{prefix} — {alert.message}"
        if alert.severity == "critical":
            logger.error(msg)
        elif alert.severity == "warning":
            logger.warning(msg)
        else:
            logger.info(msg)

    def _macos_notify(self, alert: Alert) -> None:
        """Send a macOS desktop notification via osascript."""
        title = f"PetScope — {alert.pet_id}"
        body  = alert.message
        # Escape double quotes for AppleScript
        title_esc = title.replace('"', '\\"')
        body_esc  = body.replace('"', '\\"')
        sound     = "Basso" if alert.severity == "critical" else "Glass"
        script = (
            f'display notification "{body_esc}" '
            f'with title "{title_esc}" '
            f'sound name "{sound}"'
        )
        try:
            subprocess.run(
                ["osascript", "-e", script],
                check=True,
                capture_output=True,
                timeout=5,
            )
            logger.debug(f"macOS notification sent for {alert.pet_id}")
        except FileNotFoundError:
            logger.debug("osascript not available (not on macOS)")
        except subprocess.CalledProcessError as exc:
            logger.warning(f"osascript error: {exc.stderr.decode().strip()}")
        except subprocess.TimeoutExpired:
            logger.warning("osascript timed out")
