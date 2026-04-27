"""
timeline.py — SVG-based daily activity timeline generator for PetScope.

Produces a crisp, responsive SVG showing activity blocks proportional to
duration, a current-time marker, time-axis ticks, tooltips, and a legend.

Activity colour palette (matches dashboard CSS variables):
  sleeping : #818cf8 (indigo)
  grooming : #fbbf24 (amber)
  playing  : #34d399 (emerald)
  eating   : #fb923c (orange)
  idle     : #94a3b8 (slate)

Research basis:
  • Automated Pipeline for Cat Activity Detection (PMC11644777) — temporal
    activity visualisation aids owner interpretation of behavioural data.
  • Automated Video-Based Analysis for Zoo Animals (PMC8944680) — timeline
    overlays improve multi-session behavioural comparison.
"""

from __future__ import annotations

import time
from datetime import date, datetime
from typing import Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Colour palette
# ---------------------------------------------------------------------------

ACTIVITY_COLOURS: Dict[str, str] = {
    "sleeping": "#818cf8",
    "grooming": "#fbbf24",
    "playing":  "#34d399",
    "eating":   "#fb923c",
    "idle":     "#94a3b8",
}

ACTIVITY_LABELS: Dict[str, str] = {
    "sleeping": "💤 Sleeping",
    "grooming": "🐾 Grooming",
    "playing":  "⚡ Playing",
    "eating":   "🍽️ Eating",
    "idle":     "😐 Idle",
}

# Legacy support — imported by old code that used Activity enum colours
ACTIVITY_CSS_COLOURS = ACTIVITY_COLOURS


# ---------------------------------------------------------------------------
# TimelineGenerator
# ---------------------------------------------------------------------------

