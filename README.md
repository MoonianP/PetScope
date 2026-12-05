# PetScope

```
  ___     _   ____
 | _ \___| |_/ ___|  __  ___  _ __   ___
 |  _/ -_)  _\__ \ / _|/ _ \| '_ \ / -_)
 |_| \___|\__|___/ \__|\___/| .__/ \___|
                             |_|
  🐾  Privacy-first local pet monitoring  v1.0
```

**PetScope is a privacy-first, local-only pet monitoring tool that uses your webcam and AI to track your pet's activity, detect health anomalies, and build a daily wellness picture — without sending a single byte to the cloud.**

---

## 🐾 Companion — meet your pet on screen _(new)_

Upload a photo of your cat or dog and PetScope draws a **personalised animated companion** that looks like them and comes to life: it walks, sits, sleeps, and sprouts hearts when you pet it. It's the fun on-ramp to PetScope — the delight that gets you uploading, so later versions can add honest, vet-triage-framed health insight on the same photos.

<p align="center">
  <img src="docs/img/companion-cat.jpg" alt="PetScope Companion — an animated cat built from an uploaded photo" width="48%" />
  &nbsp;
  <img src="docs/img/companion-dog.jpg" alt="PetScope Companion — an animated dog built from an uploaded photo" width="48%" />
</p>

Runs locally in **fun mode** (nothing leaves your machine — the pet is built from on-device colour analysis); set `ANTHROPIC_API_KEY` for a closer **cloud likeness**. Start it with:

```bash
python run_companion.py        # http://127.0.0.1:8082
```

### 🏡 Your pet's village

From the pet screen, hit **Visit your pet's village** — a handcrafted **papercraft pop-up diorama** (built with three.js): a round lane on a printed green where cottages rise one by one and your pet walks the loop, seen from a relative top view. The paper pet takes your real pet's **coat colour and species** straight from its profile.

<p align="center">
  <img src="docs/img/village-cat.jpg" alt="PetScope village — a papercraft pop-up diorama with a cat walking a round lane past cottages" width="48%" />
  &nbsp;
  <img src="docs/img/village-dog.jpg" alt="PetScope village — the same village with a dog walking the lane" width="48%" />
</p>

See [PROJECT_STATUS.md](PROJECT_STATUS.md) for the full direction and roadmap.

---

## ✨ Features

### 🎯 Real-Time Detection & Tracking
- **YOLOv8n** detects cats and dogs at 15+ FPS on CPU — no GPU needed
- **Centroid tracker** maintains persistent identity per pet across frames
- Supports local webcam (USB, built-in) and **RTSP IP camera streams**
- Name your pets in `config.yaml` — PetScope tracks them individually

### 🐾 5-State Activity Classification
Classifies each pet into one of five states in real time, using bounding-box geometry and motion history — no extra model download needed:

| State | Indicator | Research basis |
|-------|-----------|---------------|
| 💤 Sleeping | Very low motion, horizontal bbox, sustained | Hussain & Ali 2023 — 1D-CNN for cat activity with 98.9% accuracy identifies resting as primary state |
| 🐾 Grooming | Small repetitive motion, single location | Animal Behavior Analysis survey (arXiv:2405.14002) — grooming distinct from idle by motion signature |
| ⚡ Playing | High centroid delta across frames | Eerdekens et al. — CNN on tri-axial accelerometers distinguishes high-motion behaviors |
| 🍽️ Eating | Near floor level, low motion | Red Fox posture study (PMC8833490) — vertical position distinguishes feeding from rest |
| 😐 Idle | Low motion, upright | Baseline state from Kim et al. 2024 multifaceted health model |

### 🦴 Pose Keypoints
- Uses **YOLOv8-pose** when available; falls back to geometric estimation
- 17-keypoint quadruped skeleton inspired by **SuperAnimal** (Nature Communications 2024)
- Body-axis angle computation for orientation-aware activity detection

