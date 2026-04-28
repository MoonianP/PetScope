#!/usr/bin/env python3
"""
Generate a polished README screenshot of the PetScope dashboard.

Boots the FastAPI dashboard with seeded demo state (pets + recent events +
a synthetic annotated camera frame), then uses Playwright to capture a PNG.

Run:
    python3 scripts/generate_dashboard_screenshot.py
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np

# ensure project root is importable
sys.path.insert(0, str(Path(__file__).parent.parent))

from data.logger import EventLogger
from ui import dashboard as dash


HOST = "127.0.0.1"
PORT = 8765
SCREENSHOT_PATH = Path("docs/screenshot_dashboard.png")
DEMO_DB = Path("scripts/.demo_dashboard.db")


# ── synthetic camera frame ────────────────────────────────────────────────────

def _build_demo_frame() -> bytes:
    """Render a synthetic 'annotated' camera frame with a pet, bbox, and HUD."""
    h, w = 720, 1280
    img = np.zeros((h, w, 3), dtype=np.uint8)

    # Soft gradient background (dim living-room feel)
    for y in range(h):
        t = y / h
        img[y, :] = (
            int(28 + 12 * t),   # B
            int(34 + 18 * t),   # G
            int(48 + 24 * t),   # R
        )

    # Floor strip
    cv2.rectangle(img, (0, 520), (w, h), (35, 28, 22), -1)
    # Rug
    cv2.ellipse(img, (640, 620), (520, 80), 0, 0, 360, (90, 60, 80), -1)
    cv2.ellipse(img, (640, 620), (440, 60), 0, 0, 360, (110, 75, 95), -1)

    # Window with warm light
    cv2.rectangle(img, (80, 80), (380, 360), (160, 145, 110), -1)
    cv2.rectangle(img, (80, 80), (380, 360), (210, 200, 170), 4)
    cv2.line(img, (230, 80), (230, 360), (200, 190, 160), 3)
    cv2.line(img, (80, 220), (380, 220), (200, 190, 160), 3)

    # Couch
    cv2.rectangle(img, (760, 360), (1240, 560), (75, 60, 95), -1)
    cv2.rectangle(img, (760, 320), (1240, 380), (95, 75, 115), -1)

    # Cat silhouette (simplified) — sitting on the rug
    cat_x, cat_y = 590, 500
    # body
    cv2.ellipse(img, (cat_x, cat_y + 40), (80, 55), 0, 0, 360, (50, 50, 55), -1)
    # head
    cv2.circle(img, (cat_x - 30, cat_y - 20), 45, (55, 55, 60), -1)
    # ears
    cv2.fillPoly(img, [np.array([[cat_x - 60, cat_y - 50], [cat_x - 40, cat_y - 80], [cat_x - 30, cat_y - 50]])], (55, 55, 60))
    cv2.fillPoly(img, [np.array([[cat_x - 20, cat_y - 50], [cat_x - 5, cat_y - 75], [cat_x, cat_y - 50]])], (55, 55, 60))
    # eyes (glowing)
    cv2.circle(img, (cat_x - 45, cat_y - 25), 4, (60, 220, 230), -1)
    cv2.circle(img, (cat_x - 18, cat_y - 25), 4, (60, 220, 230), -1)
    # tail
    cv2.ellipse(img, (cat_x + 70, cat_y + 30), (50, 12), -25, 0, 360, (50, 50, 55), -1)

    # Bounding box around pet (PetScope-green)
    bbox = (cat_x - 90, cat_y - 95, cat_x + 110, cat_y + 110)
    cv2.rectangle(img, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (134, 255, 124), 3)

    # Label background + text
    label = "Mochi  cat  resting  0.94"
    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
    cv2.rectangle(img, (bbox[0], bbox[1] - th - 16), (bbox[0] + tw + 14, bbox[1]), (134, 255, 124), -1)
    cv2.putText(img, label, (bbox[0] + 7, bbox[1] - 8),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (10, 30, 10), 2, cv2.LINE_AA)

    # Timestamp HUD (top-right)
    ts = time.strftime("%Y-%m-%d  %H:%M:%S")
    cv2.putText(img, ts, (w - 320, 40),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 220, 200), 1, cv2.LINE_AA)
    cv2.putText(img, "REC  ●", (w - 110, 70),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (80, 80, 240), 2, cv2.LINE_AA)

    ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return jpg.tobytes()


# ── seed demo state ───────────────────────────────────────────────────────────

def _seed_event_logger() -> EventLogger:
    if DEMO_DB.exists():
        DEMO_DB.unlink()
    DEMO_DB.parent.mkdir(parents=True, exist_ok=True)
    log = EventLogger(db_path=str(DEMO_DB))

    now = time.time()
    # 12 hours of activity blocks for two pets
    pattern = [
        # (hours_ago, activity)
        (12.0, "sleeping"), (11.0, "sleeping"), (10.0, "sleeping"),
        (9.0, "resting"), (8.5, "walking"), (8.0, "eating"),
        (7.5, "playing"), (7.0, "resting"), (6.0, "sleeping"),
        (5.0, "walking"), (4.5, "playing"), (4.0, "playing"),
        (3.5, "eating"), (3.0, "resting"), (2.0, "sleeping"),
        (1.5, "walking"), (1.0, "resting"), (0.5, "resting"),
        (0.1, "resting"),
    ]
    for pet, jitter in (("Mochi", 0.0), ("Pixel", 0.4)):
        for h_ago, act in pattern:
            ts = now - (h_ago + jitter) * 3600
            log.log_event(
                pet_id=pet,
                activity=act,
                confidence=0.85 + 0.13 * ((hash((pet, ts)) & 0xff) / 255.0),
                bbox=(540, 420, 720, 600),
                timestamp=ts,
            )
    return log


def _seed_pet_states() -> dict:
    return {
        "Mochi": {
            "activity":      "resting",
            "score":         0.94,
            "lethargy":      0.18,
            "flags":         [],
            "last_seen_ts":  time.time(),
            "today_minutes": {
                "sleeping": 412, "resting": 168, "walking": 42,
                "eating": 28, "playing": 36,
            },
        },
        "Pixel": {
            "activity":      "playing",
            "score":         0.88,
            "lethargy":      0.09,
            "flags":         [],
            "last_seen_ts":  time.time() - 3,
            "today_minutes": {
                "sleeping": 358, "resting": 152, "walking": 64,
                "eating": 32, "playing": 88,
            },
        },
    }


# ── server thread ─────────────────────────────────────────────────────────────

def _start_dashboard_thread() -> None:
    t = threading.Thread(
        target=dash.run_dashboard,
        kwargs={"host": HOST, "port": PORT},
        daemon=True,
    )
    t.start()
    # poll for readiness
    import socket
    deadline = time.time() + 10
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.connect((HOST, PORT))
                return
            except OSError:
                time.sleep(0.15)
    raise RuntimeError("Dashboard failed to come up on port {PORT}")


# ── playwright capture ────────────────────────────────────────────────────────

async def _capture() -> None:
    from playwright.async_api import async_playwright
    SCREENSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        ctx = await browser.new_context(viewport={"width": 1440, "height": 1100})
        page = await ctx.new_page()
        await page.goto(f"http://{HOST}:{PORT}/", wait_until="domcontentloaded")
        # SSE 'metrics' heartbeat fires every 5s — wait one cycle, then settle
        await asyncio.sleep(6.5)
        await page.screenshot(path=str(SCREENSHOT_PATH), full_page=True)
        await browser.close()
    size_kb = SCREENSHOT_PATH.stat().st_size // 1024
    print(f"  saved → {SCREENSHOT_PATH}  ({size_kb}KB)")


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    print("Seeding demo state…")
    log = _seed_event_logger()
    dash.init_dependencies(event_logger=log)
    dash.set_pet_states(_seed_pet_states())
    dash.set_frame(_build_demo_frame())

    print(f"Starting dashboard on http://{HOST}:{PORT} …")
    _start_dashboard_thread()

    print("Capturing screenshot…")
    asyncio.run(_capture())

    if DEMO_DB.exists():
        DEMO_DB.unlink()
    print("Done.")


if __name__ == "__main__":
    main()
