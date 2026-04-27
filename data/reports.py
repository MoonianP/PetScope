"""
reports.py — Daily and weekly report generator for PetScope.

Produces markdown reports summarising pet activity, health flags,
most-active periods, hourly ASCII bar charts, trend vs yesterday,
and a vet-recommendation flag when lethargy persists.

Research basis:
  • Kim et al. 2024 (PMC10812422) — multifaceted health score computation
    from longitudinal behavioural data motivates structured daily reports.
  • Automated Pipeline for Cat Activity Detection (PMC11644777) — trend
    comparison between days supports early detection of health changes.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from data.logger import ActivityEvent, DailySummary, EventLogger

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _seconds_to_hm(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    return f"{h}h {m:02d}m"


def _most_active_period(
    events: List[ActivityEvent], window_seconds: int = 3600
) -> Optional[str]:
    """
    Find the 1-hour window with the most playing/grooming/eating activity.
    Returns "HH:MM–HH:MM" or None.
    """
    active_labels = {"playing", "grooming", "eating"}
    active_events = [e for e in events if e.activity in active_labels]
    if not active_events:
        return None

    timestamps = sorted(e.timestamp for e in active_events)
    best_start = timestamps[0]
    best_count = 0
    for start_ts in timestamps:
        count = sum(1 for t in timestamps if start_ts <= t < start_ts + window_seconds)
        if count > best_count:
            best_count = count
            best_start = start_ts

    start_dt = datetime.fromtimestamp(best_start)
    end_dt   = start_dt + timedelta(seconds=window_seconds)
    return f"{start_dt.strftime('%H:%M')}–{end_dt.strftime('%H:%M')}"


def _ascii_bar(value: float, max_value: float, width: int = 20) -> str:
    """Return a plain ASCII progress bar string."""
    if max_value <= 0:
        filled = 0
    else:
        filled = min(int(round(value / max_value * width)), width)
    return "█" * filled + "░" * (width - filled)


def _hourly_activity_chart(
    events: List[ActivityEvent],
    day_start_ts: float,
) -> str:
    """
    Build a text-based ASCII chart of activity minutes per hour.
    Returns a multi-line string suitable for markdown code blocks.
    """
    # Bucket events into 24 one-hour slots
    hourly: List[float] = [0.0] * 24   # seconds of non-idle/non-sleeping per hour

    active_labels = {"playing", "grooming", "eating"}
    sorted_evts   = sorted(events, key=lambda e: e.timestamp)

    for i, ev in enumerate(sorted_evts):
        seg_start = max(ev.timestamp, day_start_ts)
        seg_end   = (
            sorted_evts[i + 1].timestamp
            if i + 1 < len(sorted_evts)
            else seg_start + 1800
        )
        seg_end = min(seg_end, day_start_ts + 86400)
        if seg_end <= seg_start:
            continue
        if ev.activity not in active_labels:
            continue

        # Spread the duration across hours
        cursor = seg_start
        while cursor < seg_end:
            hour_idx  = int((cursor - day_start_ts) / 3600)
            if not (0 <= hour_idx < 24):
                break
            hour_end  = day_start_ts + (hour_idx + 1) * 3600
            chunk     = min(seg_end, hour_end) - cursor
            hourly[hour_idx] += chunk
            cursor = hour_end

    max_sec = max(hourly) if any(hourly) else 1
    lines   = ["Hourly Active Minutes (playing/grooming/eating):"]
    lines.append("")

    for h, sec in enumerate(hourly):
        mins    = sec / 60
        bar     = _ascii_bar(sec, max_sec, width=24)
        label   = f"{h:02d}:00"
        lines.append(f"  {label} {bar} {mins:4.0f}m")

    lines.append("")
    return "\n".join(lines)


def _trend_line(today_score: int, yesterday_score: Optional[int]) -> str:
    """Return a one-line trend summary vs yesterday."""
    if yesterday_score is None:
        return "📊 Trend: No comparison data (first day)"
    delta = today_score - yesterday_score
    if delta > 5:
        return f"📈 Trend: Better than yesterday (+{delta} pts) ✅"
    elif delta < -5:
        return f"📉 Trend: Worse than yesterday ({delta} pts) ⚠️"
    else:
        return f"➡️  Trend: Stable vs yesterday ({delta:+d} pts)"


def _check_lethargy_streak(
    el: EventLogger, pet_id: str, threshold: float = 0.75
) -> int:
    """
    Count consecutive days ending today where lethargy_index > threshold.
    Returns the streak length (0 if today is fine).
    """
    streak = 0
    for d in range(0, 7):   # look back up to 7 days
        check_date = date.today() - timedelta(days=d)
        summary    = el.summary_for_date(pet_id, check_date)
        if summary and summary.lethargy_index > threshold:
            streak += 1
        else:
            break
    return streak


# ---------------------------------------------------------------------------
# ReportGenerator
# ---------------------------------------------------------------------------

class ReportGenerator:
    """
    Generates daily and weekly markdown reports for each pet.

    Usage::

        gen = ReportGenerator(event_logger, report_dir="reports")
        report_text = gen.generate_daily_report("pet1", "Luna")
        report_path = gen.generate_daily("Luna")          # write to file
    """

    def __init__(self, event_logger: EventLogger, report_dir: str = "reports"):
        self.el         = event_logger
        self.report_dir = report_dir
        os.makedirs(report_dir, exist_ok=True)

    # ------------------------------------------------------------------
    # Core report builder (returns text)
    # ------------------------------------------------------------------

    def generate_daily_report(
        self,
        pet_id:    str,
        pet_name:  str,
        for_date:  Optional[date] = None,
    ) -> str:
        """
        Generate a rich daily report as a string.

        Args:
            pet_id:   Internal identifier (used for DB queries)
            pet_name: Display name (used in report headings)
            for_date: Target date (defaults to today)

        Returns:
            Markdown-formatted report string.
        """
        if for_date is None:
            for_date = date.today()

        day_start = datetime(for_date.year, for_date.month, for_date.day).timestamp()
        day_end   = day_start + 86400

        # ── Pull events for this day ──────────────────────────────────
        all_events = self.el.recent_events(pet_id, limit=5000)
        day_events = sorted(
            [e for e in all_events if day_start <= e.timestamp < day_end],
            key=lambda e: e.timestamp,
        )

        # ── Accumulate durations per activity ─────────────────────────
        activity_keys = ["sleeping", "idle", "grooming", "playing", "eating"]
        durations: Dict[str, float] = {k: 0.0 for k in activity_keys}

        for i, ev in enumerate(day_events):
            next_ts = (
                day_events[i + 1].timestamp
                if i + 1 < len(day_events)
                else min(ev.timestamp + 1800, day_end)
            )
            dur = max(next_ts - ev.timestamp, 0)
            if ev.activity in durations:
                durations[ev.activity] += dur

        total_active   = durations["playing"] + durations["grooming"] + durations["eating"]
        total_inactive = durations["sleeping"] + durations["idle"]
        total          = total_active + total_inactive or 1

        activity_score = min(100, int(total_active / total / 0.33 * 100))
        most_active    = _most_active_period(day_events)

        # ── Trend vs yesterday ─────────────────────────────────────────
        yesterday     = for_date - timedelta(days=1)
        yest_summary  = self.el.summary_for_date(pet_id, yesterday)
        yest_score    = yest_summary.activity_score if yest_summary else None
        trend_line    = _trend_line(activity_score, yest_score)

        # ── Lethargy streak & vet flag ─────────────────────────────────
        today_summary  = self.el.today_summary(pet_id)
        lethargy_idx   = today_summary.lethargy_index if today_summary else 0.0
        health_flags   = today_summary.health_flags   if today_summary else ""
        lethargy_streak = _check_lethargy_streak(self.el, pet_id)
        vet_flag        = lethargy_streak >= 3

        # ── ASCII hourly chart ─────────────────────────────────────────
        hourly_chart = _hourly_activity_chart(day_events, day_start)

        # ── Assemble report ───────────────────────────────────────────
        day_name = for_date.strftime("%A %d %b %Y")
        lines = [
            f"# 🐾 PetScope Daily Report — {pet_name}",
            f"**{day_name}**",
            "",
            "---",
            "",
            "## 📊 Activity Summary",
            "",
            f"| Activity    | Duration                        |",
            f"|-------------|--------------------------------|",
            f"| 💤 Sleeping | {_seconds_to_hm(durations['sleeping'])} |",
            f"| 😐 Idle     | {_seconds_to_hm(durations['idle'])} |",
            f"| 🐾 Grooming | {_seconds_to_hm(durations['grooming'])} |",
            f"| ⚡ Playing  | {_seconds_to_hm(durations['playing'])} |",
            f"| 🍽️ Eating  | {_seconds_to_hm(durations['eating'])} |",
            "",
            "## 🏃 Health Metrics",
            "",
            f"- **Activity score:** {activity_score}/100",
            f"- **Total sleep:** {_seconds_to_hm(durations['sleeping'])}",
            f"- **Most active period:** {most_active or 'N/A'}",
            f"- **Lethargy index:** {lethargy_idx:.0%}",
            f"- {trend_line}",
            "",
        ]

        # Vet recommendation
        if vet_flag:
            lines += [
                "## 🏥 Vet Recommendation",
                "",
                f"⚠️ **{pet_name} has shown high lethargy for {lethargy_streak} consecutive days.**",
                "   Consider scheduling a veterinary check-up if this pattern continues.",
                "",
            ]

        # Health flags
        if health_flags:
            lines += ["## ⚠️ Health Flags", ""]
            for flag in health_flags.split("|"):
                if flag.strip():
                    lines.append(f"- {flag.strip()}")
            lines.append("")
        else:
            lines += [
                "## ✅ Health Flags",
                "",
                "No health concerns detected today.",
                "",
            ]

        # Hourly chart
        lines += [
            "## ⏱️ Hourly Activity Chart",
            "",
            "```",
            hourly_chart,
            "```",
            "",
            "---",
            "",
            "*Generated by PetScope — all processing is local, no data leaves your machine.*",
        ]

        return "\n".join(lines)

    # ------------------------------------------------------------------
    # File-writing wrappers
    # ------------------------------------------------------------------

    def generate_daily(
        self,
        pet_id:   str,
        for_date: Optional[date] = None,
    ) -> str:
        """
        Generate a daily report and write it to the report directory.

        Returns:
            Path to the generated .md file.
        """
        if for_date is None:
            for_date = date.today()

        report_text = self.generate_daily_report(pet_id, pet_id, for_date)

        filename = f"{pet_id.lower()}_{for_date.isoformat()}.md"
        filepath = os.path.join(self.report_dir, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(report_text)

        logger.info(f"Daily report written: {filepath}")
        return filepath

    def generate_weekly(self, pet_id: str) -> str:
        """Generate a 7-day summary report and write it to disk."""
        today = date.today()
        lines = [
            f"# 🐾 PetScope Weekly Report — {pet_id}",
            f"**Week ending {today.strftime('%A %d %b %Y')}**",
            "",
            "---",
            "",
            "| Date       | Score | Sleep   | Playing | Lethargy | Flags |",
            "|------------|-------|---------|---------|----------|-------|",
        ]

        for d in range(6, -1, -1):
            day = today - timedelta(days=d)
            row = self.el.summary_for_date(pet_id, day)
            if row:
                flags    = "⚠️" if row.health_flags else "✅"
                lethargy = f"{row.lethargy_index:.0%}"
                lines.append(
                    f"| {day.isoformat()} | {row.activity_score:>5} "
                    f"| {_seconds_to_hm(row.sleep_seconds):>7} "
                    f"| {_seconds_to_hm(row.playing_seconds):>7} "
                    f"| {lethargy:>8} | {flags} |"
                )
            else:
                lines.append(f"| {day.isoformat()} | — | — | — | — | — |")

        lines += ["", "---", "", "*PetScope — Privacy-first local pet monitoring.*"]
        report_text = "\n".join(lines)

        filename = f"{pet_id.lower()}_week_{today.isoformat()}.md"
        filepath = os.path.join(self.report_dir, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(report_text)

        logger.info(f"Weekly report written: {filepath}")
        return filepath