### 💊 Health Monitoring
- **Lethargy Index** — rolling 2-hour ratio of inactive vs active time; flags at >80%
- **Unusual Behaviour Detector** — z-score comparison vs 7-day baseline; alerts if current day deviates significantly (Kim et al. 2024 — 87.5% alignment with vet diagnoses in real-world 9-month study)
- **Activity Score (0–100)** — daily wellness metric; calibrated so a typical indoor cat sleeping 16h/day scores ~60

### 📊 Live Dashboard
- **FastAPI + Jinja2** web dashboard at `http://127.0.0.1:8080`
- Live MJPEG camera feed with bounding-box overlay
- Real-time activity badge per pet (colour coded)
- Horizontal **today's timeline** bar chart
- Health flag alerts rendered inline
- **Bound to 127.0.0.1 only** — never exposed to your network

### 📅 Daily Reports
Automatically generated markdown reports:
```
Luna — Sunday 27 Apr 2025
  Total sleep:         13h 22m
  Activity score:      68/100
  Most active period:  17:30–18:30
  Health flags:        None
```

### 🔔 Smart Alerts
- Lethargy alert (>80% inactive for 4h)
- Unusual behaviour vs 7-day baseline
- No-pet-detected alert (configurable threshold)
- **macOS desktop notifications** via `osascript`
- Cooldown system prevents notification fatigue

### 🗄️ Local SQLite Logging
- All events stored in `petscope.db` — no cloud, no subscription
- Only activity *transitions* logged (not every frame) → compact database
- Months of history in under 10 MB

---

## 🚀 Quick Start

```bash
# 1. Clone and enter
git clone https://github.com/you/petscope && cd PetScope

# 2. Install dependencies (a virtualenv is recommended)
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 3. Configure and run
cp config.yaml.example config.yaml   # edit pet names, camera index
python petscope.py
```

Open your browser at **http://127.0.0.1:8081** 🎉

> **Intel Mac?** Use Python 3.11 or 3.12 — PyTorch has no Intel-macOS build for
> Python 3.13+. See the note at the top of `requirements.txt`.

---

## ⚙️ Configuration

Edit `config.yaml`:

```yaml
camera: 0          # webcam index (0 = built-in) or rtsp://user:pass@ip/stream
pets:
  - name: Luna
    species: cat
  - name: Biscuit
    species: dog

alerts:
  lethargy_threshold: 0.80    # flag if >80% inactive over 2h
  inactive_alert_hours: 4     # alert if no pet seen for N hours

dashboard:
  port: 8080
  host: "127.0.0.1"           # NEVER change to 0.0.0.0

model:
  detector: "yolov8n.pt"      # swap to yolov8s.pt for better accuracy
  confidence: 0.45
```

---

## 🧪 Running Tests

```bash
python -m pytest tests/ -v
```

---

## 🗂️ Project Structure

```
PetScope/
├── petscope.py          # Main entry point & pipeline orchestrator
├── config.yaml          # Camera, pet names, alert thresholds
├── requirements.txt
├── core/
│   ├── detector.py      # YOLOv8 detection (cats & dogs, 15+ FPS)
│   ├── activity.py      # 5-state activity classifier (bbox + motion)
│   ├── pose.py          # Pose keypoint extraction (SuperAnimal-inspired)
│   ├── tracker.py       # Centroid multi-pet tracker
│   └── health.py        # Lethargy index, anomaly detection, activity score
├── ui/
│   ├── dashboard.py     # FastAPI live dashboard (127.0.0.1:8080)
│   ├── timeline.py      # HTML horizontal activity timeline chart
│   └── alerts.py        # Alert dispatcher (console + macOS notifications)
├── data/
│   ├── logger.py        # SQLite event logger (transitions only)
│   └── reports.py       # Daily/weekly markdown report generator
└── tests/
    ├── test_detector.py
    └── test_activity.py
```

