"""
test_dashboard_endpoints.py — FastAPI dashboard endpoint tests (no camera required).
"""
import asyncio
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from ui.dashboard import app
    with TestClient(app) as c:
        yield c


# ── HTML dashboard ────────────────────────────────────────────────────────────

def test_root_returns_html(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "PetScope" in r.text


def test_root_html_served_from_template_file(client):
    """Dashboard HTML should be loaded from the template file, not an inline string."""
    from ui.dashboard import _TEMPLATE_PATH
    assert _TEMPLATE_PATH.exists(), f"Template file missing: {_TEMPLATE_PATH}"
    r = client.get("/")
    assert r.status_code == 200
    # Spot-check that the JS boot function is present in the served HTML
    assert "connectSSE" in r.text


# ── /api/status ───────────────────────────────────────────────────────────────

def test_api_status_returns_pets_and_ts(client):
    r = client.get("/api/status")
    assert r.status_code == 200
    data = r.json()
    assert "pets" in data
    assert "ts" in data
    assert isinstance(data["ts"], float)


def test_api_status_pets_initially_empty(client):
    r = client.get("/api/status")
    data = r.json()
    assert data["pets"] == {}


# ── /api/timeline ─────────────────────────────────────────────────────────────

def test_api_timeline_no_logger(client):
    r = client.get("/api/timeline")
    assert r.status_code == 200
    data = r.json()
    assert "segments" in data
    assert isinstance(data["segments"], list)


# ── /api/alerts ───────────────────────────────────────────────────────────────

def test_api_alerts_no_manager(client):
    r = client.get("/api/alerts")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)


# ── /api/report/today ─────────────────────────────────────────────────────────

def test_api_report_today_503_when_no_generator(client):
    r = client.get("/api/report/today")
    assert r.status_code == 503


# ── Pet state injection ───────────────────────────────────────────────────────

def test_api_status_reflects_set_pet_states(client):
    from ui.dashboard import set_pet_states
    states = {"Luna": {"activity": "sleeping", "score": 30, "lethargy": 0.9, "flags": []}}
    set_pet_states(states)
    r = client.get("/api/status")
    data = r.json()
    assert "Luna" in data["pets"]
    assert data["pets"]["Luna"]["activity"] == "sleeping"
    # Reset
    set_pet_states({})


# ── SSE broadcast helper ──────────────────────────────────────────────────────

def test_broadcast_event_noop_without_loop():
    """broadcast_event with no SSE loop should not raise."""
    from ui import dashboard
    original_loop = dashboard._sse_loop
    dashboard._sse_loop = None
    try:
        dashboard.broadcast_event("test", {"foo": "bar"})  # should not raise
    finally:
        dashboard._sse_loop = original_loop


def test_broadcast_event_drops_on_full_queue():
    """Full queues should be skipped rather than blocking."""
    import asyncio
    from ui import dashboard

    loop = asyncio.new_event_loop()
    original_loop = dashboard._sse_loop
    dashboard._sse_loop = loop

    q = asyncio.Queue(maxsize=1)
    # Fill the queue so it's full
    q.put_nowait("existing")

    with dashboard._sse_queues_lock:
        dashboard._sse_queues.append(q)

    try:
        # This should not raise even though the queue is full
        dashboard.broadcast_event("test", {"data": "x"})
        loop.run_until_complete(asyncio.sleep(0))  # flush call_soon callbacks
        # Queue should still have exactly 1 item (the original)
        assert q.qsize() == 1
    finally:
        with dashboard._sse_queues_lock:
            dashboard._sse_queues.remove(q)
        dashboard._sse_loop = original_loop
        loop.close()


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
