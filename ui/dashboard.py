"""
dashboard.py — World-class live web dashboard for PetScope.

FastAPI + SSE + MJPEG stream + glassmorphism dark UI.
Runs at http://127.0.0.1:8080 (local-only).

Endpoints:
  GET /                 — full HTML dashboard (SPA, SSE-driven)
  GET /video_feed       — MJPEG live camera stream
  GET /api/status       — JSON: current activity per pet + health metrics
  GET /api/timeline     — JSON: today's activity blocks for timeline
  GET /api/alerts       — JSON: recent alerts list
  GET /api/events       — Server-Sent Events stream (real-time updates)
  GET /api/report/today — today's markdown report as JSON

Research basis:
  • Automated Video-Based Analysis for Zoo Animals (PMC8944680)
  • Pet wellness monitoring commercial trend (2025 market data)
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

logger = logging.getLogger(__name__)

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "dashboard.html"

# ---------------------------------------------------------------------------
# Shared state — set by petscope.py main loop
# ---------------------------------------------------------------------------
_frame_lock   = threading.Lock()
_latest_frame: Optional[bytes] = None      # JPEG bytes of annotated frame
_pet_states:   Dict[str, Any] = {}         # pet_id → {activity, score, flags, lethargy}
_alert_manager: Optional[Any] = None
_event_logger:  Optional[Any] = None
_report_gen:    Optional[Any] = None

# SSE broadcast infrastructure
_sse_queues: List[asyncio.Queue] = []
_sse_queues_lock = threading.Lock()
_sse_loop: Optional[asyncio.AbstractEventLoop] = None


# ---------------------------------------------------------------------------
# Public API called by petscope.py
# ---------------------------------------------------------------------------

def set_frame(jpeg_bytes: bytes) -> None:
    """Push the latest annotated JPEG frame from the main loop."""
    global _latest_frame
    with _frame_lock:
        _latest_frame = jpeg_bytes


def set_pet_states(states: Dict[str, Any]) -> None:
    """Update pet activity/health state dict from the main loop."""
    global _pet_states
    _pet_states = states


def init_dependencies(
    alert_manager=None,
    event_logger=None,
    report_gen=None,
) -> None:
    """Wire up shared dependencies from petscope.py."""
    global _alert_manager, _event_logger, _report_gen
    _alert_manager = alert_manager
    _event_logger  = event_logger
    _report_gen    = report_gen


def broadcast_event(event_type: str, data: Dict[str, Any]) -> None:
    """
    Push a real-time event to all connected SSE clients.
    Thread-safe — can be called from the main loop thread.
    Uses put_nowait via call_soon_threadsafe to avoid blocking the event loop
    on slow or disconnected consumers.
    """
    if _sse_loop is None:
        return
    payload = json.dumps({"type": event_type, "ts": time.time(), **data})

    def _put(q: asyncio.Queue) -> None:
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            pass  # slow consumer — skip this event rather than stalling

    with _sse_queues_lock:
        for q in list(_sse_queues):
            _sse_loop.call_soon_threadsafe(_put, q)


# ---------------------------------------------------------------------------
# No-camera placeholder frame
# ---------------------------------------------------------------------------

def _generate_placeholder_frame() -> bytes:
    """Generate a 640×480 dark 'No Camera' frame as JPEG bytes."""
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    frame[:] = (15, 23, 42)       # #0f172a dark navy
    # Centred text using OpenCV
    lines = ["No Camera Signal", "", "Check your camera connection", "and restart PetScope."]
    y_start = 200
    for i, line in enumerate(lines):
        if not line:
            continue
        font_scale = 0.8 if i == 0 else 0.5
        thickness  = 2 if i == 0 else 1
        colour     = (129, 140, 248) if i == 0 else (148, 163, 184)
        (w, h), _ = cv2.getTextSize(
            line, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness
        )
        x = (640 - w) // 2
        y = y_start + i * 36
        cv2.putText(
            frame, line, (x, y),
            cv2.FONT_HERSHEY_SIMPLEX, font_scale, colour, thickness, cv2.LINE_AA,
        )
    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
    return buf.tobytes()


_PLACEHOLDER_FRAME: Optional[bytes] = None   # lazy-initialised


def _get_placeholder() -> bytes:
    global _PLACEHOLDER_FRAME
    if _PLACEHOLDER_FRAME is None:
        _PLACEHOLDER_FRAME = _generate_placeholder_frame()
    return _PLACEHOLDER_FRAME


# ---------------------------------------------------------------------------
# HTML Dashboard (single-page, SSE-driven) — loaded from templates/dashboard.html
# ---------------------------------------------------------------------------

def _load_dashboard_html() -> str:
    return _TEMPLATE_PATH.read_text(encoding="utf-8")


DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>🐾 PetScope — Live Dashboard</title>
<link rel="preconnect" href="https://fonts.googleapis.com"/>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin/>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet"/>
<style>
/* ─── Reset & Variables ─────────────────────────────────────────── */
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
:root {
  --bg:        #0f172a;
  --surface:   #1e293b;
  --surface2:  #263348;
  --border:    rgba(255,255,255,0.08);
  --border2:   rgba(255,255,255,0.14);
  --text:      #f1f5f9;
  --muted:     #94a3b8;
  --accent:    #6366f1;
  --accent-glow: rgba(99,102,241,0.3);

  /* Activity palette */
  --sleeping:  #818cf8;
  --grooming:  #fbbf24;
  --playing:   #34d399;
  --eating:    #fb923c;
  --idle:      #94a3b8;

  --sleeping-bg: rgba(129,140,248,0.12);
  --grooming-bg: rgba(251,191,36,0.12);
  --playing-bg:  rgba(52,211,153,0.12);
  --eating-bg:   rgba(251,146,60,0.12);
  --idle-bg:     rgba(148,163,184,0.10);

  --red:    #f87171;
  --yellow: #fbbf24;
  --green:  #34d399;

  --radius: 16px;
  --radius-sm: 10px;
  --gap: 16px;
}

body {
  font-family: 'Inter', system-ui, sans-serif;
  background: var(--bg);
  color: var(--text);
  min-height: 100vh;
  font-size: 14px;
  line-height: 1.5;
}

/* ─── Scrollbar ─────────────────────────────────────────────────── */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: var(--bg); }
::-webkit-scrollbar-thumb { background: var(--surface2); border-radius: 99px; }

/* ─── Glass card ─────────────────────────────────────────────────── */
.card {
  background: rgba(30,41,59,0.85);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 20px;
  position: relative;
  overflow: hidden;
}
.card::before {
  content:'';
  position:absolute;top:0;left:0;right:0;height:1px;
  background: linear-gradient(90deg, transparent, rgba(255,255,255,0.12), transparent);
}

/* ─── Navbar ─────────────────────────────────────────────────────── */
nav {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 24px;
  background: rgba(15,23,42,0.95);
  border-bottom: 1px solid var(--border);
  position: sticky;
  top: 0;
  z-index: 100;
  backdrop-filter: blur(20px);
}
.nav-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 1.2rem;
  font-weight: 700;
  color: var(--text);
  letter-spacing: -0.02em;
}
.nav-brand .paw { font-size: 1.4rem; }
.nav-center { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.nav-right { display: flex; align-items: center; gap: 12px; }

/* ─── Activity Badge ─────────────────────────────────────────────── */
.activity-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border-radius: 99px;
  font-size: 0.8rem;
  font-weight: 600;
  letter-spacing: 0.01em;
  transition: background 0.4s, color 0.4s;
}
.activity-badge .dot {
  width: 8px; height: 8px;
  border-radius: 50%;
  animation: pulse 2s infinite;
}
.activity-badge.sleeping { background: var(--sleeping-bg); color: var(--sleeping); }
.activity-badge.sleeping .dot { background: var(--sleeping); }
.activity-badge.grooming { background: var(--grooming-bg); color: var(--grooming); }
.activity-badge.grooming .dot { background: var(--grooming); }
.activity-badge.playing  { background: var(--playing-bg);  color: var(--playing);  }
.activity-badge.playing  .dot { background: var(--playing); }
.activity-badge.eating   { background: var(--eating-bg);   color: var(--eating);   }
.activity-badge.eating   .dot { background: var(--eating); }
.activity-badge.idle     { background: var(--idle-bg);     color: var(--idle);     }
.activity-badge.idle     .dot { background: var(--idle); }

@keyframes pulse {
  0%,100% { transform: scale(1); opacity: 1; }
  50%      { transform: scale(1.4); opacity: 0.7; }
}

/* ─── Rec indicator ─────────────────────────────────────────────── */
.rec-badge {
  display: flex; align-items: center; gap: 6px;
  padding: 5px 10px; border-radius: 99px;
  background: rgba(248,113,113,0.12);
  color: var(--red);
  font-size: 0.75rem; font-weight: 600;
}
.rec-dot {
  width: 8px; height: 8px; border-radius: 50%;
  background: var(--red);
  animation: blink 1.5s step-start infinite;
}
@keyframes blink { 0%,100%{opacity:1} 50%{opacity:0.2} }

/* ─── Main layout ────────────────────────────────────────────────── */
.page-content {
  max-width: 1400px;
  margin: 0 auto;
  padding: 20px var(--gap);
  display: flex;
  flex-direction: column;
  gap: var(--gap);
}

/* Top row: feed + status */
.top-row {
  display: grid;
  grid-template-columns: 1fr 340px;
  gap: var(--gap);
  align-items: start;
}
@media (max-width: 900px) {
  .top-row { grid-template-columns: 1fr; }
}

/* ─── Live feed ──────────────────────────────────────────────────── */
.feed-wrapper {
  position: relative;
  border-radius: var(--radius-sm);
  overflow: hidden;
  background: #000;
  aspect-ratio: 4/3;
}
.feed-wrapper img {
  width: 100%; height: 100%;
  object-fit: cover;
  display: block;
}
.no-camera-placeholder {
  position: absolute; inset: 0;
  display: none;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  background: var(--surface);
  color: var(--muted);
  text-align: center;
  padding: 24px;
}
.no-camera-placeholder .icon { font-size: 3rem; opacity: 0.4; }
.no-camera-placeholder h3 { color: var(--text); font-size: 1rem; }
.no-camera-placeholder p { font-size: 0.85rem; max-width: 260px; }
.no-camera-placeholder code {
  background: var(--bg); padding: 4px 8px; border-radius: 6px;
  font-size: 0.8rem; color: var(--accent);
}

/* ─── Pet status cards ───────────────────────────────────────────── */
#pet-cards { display: flex; flex-direction: column; gap: 14px; }
.pet-card {
  background: var(--surface2);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 16px;
  transition: border-color 0.3s;
}
.pet-card:hover { border-color: var(--border2); }
.pet-card-header {
  display: flex; align-items: center; justify-content: space-between;
  margin-bottom: 12px;
}
.pet-name { font-size: 1rem; font-weight: 600; }
.pet-duration { font-size: 0.75rem; color: var(--muted); }

/* Score bar */
.score-row { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }
.score-bar-track {
  flex: 1; height: 6px; background: rgba(255,255,255,0.08);
  border-radius: 99px; overflow: hidden;
}
.score-bar-fill {
  height: 100%; border-radius: 99px;
  background: linear-gradient(90deg, var(--accent), var(--playing));
  transition: width 0.6s cubic-bezier(.23,1,.32,1);
}
.score-label { font-size: 0.8rem; font-weight: 600; min-width: 42px; text-align: right; }

/* Health flags */
.health-flag {
  background: rgba(251,191,36,0.1);
  border-left: 3px solid var(--yellow);
  padding: 6px 10px;
  border-radius: 0 6px 6px 0;
  font-size: 0.8rem;
  color: var(--yellow);
  margin-top: 8px;
}

/* ─── Section labels ─────────────────────────────────────────────── */
.section-label {
  display: flex; align-items: center; justify-content: space-between;
  margin-bottom: 14px;
}
.section-label h2 {
  font-size: 0.85rem; font-weight: 600;
  text-transform: uppercase; letter-spacing: 0.08em;
  color: var(--muted);
}

/* ─── Timeline ───────────────────────────────────────────────────── */
#timeline-svg-container { width: 100%; }
#timeline-svg-container svg { width: 100%; height: auto; }

/* ─── Stats grid ─────────────────────────────────────────────────── */
.stats-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: var(--gap);
}
@media (max-width: 600px) { .stats-grid { grid-template-columns: 1fr; } }

.stat-card { text-align: center; }
.stat-card .stat-value {
  font-size: 2.2rem; font-weight: 700; letter-spacing: -0.04em;
  color: var(--text);
  transition: all 0.4s;
}
.stat-card .stat-label {
  font-size: 0.75rem; font-weight: 500;
  text-transform: uppercase; letter-spacing: 0.08em;
  color: var(--muted);
  margin-top: 2px;
}
.stat-card .stat-sub {
  font-size: 0.82rem; color: var(--muted);
  margin-top: 8px;
}
.stat-card .stat-sub.ok  { color: var(--green); }
.stat-card .stat-sub.warn{ color: var(--yellow); }
.stat-card .stat-sub.crit{ color: var(--red); }

/* Lethargy mini-bar */
.lethargy-bar {
  height: 6px; background: rgba(255,255,255,0.08);
  border-radius: 99px; overflow: hidden; margin: 8px 0;
}
.lethargy-bar-fill {
  height: 100%; border-radius: 99px;
  transition: width 0.6s cubic-bezier(.23,1,.32,1);
}

/* ─── Alerts ─────────────────────────────────────────────────────── */
.alerts-header {
  display: flex; align-items: center; justify-content: space-between;
}
.clear-btn {
  background: transparent;
  border: 1px solid var(--border2);
  color: var(--muted);
  padding: 4px 12px; border-radius: 6px;
  font-size: 0.78rem; cursor: pointer;
  font-family: inherit;
  transition: all 0.2s;
}
.clear-btn:hover { border-color: var(--red); color: var(--red); }

#alerts-list { display: flex; flex-direction: column; gap: 8px; margin-top: 12px; }
.alert-item {
  display: flex; align-items: flex-start; gap: 10px;
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  font-size: 0.85rem;
  animation: slideIn 0.3s ease;
}
@keyframes slideIn {
  from { opacity: 0; transform: translateY(-8px); }
  to   { opacity: 1; transform: translateY(0); }
}
.alert-item.critical { background: rgba(248,113,113,0.10); border-left: 3px solid var(--red); }
.alert-item.warning  { background: rgba(251,191,36,0.10);  border-left: 3px solid var(--yellow); }
.alert-item.info     { background: rgba(52,211,153,0.10);  border-left: 3px solid var(--green); }
.alert-icon { font-size: 1rem; line-height: 1.3; }
.alert-body { flex: 1; }
.alert-msg  { color: var(--text); }
.alert-meta { font-size: 0.75rem; color: var(--muted); margin-top: 2px; }
.no-alerts  { color: var(--muted); font-size: 0.85rem; padding: 8px 0; }

/* ─── Connection status ──────────────────────────────────────────── */
.conn-dot {
  width: 8px; height: 8px; border-radius: 50%;
  display: inline-block; margin-right: 4px;
  background: var(--muted);
  transition: background 0.3s;
}
.conn-dot.live { background: var(--green); }
.conn-dot.error{ background: var(--red);   }
.conn-label { font-size: 0.75rem; color: var(--muted); }

/* ─── Footer ─────────────────────────────────────────────────────── */
footer {
  text-align: center;
  color: var(--muted);
  font-size: 0.75rem;
  padding: 16px;
  border-top: 1px solid var(--border);
  margin-top: 4px;
}
</style>
</head>
<body>

<!-- ═══ NAVBAR ═══════════════════════════════════════════════════════════ -->
<nav>
  <div class="nav-brand">
    <span class="paw">🐾</span>
    PetScope
  </div>

  <div class="nav-center" id="nav-badges">
    <!-- filled by JS from SSE -->
    <span style="color:var(--muted);font-size:0.8rem;">Connecting…</span>
  </div>

  <div class="nav-right">
    <span class="rec-badge">
      <span class="rec-dot"></span>
      <span id="rec-timer">LIVE</span>
    </span>
    <span>
      <span class="conn-dot" id="conn-dot"></span>
      <span class="conn-label" id="conn-label">SSE</span>
    </span>
  </div>
</nav>

<!-- ═══ PAGE CONTENT ══════════════════════════════════════════════════════ -->
<div class="page-content">

  <!-- TOP ROW: Feed + Pet Cards ──────────────────────────────────────── -->
  <div class="top-row">

    <!-- Live Feed -->
    <div class="card">
      <div class="section-label">
        <h2>📷 Live Feed</h2>
        <span style="font-size:0.78rem;color:var(--muted)" id="feed-status">Connecting…</span>
      </div>
      <div class="feed-wrapper">
        <img id="feed-img" src="/video_feed" alt="Live camera feed"
             onerror="handleFeedError()" onload="handleFeedLoad()"/>
        <div class="no-camera-placeholder" id="no-camera">
          <div class="icon">📷</div>
          <h3>No Camera Signal</h3>
          <p>PetScope could not access a camera. Check your device index in</p>
          <code>config.yaml → camera: 0</code>
          <p style="margin-top:8px">All other sections still show historical data.</p>
        </div>
      </div>
    </div>

    <!-- Pet Status Cards -->
    <div class="card">
      <div class="section-label"><h2>🐾 Pet Status</h2></div>
      <div id="pet-cards">
        <div style="color:var(--muted);font-size:0.85rem;padding:12px 0;">
          Waiting for pet data…
        </div>
      </div>
    </div>

  </div>

  <!-- TIMELINE ────────────────────────────────────────────────────────── -->
  <div class="card">
    <div class="section-label">
      <h2>📅 Today's Activity Timeline</h2>
      <span style="font-size:0.78rem;color:var(--muted)" id="timeline-updated"></span>
    </div>
    <div id="timeline-svg-container">
      <svg viewBox="0 0 1000 90" xmlns="http://www.w3.org/2000/svg" id="timeline-svg">
        <rect x="0" y="0" width="1000" height="50" rx="8" fill="#1e293b"/>
        <text x="500" y="30" text-anchor="middle" fill="#64748b" font-size="14" font-family="Inter,sans-serif">
          No activity data yet
        </text>
      </svg>
    </div>
  </div>

  <!-- STATS GRID ──────────────────────────────────────────────────────── -->
  <div class="stats-grid">

    <div class="card stat-card">
      <div class="stat-value" id="stat-score">—</div>
      <div class="stat-label">Activity Score</div>
      <div class="stat-sub" id="stat-score-sub">out of 100</div>
    </div>

    <div class="card stat-card">
      <div class="stat-value" id="stat-sleep">—</div>
      <div class="stat-label">Sleep Today</div>
      <div class="stat-sub" id="stat-sleep-sub">hours of rest</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label" style="margin-bottom:8px">Lethargy Index</div>
      <div class="lethargy-bar">
        <div class="lethargy-bar-fill" id="lethargy-fill" style="width:0%;background:var(--green)"></div>
      </div>
      <div class="stat-value" style="font-size:1.6rem" id="stat-lethargy">—%</div>
      <div class="stat-sub ok" id="stat-lethargy-sub">Normal</div>
    </div>

  </div>

  <!-- ALERTS ──────────────────────────────────────────────────────────── -->
  <div class="card">
    <div class="alerts-header">
      <div class="section-label" style="margin-bottom:0"><h2>🔔 Alerts Log</h2></div>
      <button class="clear-btn" onclick="clearAlerts()">Clear All</button>
    </div>
    <div id="alerts-list">
      <div class="no-alerts">No alerts yet. PetScope is watching… 👀</div>
    </div>
  </div>

</div><!-- /page-content -->

<footer>
  🐾 PetScope &nbsp;·&nbsp; All processing is local &nbsp;·&nbsp;
  No data leaves your machine &nbsp;·&nbsp;
  <span id="footer-time"></span>
</footer>

<!-- ═══ JAVASCRIPT ════════════════════════════════════════════════════════ -->
<script>
/* ── Constants ─────────────────────────────────────────── */
const ACTIVITY_EMOJI = {
  sleeping: '💤', grooming: '🐾', playing: '⚡', eating: '🍽️', idle: '😐'
};
const SEVERITY_ICON = { critical: '🔴', warning: '🟡', info: '🟢' };
const SEVERITY_CLASS = { critical: 'critical', warning: 'warning', info: 'info' };

/* ── State ──────────────────────────────────────────────── */
let startTime   = Date.now();
let feedOk      = false;
let localAlerts = [];   // alert objects from SSE/fetch
let sseSource   = null;

/* ── Utility ────────────────────────────────────────────── */
function fmt_hm(seconds) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return h ? `${h}h ${String(m).padStart(2,'0')}m` : `${m}m`;
}
function fmt_time(ts) {
  return new Date(ts * 1000).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
}

/* ── Recording timer ────────────────────────────────────── */
function updateRecTimer() {
  const elapsed = Math.floor((Date.now() - startTime) / 1000);
  const h = Math.floor(elapsed / 3600);
  const m = Math.floor((elapsed % 3600) / 60);
  const s = elapsed % 60;
  const hh = h ? String(h).padStart(2,'0') + ':' : '';
  document.getElementById('rec-timer').textContent =
    `●REC ${hh}${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
  document.getElementById('footer-time').textContent =
    'Last updated: ' + new Date().toLocaleTimeString();
}
setInterval(updateRecTimer, 1000);

/* ── Feed handlers ──────────────────────────────────────── */
function handleFeedError() {
  document.getElementById('no-camera').style.display = 'flex';
  document.getElementById('feed-img').style.display  = 'none';
  document.getElementById('feed-status').textContent = 'No camera';
  feedOk = false;
}
function handleFeedLoad() {
  if (!feedOk) {
    document.getElementById('no-camera').style.display = 'none';
    document.getElementById('feed-img').style.display  = 'block';
    document.getElementById('feed-status').textContent = 'Streaming live';
    feedOk = true;
  }
}

/* ── Pet Cards ──────────────────────────────────────────── */
function renderPetCards(pets) {
  const nav = document.getElementById('nav-badges');
  const container = document.getElementById('pet-cards');
  if (!pets || Object.keys(pets).length === 0) return;

  nav.innerHTML = '';
  container.innerHTML = '';

  for (const [petId, info] of Object.entries(pets)) {
    const act      = info.activity || 'idle';
    const score    = info.score ?? 50;
    const lethargy = info.lethargy ?? 0;
    const flags    = info.flags || [];
    const dur      = info.duration_seconds ?? 0;
    const emoji    = ACTIVITY_EMOJI[act] || '❓';

    /* Nav badge */
    const badge = document.createElement('span');
    badge.className = `activity-badge ${act}`;
    badge.innerHTML = `<span class="dot"></span>${petId} ${emoji} ${act.charAt(0).toUpperCase()+act.slice(1)}`;
    nav.appendChild(badge);

    /* Pet card */
    const flagsHtml = flags.map(f =>
      `<div class="health-flag">⚠️ ${f}</div>`).join('');

    container.innerHTML += `
      <div class="pet-card">
        <div class="pet-card-header">
          <span class="pet-name">🐱 ${petId}</span>
          <span class="pet-duration">${fmt_hm(dur)} in session</span>
        </div>
        <span class="activity-badge ${act}" style="margin-bottom:10px">
          <span class="dot"></span>${emoji} ${act.toUpperCase()}
        </span>
        <div class="score-row" style="margin-top:12px">
          <div class="score-bar-track">
            <div class="score-bar-fill" style="width:${score}%"></div>
          </div>
          <span class="score-label">${score}/100</span>
        </div>
        ${flagsHtml}
      </div>`;

    /* Stats */
    updateStats(score, lethargy, info);
  }
}

/* ── Stats Grid ─────────────────────────────────────────── */
function updateStats(score, lethargy, info) {
  // Activity score
  const scoreEl = document.getElementById('stat-score');
  if (scoreEl) {
    scoreEl.textContent = score;
    const sub = document.getElementById('stat-score-sub');
    if (sub) sub.textContent = score >= 70 ? '✅ Very Active' : score >= 40 ? '🟡 Moderate' : '⚠️ Low Activity';
  }

  // Lethargy
  const lp = Math.round((lethargy || 0) * 100);
  const fill = document.getElementById('lethargy-fill');
  const lval = document.getElementById('stat-lethargy');
  const lsub = document.getElementById('stat-lethargy-sub');
  if (fill) {
    fill.style.width = lp + '%';
    fill.style.background = lp < 50 ? 'var(--green)' : lp < 80 ? 'var(--yellow)' : 'var(--red)';
  }
  if (lval) lval.textContent = lp + '%';
  if (lsub) {
    lsub.textContent = lp < 50 ? 'Normal' : lp < 80 ? 'Elevated' : 'High — check pet!';
    lsub.className   = 'stat-sub ' + (lp < 50 ? 'ok' : lp < 80 ? 'warn' : 'crit');
  }
}

/* ── Timeline SVG ───────────────────────────────────────── */
function renderTimeline(data) {
  if (!data || !data.segments) return;
  const W = 1000, H = 50, LY = 70;
  const now_pct = data.now_pct ?? 100;
  const colorMap = {
    sleeping:'#818cf8', grooming:'#fbbf24', playing:'#34d399',
    eating:'#fb923c', idle:'#475569'
  };
  const label = {
    sleeping:'💤 Sleeping', grooming:'🐾 Grooming', playing:'⚡ Playing',
    eating:'🍽️ Eating', idle:'😐 Idle'
  };

  let rects = '';
  for (const seg of data.segments) {
    const x = seg.start_pct * W / 100;
    const w = Math.max(seg.width_pct * W / 100, 1);
    const col = colorMap[seg.activity] || '#64748b';
    const lbl = label[seg.activity] || seg.activity;
    rects += `<rect x="${x.toFixed(1)}" y="0" width="${w.toFixed(1)}" height="${H}"
      fill="${col}" rx="0">
      <title>${lbl} — ${seg.duration_hm} (${seg.start_time}–${seg.end_time})</title>
    </rect>`;
  }

  // Time axis ticks
  let ticks = '';
  for (let h = 0; h <= 24; h += 6) {
    const x = h / 24 * W;
    const lbl2 = String(h).padStart(2,'0') + ':00';
    ticks += `<line x1="${x}" y1="0" x2="${x}" y2="${H}" stroke="rgba(255,255,255,0.06)" stroke-width="1"/>`;
    ticks += `<text x="${x}" y="${LY}" text-anchor="${h===0?'start':h===24?'end':'middle'}"
      fill="#64748b" font-size="11" font-family="Inter,sans-serif">${lbl2}</text>`;
  }

  // Current time marker
  const cx = now_pct * W / 100;
  const nowMarker = `<line x1="${cx.toFixed(1)}" y1="0" x2="${cx.toFixed(1)}" y2="${H}"
    stroke="rgba(248,250,252,0.6)" stroke-width="2" stroke-dasharray="4,3"/>
    <text x="${cx.toFixed(1)}" y="-4" text-anchor="middle" fill="#f1f5f9" font-size="10" font-family="Inter,sans-serif">now</text>`;

  // Legend
  const legendItems = Object.entries(colorMap);
  const lw = W / legendItems.length;
  let legend = '';
  legendItems.forEach(([act, col], i) => {
    const lx = i * lw;
    const tot = (data.totals || {})[act] || '0m';
    legend += `<rect x="${lx+2}" y="${H+14}" width="12" height="12" rx="3" fill="${col}"/>
      <text x="${lx+18}" y="${H+24}" fill="#94a3b8" font-size="10.5" font-family="Inter,sans-serif">
        ${label[act]}: ${tot}</text>`;
  });

  const svg = `<svg viewBox="0 -8 ${W} ${H+50}" xmlns="http://www.w3.org/2000/svg">
    <rect x="0" y="0" width="${W}" height="${H}" rx="8" fill="#1e293b"/>
    ${rects}
    ${ticks}
    ${nowMarker}
    ${legend}
  </svg>`;

  document.getElementById('timeline-svg-container').innerHTML = svg;
  const upd = document.getElementById('timeline-updated');
  if (upd) upd.textContent = 'Updated ' + new Date().toLocaleTimeString();
}

/* ── Alerts ─────────────────────────────────────────────── */
function renderAlerts(alerts) {
  const list = document.getElementById('alerts-list');
  if (!alerts || alerts.length === 0) {
    list.innerHTML = '<div class="no-alerts">No alerts yet. PetScope is watching… 👀</div>';
    return;
  }
  list.innerHTML = alerts.slice().reverse().map(a => {
    const sev   = a.severity || 'info';
    const icon  = SEVERITY_ICON[sev]  || '🟢';
    const cls   = SEVERITY_CLASS[sev] || 'info';
    return `<div class="alert-item ${cls}">
      <span class="alert-icon">${icon}</span>
      <div class="alert-body">
        <div class="alert-msg">${a.message}</div>
        <div class="alert-meta">${a.pet || 'System'} &nbsp;·&nbsp; ${fmt_time(a.ts)}</div>
      </div>
    </div>`;
  }).join('');
}

function clearAlerts() {
  localAlerts = [];
  renderAlerts([]);
}

/* ── Fetch timeline ─────────────────────────────────────── */
async function fetchTimeline() {
  try {
    const r = await fetch('/api/timeline');
    if (r.ok) renderTimeline(await r.json());
  } catch(e) { /* silent */ }
}

/* ── Fetch alerts ───────────────────────────────────────── */
async function fetchAlerts() {
  try {
    const r = await fetch('/api/alerts');
    if (r.ok) {
      localAlerts = await r.json();
      renderAlerts(localAlerts);
    }
  } catch(e) { /* silent */ }
}

/* ── SSE connection ─────────────────────────────────────── */
function connectSSE() {
  if (sseSource) sseSource.close();
  sseSource = new EventSource('/api/events');
  const dot   = document.getElementById('conn-dot');
  const label = document.getElementById('conn-label');

  sseSource.onopen = () => {
    dot.className   = 'conn-dot live';
    label.textContent = 'Live';
  };
  sseSource.onerror = () => {
    dot.className   = 'conn-dot error';
    label.textContent = 'Reconnecting…';
    setTimeout(connectSSE, 5000);
  };

  sseSource.onmessage = (e) => {
    let data;
    try { data = JSON.parse(e.data); } catch { return; }

    if (data.type === 'metrics' && data.pets) {
      renderPetCards(data.pets);
    }
    if (data.type === 'timeline') {
      renderTimeline(data);
    }
    if (data.type === 'alert' && data.alert) {
      localAlerts.push(data.alert);
      renderAlerts(localAlerts);
    }
    if (data.type === 'sleep_stat' && data.value !== undefined) {
      const el = document.getElementById('stat-sleep');
      if (el) el.textContent = fmt_hm(data.value);
    }
  };
}

/* ── Boot ───────────────────────────────────────────────── */
(async function boot() {
  connectSSE();
  await fetchAlerts();
  await fetchTimeline();
  // Refresh alerts & timeline every 30s
  setInterval(fetchAlerts,  30_000);
  setInterval(fetchTimeline, 30_000);
})();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

from contextlib import asynccontextmanager


@asynccontextmanager
async def _lifespan(application: "FastAPI"):
    """Capture the running event loop for cross-thread SSE broadcasting."""
    global _sse_loop
    _sse_loop = asyncio.get_event_loop()
    logger.info("PetScope Dashboard started — SSE loop captured")
    yield


app = FastAPI(title="PetScope Dashboard", docs_url=None, redoc_url=None, lifespan=_lifespan)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def dashboard() -> HTMLResponse:
    """Serve the main dashboard SPA."""
    return HTMLResponse(content=_load_dashboard_html())


@app.get("/video_feed")
async def video_feed() -> StreamingResponse:
    """MJPEG streaming endpoint (~15 fps cap). Falls back to placeholder if no camera."""

    def _frame_gen():
        while True:
            with _frame_lock:
                frame = _latest_frame
            data = frame if frame is not None else _get_placeholder()
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + data + b"\r\n"
            )
            time.sleep(0.066)   # ~15 fps

    return StreamingResponse(
        _frame_gen(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


# Keep /feed for backward compatibility with older petscope.py versions
@app.get("/feed")
async def feed_compat() -> StreamingResponse:
    return await video_feed()


@app.get("/api/status")
async def api_status() -> JSONResponse:
    """JSON snapshot: current activity, score, lethargy per pet."""
    return JSONResponse({
        "pets": _pet_states,
        "ts":   time.time(),
    })


@app.get("/api/timeline")
async def api_timeline() -> JSONResponse:
    """JSON: today's activity blocks for the timeline SVG."""
    if _event_logger is None:
        return JSONResponse({"segments": [], "totals": {}, "now_pct": 100})

    today = date.today()
    day_start = datetime(today.year, today.month, today.day).timestamp()
    day_end   = day_start + 86400
    now_ts    = min(time.time(), day_end)
    now_pct   = (now_ts - day_start) / 86400 * 100

    try:
        pet_ids = _event_logger.all_pet_ids()
        if not pet_ids:
            # Fallback to pet_states keys
            pet_ids = list(_pet_states.keys())
    except Exception:
        pet_ids = list(_pet_states.keys())

    if not pet_ids:
        return JSONResponse({"segments": [], "totals": {}, "now_pct": now_pct})

    # Use the first pet for the timeline (extend later for multi-pet)
    pet_id = pet_ids[0]
    try:
        events = _event_logger.recent_events(pet_id, limit=500)
    except Exception as exc:
        logger.warning(f"Timeline query error: {exc}")
        return JSONResponse({"segments": [], "totals": {}, "now_pct": now_pct})

    # Filter to today
    day_events = sorted(
        [e for e in events if day_start <= e.timestamp < day_end],
        key=lambda e: e.timestamp,
    )

    segments = []
    totals: Dict[str, float] = {}
    day_span = now_ts - day_start or 1

    for i, ev in enumerate(day_events):
        seg_start = max(ev.timestamp, day_start)
        seg_end   = (
            day_events[i + 1].timestamp if i + 1 < len(day_events) else now_ts
        )
        seg_end = min(seg_end, now_ts)
        if seg_end <= seg_start:
            continue

        duration_sec = seg_end - seg_start
        totals[ev.activity] = totals.get(ev.activity, 0) + duration_sec

        start_pct = (seg_start - day_start) / day_span * 100
        width_pct = duration_sec / day_span * 100

        def _fmt_hm(sec: float) -> str:
            h = int(sec // 3600); m = int((sec % 3600) // 60)
            return f"{h}h {m:02d}m" if h else f"{m}m"

        def _fmt_t(ts: float) -> str:
            return datetime.fromtimestamp(ts).strftime("%H:%M")

        segments.append({
            "activity":    ev.activity,
            "start_pct":   round(start_pct, 3),
            "width_pct":   round(width_pct, 3),
            "duration_hm": _fmt_hm(duration_sec),
            "start_time":  _fmt_t(seg_start),
            "end_time":    _fmt_t(seg_end),
        })

    totals_hm = {}
    for act, sec in totals.items():
        h = int(sec // 3600); m = int((sec % 3600) // 60)
        totals_hm[act] = f"{h}h {m:02d}m" if h else f"{m}m"

    return JSONResponse({
        "pet_id":   pet_id,
        "segments": segments,
        "totals":   totals_hm,
        "now_pct":  round(now_pct, 3),
    })


@app.get("/api/alerts")
async def api_alerts() -> JSONResponse:
    """JSON list of recent alerts with severity classification."""
    if _alert_manager is None:
        return JSONResponse([])

    try:
        raw_alerts = _alert_manager.recent_alerts(50)
    except Exception:
        return JSONResponse([])

    SEVERITY_MAP = {
        "lethargy":         "warning",
        "unusual_behaviour":"warning",
        "no_pet_detected":  "warning",
        "health_flag":      "critical",
        "info":             "info",
    }

    result = []
    for a in raw_alerts:
        atype = getattr(a.alert_type, "value", str(a.alert_type))
        result.append({
            "type":     atype,
            "severity": SEVERITY_MAP.get(atype, "info"),
            "pet":      a.pet_id,
            "message":  a.message,
            "ts":       a.timestamp,
        })
    return JSONResponse(result)


@app.get("/api/events")
async def api_events(request: Request) -> StreamingResponse:
    """
    Server-Sent Events stream.
    Pushes:
      • 'metrics' every 5 s — current pet states
      • 'timeline' every 30 s — timeline data
      • 'alert'    — when a new alert is queued via broadcast_event()
    """
    queue: asyncio.Queue = asyncio.Queue(maxsize=50)
    with _sse_queues_lock:
        _sse_queues.append(queue)

    async def generator():
        tick = 0
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=5.0)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    # 5-second heartbeat — push current metrics
                    tick += 1
                    metrics = json.dumps({
                        "type": "metrics",
                        "ts":   time.time(),
                        "pets": _pet_states,
                    })
                    yield f"data: {metrics}\n\n"

                    # Every 6 ticks (~30 s) push a timeline refresh signal
                    if tick % 6 == 0:
                        timeline_hint = json.dumps({
                            "type": "timeline_refresh",
                            "ts":   time.time(),
                        })
                        yield f"data: {timeline_hint}\n\n"

        except asyncio.CancelledError:
            pass
        finally:
            with _sse_queues_lock:
                if queue in _sse_queues:
                    _sse_queues.remove(queue)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control":   "no-cache",
            "X-Accel-Buffering": "no",
            "Connection":      "keep-alive",
        },
    )


@app.get("/api/report/today")
async def api_report_today() -> JSONResponse:
    """Generate (or retrieve) today's daily report as JSON."""
    if _report_gen is None:
        return JSONResponse({"error": "Report generator not initialised"}, status_code=503)

    try:
        pet_ids = _event_logger.all_pet_ids() if _event_logger else list(_pet_states.keys())
        if not pet_ids:
            return JSONResponse({"error": "No pet data available"}, status_code=404)

        pet_id  = pet_ids[0]
        path    = _report_gen.generate_daily(pet_id)
        with open(path, encoding="utf-8") as f:
            content = f.read()
        return JSONResponse({
            "pet_id":  pet_id,
            "date":    date.today().isoformat(),
            "path":    path,
            "report":  content,
        })
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


# ---------------------------------------------------------------------------
# Launch helper
# ---------------------------------------------------------------------------

def run_dashboard(host: str = "127.0.0.1", port: int = 8080) -> None:
    """Start uvicorn (blocking — run in a background daemon thread)."""
    import uvicorn
    uvicorn.run(app, host=host, port=port, log_level="warning")