class TimelineGenerator:
    """
    Generates an SVG activity timeline from a list of activity segments.

    Usage (new API)::

        tg = TimelineGenerator()
        svg = tg.generate_svg([
            {"activity": "sleeping", "start": 0,    "end": 3600},
            {"activity": "playing",  "start": 3600, "end": 5400},
        ])

    Each segment dict must have:
        activity  : str  — one of sleeping/grooming/playing/eating/idle
        start     : float — seconds since day_start (or epoch timestamp)
        end       : float — seconds since day_start (or epoch timestamp)

    Optional:
        pet_id    : str  — ignored at render time, kept for upstream use
    """

    # SVG canvas constants (viewBox units)
    W  = 1000   # total width
    TH = 48     # track height
    AX = 64     # y-position of time-axis labels
    LY = 82     # y-position of legend row (top of legend rects)
    VH = 130    # total viewBox height

    def __init__(self) -> None:
        pass

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def generate_svg(
        self,
        segments: Sequence[Dict],
        day_start: Optional[float] = None,
        day_duration: float = 86400.0,
        show_now_marker: bool = True,
    ) -> str:
        """
        Build an SVG string from a list of activity segment dicts.

        Args:
            segments:      List of dicts with keys: activity, start, end
            day_start:     Epoch seconds for the start of the timeline window.
                           If None and values look like epoch timestamps,
                           auto-detected from min(start). If None and values
                           look like relative seconds (< 86400*2), use 0.
            day_duration:  Width of the window in seconds (default 86 400 = 1 day).
            show_now_marker: Draw a dashed "now" line at the current time.

        Returns:
            Complete SVG string (starts with ``<svg``).
        """
        if not segments:
            return self._empty_svg()

        # ── Normalise start/end values ────────────────────────────────
        starts = [float(s["start"]) for s in segments]
        ends   = [float(s["end"])   for s in segments]

        if day_start is None:
            # If values are epoch-like (> 1e9), anchor to min start
            if min(starts) > 1_000_000_000:
                day_start = min(starts)
            else:
                day_start = 0.0

        # ── Compute totals ────────────────────────────────────────────
        totals: Dict[str, float] = {}
        for seg in segments:
            act = str(seg.get("activity", "idle")).lower()
            dur = max(float(seg["end"]) - float(seg["start"]), 0)
            totals[act] = totals.get(act, 0.0) + dur

        # ── Activity blocks ───────────────────────────────────────────
        blocks_svg = self._render_blocks(segments, day_start, day_duration)

        # ── Time axis ticks (every 6 hours) ──────────────────────────
        ticks_svg = self._render_ticks(day_start, day_duration)

        # ── Now marker ───────────────────────────────────────────────
        now_svg = ""
        if show_now_marker:
            now_ts  = time.time()
            now_off = now_ts - day_start
            if 0 <= now_off <= day_duration:
                nx = now_off / day_duration * self.W
                now_svg = (
                    f'<line x1="{nx:.1f}" y1="0" x2="{nx:.1f}" y2="{self.TH}" '
                    f'stroke="rgba(248,250,252,0.75)" stroke-width="2" stroke-dasharray="5,3"/>'
                    f'<text x="{nx:.1f}" y="-5" text-anchor="middle" '
                    f'fill="#f1f5f9" font-size="10" font-family="Inter,system-ui,sans-serif">'
                    f'now</text>'
                )

        # ── Legend ────────────────────────────────────────────────────
        legend_svg = self._render_legend(totals)

        svg = (
            f'<svg viewBox="0 -12 {self.W} {self.VH}" '
            f'xmlns="http://www.w3.org/2000/svg" '
            f'style="width:100%;height:auto;display:block;">'
            # Track background
            f'<rect x="0" y="0" width="{self.W}" height="{self.TH}" '
            f'rx="8" fill="#1e293b"/>'
            # Activity blocks (clipped to track)
            f'<clipPath id="track-clip">'
            f'<rect x="0" y="0" width="{self.W}" height="{self.TH}" rx="8"/>'
            f'</clipPath>'
            f'<g clip-path="url(#track-clip)">{blocks_svg}</g>'
            # Ticks overlaid on top of track (no clip)
            f'{ticks_svg}'
            # Now marker
            f'{now_svg}'
            # Legend
            f'{legend_svg}'
            f'</svg>'
        )
        return svg

    # ------------------------------------------------------------------
    # Legacy / convenience wrapper (used by build_timeline_html callers)
    # ------------------------------------------------------------------

    def generate_html(
        self,
        pet_id: str,
        events: list,
        day_start_ts: Optional[float] = None,
    ) -> str:
        """
        Build an HTML fragment containing the SVG timeline.
        Accepts ActivityEvent ORM objects (with .timestamp and .activity attrs).
        """
        if day_start_ts is None:
            today = date.today()
            day_start_ts = datetime(today.year, today.month, today.day).timestamp()

        day_end_ts = day_start_ts + 86400
        now_ts     = min(time.time(), day_end_ts)

        sorted_events = sorted(events, key=lambda e: e.timestamp)
        segments: List[Dict] = []

        for i, ev in enumerate(sorted_events):
            seg_start = max(ev.timestamp, day_start_ts)
            seg_end   = (
                sorted_events[i + 1].timestamp
                if i + 1 < len(sorted_events)
                else now_ts
            )
            seg_end = min(seg_end, now_ts)
            if seg_end <= seg_start:
                continue
            segments.append({
                "activity": ev.activity,
                "start":    seg_start - day_start_ts,
                "end":      seg_end   - day_start_ts,
                "pet_id":   pet_id,
            })

        svg = self.generate_svg(
            segments,
            day_start=0.0,
            day_duration=now_ts - day_start_ts or 86400,
        )
        return f'<div style="font-family:sans-serif;margin:16px 0;">{svg}</div>'

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _render_blocks(
        self,
        segments: Sequence[Dict],
        day_start: float,
        day_duration: float,
    ) -> str:
        parts: List[str] = []
        W = self.W
        H = self.TH
        if day_duration <= 0:
            day_duration = 1

        for seg in segments:
            act   = str(seg.get("activity", "idle")).lower()
            start = float(seg["start"])
            end   = float(seg["end"])

            # Normalise absolute timestamps to relative offsets
            if start > day_start + day_duration * 2 and day_start > 0:
                start -= day_start
                end   -= day_start

            dur = max(end - start, 0)
            if dur == 0:
                continue

            x = start / day_duration * W
            w = max(dur / day_duration * W, 1)
            colour = ACTIVITY_COLOURS.get(act, "#64748b")
            label  = ACTIVITY_LABELS.get(act, act.capitalize())

            # Human-readable duration for tooltip
            h = int(dur // 3600)
            m = int((dur % 3600) // 60)
            dur_str = f"{h}h {m:02d}m" if h else f"{m}m"

            tooltip = f"{label} — {dur_str}"

            parts.append(
                f'<rect x="{x:.2f}" y="0" width="{w:.2f}" height="{H}" '
                f'fill="{colour}" opacity="0.92">'
                f'<title>{tooltip}</title>'
                f'</rect>'
            )
        return "".join(parts)

    def _render_ticks(self, day_start: float, day_duration: float) -> str:
        """Render hour tick marks and labels along the time axis."""
        parts: List[str] = []
        W   = self.W
        H   = self.TH
        AX  = self.AX

        # Use 6-hour intervals; adjust if window < 6h
        interval_h = 6 if day_duration >= 21600 else 1

        # Base hour for labels
        base_dt = datetime.fromtimestamp(day_start) if day_start > 0 else None

        total_hours = day_duration / 3600
        for h in range(0, int(total_hours) + 1, interval_h):
            x = h / total_hours * W
            # Tick line (subtle grid)
            parts.append(
                f'<line x1="{x:.1f}" y1="0" x2="{x:.1f}" y2="{H}" '
                f'stroke="rgba(255,255,255,0.07)" stroke-width="1"/>'
            )
            # Label
            if base_dt is not None:
                from datetime import timedelta
                label_dt = base_dt + timedelta(hours=h)
                label = label_dt.strftime("%H:%M")
            else:
                label = f"{int(day_start // 3600 + h):02d}:00"

            anchor = "start" if h == 0 else ("end" if h >= total_hours else "middle")
            parts.append(
                f'<text x="{x:.1f}" y="{AX}" text-anchor="{anchor}" '
                f'fill="#64748b" font-size="11" font-family="Inter,system-ui,sans-serif">'
                f'{label}</text>'
            )
        return "".join(parts)

    def _render_legend(self, totals: Dict[str, float]) -> str:
        """Render a compact horizontal legend below the timeline track."""
        parts: List[str] = []
        items = list(ACTIVITY_COLOURS.items())
        n     = len(items)
        item_w = self.W / n
        LY     = self.LY

        for i, (act, colour) in enumerate(items):
            lx    = i * item_w
            label = ACTIVITY_LABELS.get(act, act.capitalize())
            dur   = totals.get(act, 0.0)
            h     = int(dur // 3600)
            m     = int((dur % 3600) // 60)
            dur_str = f"{h}h {m:02d}m" if h else (f"{m}m" if dur > 0 else "—")

            # Colour swatch
            parts.append(
                f'<rect x="{lx + 2:.1f}" y="{LY}" width="12" height="12" '
                f'rx="3" fill="{colour}"/>'
            )
            # Label + duration
            parts.append(
                f'<text x="{lx + 18:.1f}" y="{LY + 10}" '
                f'fill="#94a3b8" font-size="10.5" font-family="Inter,system-ui,sans-serif">'
                f'{label}: {dur_str}</text>'
            )
        return "".join(parts)

    def _empty_svg(self) -> str:
        return (
            f'<svg viewBox="0 0 {self.W} {self.VH}" xmlns="http://www.w3.org/2000/svg" '
            f'style="width:100%;height:auto;display:block;">'
            f'<rect x="0" y="0" width="{self.W}" height="{self.TH}" rx="8" fill="#1e293b"/>'
            f'<text x="{self.W//2}" y="{self.TH//2 + 5}" text-anchor="middle" '
            f'fill="#64748b" font-size="14" font-family="Inter,system-ui,sans-serif">'
            f'No activity data yet</text>'
            f'</svg>'
        )


# ---------------------------------------------------------------------------
# Legacy function alias (backward compat with petscope.py callers)
# ---------------------------------------------------------------------------

def build_timeline_html(
    pet_id: str,
    events: list,
    day_start_ts: Optional[float] = None,
) -> str:
    """Backward-compatible wrapper around TimelineGenerator.generate_html()."""
    return TimelineGenerator().generate_html(pet_id, events, day_start_ts)
