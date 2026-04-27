"""Integration tests - no camera required"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def test_activity_classifier():
    from core.activity import ActivityClassifier, Activity
    clf = ActivityClassifier()
    # ActivityClassifier.update(pet_id, bbox, timestamp) → Activity
    result = clf.update(pet_id="p1", bbox=(100, 400, 300, 440), timestamp=0.0)
    assert isinstance(result, Activity), f"Expected Activity, got {type(result)}"
    assert result.value in ["sleeping", "idle", "grooming", "playing", "eating"]
    print(f"  classify returned: {result.value}")

def test_tracker():
    from core.tracker import CentroidTracker
    from core.detector import Detection
    t = CentroidTracker()

    # Build Detection objects (the tracker expects a list of Detection)
    d1 = Detection(bbox=(100, 100, 200, 200), confidence=0.9, label="cat",
                   class_id=0, frame_idx=0, timestamp=0.0)
    d2 = Detection(bbox=(300, 300, 400, 400), confidence=0.85, label="cat",
                   class_id=0, frame_idx=0, timestamp=0.0)
    tracks = t.update([d1, d2])
    assert len(tracks) == 2, f"Expected 2 tracks, got {len(tracks)}"

    # Second frame — slightly moved bboxes
    d1b = Detection(bbox=(105, 105, 205, 205), confidence=0.9, label="cat",
                    class_id=0, frame_idx=1, timestamp=0.1)
    d2b = Detection(bbox=(305, 305, 405, 405), confidence=0.85, label="cat",
                    class_id=0, frame_idx=1, timestamp=0.1)
    tracks2 = t.update([d1b, d2b])
    assert len(tracks2) == 2, f"Expected 2 tracks on frame 2, got {len(tracks2)}"
    ids = [tr.track_id for tr in tracks2]
    print(f"  tracker IDs: {ids}")

def test_health_monitor():
    from core.health import HealthMonitor
    from core.activity import Activity
    h = HealthMonitor()

    # Feed lots of sleeping/idle transitions so lethargy is high
    for i in range(50):
        h.record_transition("pet1", Activity.SLEEPING, Activity.IDLE,    float(i * 60))
        h.record_transition("pet1", Activity.IDLE,     Activity.SLEEPING, float(i * 60 + 30))

    signals = h.compute("pet1")
    score    = signals.activity_score
    lethargy = signals.lethargy_index
    assert 0 <= score    <= 100, f"score out of range: {score}"
    assert 0.0 <= lethargy <= 1.0, f"lethargy out of range: {lethargy}"
    print(f"  score={score}, lethargy={lethargy:.2f}")

def test_logger():
    from data.logger import EventLogger
    logger = EventLogger(db_path=":memory:")
    logger.log_activity("pet1", "playing",  0.95, (100, 100, 200, 200))
    logger.log_activity("pet1", "sleeping", 0.90, (100, 100, 200, 200))
    events = logger.get_today_events("pet1")
    assert len(events) >= 1, f"Expected >= 1 event, got {len(events)}"
    print(f"  logged {len(events)} events")

def test_report_generator():
    from data.reports import ReportGenerator
    from data.logger import EventLogger
    log = EventLogger(db_path=":memory:")
    for act in ["playing", "sleeping", "grooming", "eating", "idle"]:
        log.log_activity("pet1", act, 0.9, (100, 100, 200, 200))
    rg     = ReportGenerator(log)
    report = rg.generate_daily_report("pet1", "Luna")
    assert "Luna" in report,   "Pet name not found in report"
    assert len(report) > 100,  f"Report too short: {len(report)} chars"
    print(f"  report length: {len(report)} chars")

def test_timeline():
    from ui.timeline import TimelineGenerator
    tg  = TimelineGenerator()
    svg = tg.generate_svg([
        {"activity": "sleeping", "start": 0,    "end": 3600, "pet_id": "p1"},
        {"activity": "playing",  "start": 3600, "end": 5400, "pet_id": "p1"},
    ])
    assert "<svg" in svg, "SVG tag not found in output"
    assert "sleeping" in svg.lower() or "#818cf8" in svg, \
        "Sleeping colour/label not in SVG"
    print(f"  SVG length: {len(svg)} chars")


if __name__ == "__main__":
    tests = [
        test_activity_classifier,
        test_tracker,
        test_health_monitor,
        test_logger,
        test_report_generator,
        test_timeline,
    ]
    passed = 0
    for t in tests:
        try:
            t()
            print(f"✅ {t.__name__}")
            passed += 1
        except Exception as e:
            import traceback
            print(f"❌ {t.__name__}: {e}")
            traceback.print_exc()
    print(f"\n{passed}/{len(tests)} passed")