---

## 📸 Screenshot

Live dashboard with multi-pet tracking, activity timeline, lethargy index, and MJPEG live feed:

![PetScope dashboard — live feed, activity timeline, and lethargy index](https://files.catbox.moe/xpw3m2.png)

![PetScope activity metrics — score cards and alerts log](https://files.catbox.moe/jsf4tx.png)

Generate your own screenshot from seeded demo data:

```bash
python3 scripts/generate_dashboard_screenshot.py
```

---

## 🔬 Research Citations

PetScope's features are grounded in peer-reviewed research:

1. **Hussain & Ali, 2023** — *A Deep Learning Approach for Detecting and Classifying Cat Activity* — 1D-CNN on accelerometer/gyroscope/magnetometer achieving 98.9% accuracy for cat activity detection. Validates the 5-state activity taxonomy used in PetScope.

2. **Animal Behavior Analysis Methods Using Deep Learning: A Survey** — arXiv:2405.14002 (2024) — comprehensive review establishing YOLO-family models as best-in-class for real-time animal detection and the superiority of multi-modal approaches.

3. **catAction: Deep Learning for Enhancing Emotional Cat–Human Interactions** — Hong & Shimtoku, ACM ACI 2024 — YOLOv5 + MobileNetV2 for cat posture classification. PetScope's activity heuristics draw on this posture → behaviour mapping.

4. **SuperAnimal Pretrained Pose Estimation Models for Behavioral Analysis** — Ye et al., *Nature Communications* 15:5165 (2024) — foundation model for 45+ species pose estimation; PetScope's 17-keypoint skeleton definition is inspired by this work.

5. **Kim et al., 2024** — *Development of a Dog Health Score Using an AI Disease Prediction Algorithm* — PMC10812422 — 87.5% alignment with vet diagnoses over 9 months; validates PetScope's longitudinal health scoring approach.

6. **A System for Monitoring Animals Based on Behavioral Information** — PMC11154535 (2024) — mask R-CNN + anomaly detection for cage animals; blueprint for PetScope's unusual behaviour alert system.

7. **Computer Vision for Detection of Body Posture and Behaviour of Red Foxes** — PMC8833490 (2022) — bounding-box aspect ratio and vertical position for posture classification (sitting/lying/standing). Directly applied in PetScope's activity classifier.

8. **APTv2: Benchmarking Animal Pose Estimation and Tracking** — arXiv:2312.15612 (2023) — large-scale animal pose tracking benchmark motivating PetScope's centroid tracker with pose integration.

---

## 🔒 Privacy Statement

> **All processing is local. No data leaves your machine.**

PetScope stores all video processing, activity logs, and health data on your computer in `petscope.db`. The dashboard binds exclusively to `127.0.0.1` and is never reachable from outside your machine. No cloud account, no subscription, no telemetry.

---

## 🆚 How PetScope differs from Furbo / Petcube

| Feature | Furbo / Petcube | PetScope |
|---------|----------------|---------|
| Processing | Cloud | **100% local** |
| Subscription | $7–15/month | **Free** |
| Activity classification | Basic motion | **5-state + health scoring** |
| Health anomaly detection | ❌ | **✅ z-score vs 7-day baseline** |
| Pose keypoints | ❌ | **✅ 17 anatomical points** |
| Data ownership | Vendor's servers | **Your machine only** |
| Multi-pet tracking | Limited | **Unlimited, named** |
| Custom alerts | Basic | **Fully configurable** |

---

## 🤝 Contributing

PRs welcome! Particularly interested in:
- YOLOv8-pose integration for real keypoints
- Grooming bout counting (repetitive motion frequency analysis)
- Vocalization detection via microphone
- Integration with smart home (Home Assistant, Matter)

---

## 📄 License

MIT License — see [LICENSE](LICENSE)

---

*PetScope — because your pets deserve more than a basic motion sensor.*
