# PetScope — Project Status

_Last updated: 2026-12-05_

This is the working record of where PetScope is and why. It captures the
product direction, the decisions behind it, what is built and verified, and
what comes next. Read this first when picking the project back up.

---

## 1. What PetScope is becoming

PetScope started as a **privacy-first, local pet health monitor** (always-on
webcam + AI watching your pet). That original app still exists (see §6). But
the direction we are now building toward is bigger:

> **Upload a photo or video of your pet → PetScope gives you a delightful
> animated companion that looks like your real pet → that loop gets people
> uploading, and the uploads power genuine health insight (skin, weight,
> behaviour) framed as "worth a vet look".**

The animated companion is the **hook** (fun, shareable, zero-friction). The
health analysis is the **payoff** (useful, helpful). Cats and dogs only, for
now.

**Primary audience:** everyday pet owners (non-technical, phone + pet), with
secondary value for self-hosters/techies and vets.

---

## 2. Key decisions made (and why)

These were deliberate forks. Revisit them consciously if the direction changes.

| Decision | Choice | Why |
|---|---|---|
| **Input mode** | Upload a photo/clip (not just live cam) | Near-zero friction; anyone with a phone can try it; shareable. Live cam stays as power-user depth later. |
| **Cloud vs on-device** | **Allow cloud AI** (with consent + a local fun-mode fallback) | Cloud gives much better likeness + health analysis. The privacy promise changes accordingly (see below). |
| **Avatar approach** | Cloud AI extracts **traits** (breed, coat, markings) → drives a **sprite/animated renderer**. A generated image would only be a static portrait. | A living desktop pet must be animatable; a flat generated image can't walk/sit/sleep. Reuses the Cat-Pet engine lineage. |
| **Health framing** | **Triage, not diagnosis** — always "this looks unusual, consider a vet", never "your pet has X" | Accuracy + liability. False all-clears and false alarms both cause real harm. This is non-negotiable for V2. |
| **Privacy positioning** | The old "nothing leaves your device" promise is **retired** once cloud is on. New promise: photos analysed in the cloud **only with consent**, stored locally, never used for health claims without saying so. A **local-only fun mode** remains. | Honesty. Can't claim local-only while sending photos to a cloud model. |
| **Species scope** | Cat and dog only (for now) | Keep the renderer and any future health models tractable. |

---

## 3. Current state — Companion V1 (built & verified)

**Status: working in local fun mode.** Cloud likeness is coded but not yet
proven end-to-end (no API key was set during the build).

### What works (verified in-browser)
- Upload a cat or dog photo (drag-drop or click), with type/size validation
  (JPEG/PNG/WebP/GIF, ≤10 MB).
- Trait extraction → a 2D pet drawn from the real **coat colour, secondary
  markings, eye colour, pattern, and build**.
- The pet is **alive**: idle breathing + blinking, **walks** across the stage,
  **sits**, **sleeps** (with Zzz), changes state on its own, and shows floating
  💛 + a chirp when **petted** (click or the Pet button).
- Name your pet (persists), a **gallery** of past pets, consent + mode
  messaging, and a cloud/local **mode badge**.
- Both **cat** (ears, whiskers, tail-up) and **dog** (floppy ears, dog tail)
  render distinctly.

### Verified caveats (honest)
- **Cloud likeness is unproven end-to-end.** With no `ANTHROPIC_API_KEY`, only
  local fun mode (on-device dominant-colour analysis) was tested. The cloud
  path imports cleanly and is wired correctly, but no real API call has been
  run through it yet.
- **The pet is a stylized likeness, not a portrait.** Fun mode gives the right
  colours and a cute cat/dog of roughly the right type; it does not capture a
  specific pet's face. (This is by design.)
- **No health analysis in V1** — intentional. V1 is pure delight; health is V2.

### Companion V1.1 — the pet's village (papercraft) _(built & verified in-browser)_

A second, richer way to see your pet: a **handcrafted papercraft pop-up diorama**
(three.js), reached from a **"Visit your pet's village"** button on the pet
screen. Built with the installed `papercraft` skill.

- A **round lane** on a printed green; **cottages rise one by one** on their
  hinges; **trees, pines, bushes, rocks, mushrooms, barrels, benches, a
  signpost, flower beds** and door scenes fill it out; butterflies, birds,
  cloud shadows and chimney smoke keep it alive.
- Your **pet walks the loop forever**, seen from a **relative top view**.
- The paper pet carries the **real pet's coat colour and species** — the
  companion passes `primary_color` + `species` from the stored profile into the
  village URL, so the paper pet matches the animated one.
- **Cat** = the shipped critter art; **dog** = a hand-drawn dog (the kit ships a
  cat and a fox but no dog). Both are **slotted crosses** (two printed cards at
  90°) so the pet keeps volume from every angle as it circles.
- Blur is deliberately low (`maxBlur: 4`, wide focus band) so the whole village
  reads crisply.

**Verified:** cat (`#e67828`) and dog (`#8c5a3c`) both render and walk the
village, launched from the companion button and served by the companion app.

**Honest caveats:**
- The village pet uses **coat + species only** — it does **not** yet reflect
  `pattern` / `secondary_color` (a tuxedo or pointed cat shows as a plain-coat
  tabby/dog). Carrying markings through is the next polish.
- The slotted-cross pet shows a faint vertical "slot" line when close and
  dead-centre (normal for papercraft crosses; barely visible at top-view
  distance).
- It's a **stylised** pet walking (the critter art is a seated pose with a
  trot-bob), not a leg-by-leg articulated walk.

---

## 4. How to run

```bash
cd /Users/pacosiu/Desktop/AI/PetScope
source .venv/bin/activate
python run_companion.py            # http://127.0.0.1:8082
```

**Enable cloud likeness** (optional — otherwise it runs in local fun mode):

```bash
export ANTHROPIC_API_KEY=...                       # or: ant auth login
export PETSCOPE_COMPANION_MODEL=claude-sonnet-5-5  # optional, cheaper than the default
python run_companion.py
```

Default likeness model is `claude-opus-5-5`. Override with
`PETSCOPE_COMPANION_MODEL`. Pet data is stored under `companion_data/`
(gitignored).

### Environment setup note (important for this machine)
This is an **Intel Mac (x86_64)**. PyTorch ships no Intel-macOS wheel after
2.2.2, and 2.2.2 has no Python 3.13 build — so the venv uses **Python 3.11 +
torch 2.2.2**, and `numpy` is pinned `<2` for ABI compatibility. See the note
at the top of `requirements.txt`. (The original `requirements.txt` would not
install on this machine; that was fixed.)

---

## 5. Architecture (Companion)

Standalone FastAPI app, decoupled from the live-monitoring pipeline so it runs
with no webcam.

```
PetScope/
├── run_companion.py            — entry point (uvicorn launcher)
├── companion/
│   ├── app.py                  — FastAPI routes (upload, pet, image, gallery, status)
│   ├── likeness.py             — trait extraction: cloud (Claude vision) + local fallback
│   ├── models.py               — PetProfile (the render contract) + validation
│   ├── storage.py              — file-based persistence (companion_data/<id>/)
│   ├── templates/companion.html — upload UI + "Visit your pet's village" button
│   └── static/
│       ├── companion.css
│       ├── companion.js        — upload flow + procedural animated pet renderer
│       └── village/            — papercraft pop-up village (three.js diorama)
│           ├── index.html      — standalone page (?species=&coat=), served at /static/village/index.html
│           ├── scene.js        — the village world + the walking paper pet (cat/dog)
│           ├── harness.js      — papercraft harness (vendored from the skill)
│           └── pc/{lib,examples}/ — papercraft kit, vendored
└── companion_data/             — uploaded photos + profiles (gitignored)
```

The village link uses the explicit `index.html` path because FastAPI
`StaticFiles` does not auto-serve a directory index.

**Key routes:** `GET /`, `GET /api/status`, `POST /api/pet/upload`,
`GET /api/pet/{id}`, `POST /api/pet/{id}/name`, `GET /api/pet/{id}/image`,
`GET /api/pets`.

**Likeness backends** (chosen automatically in `likeness.extract_traits`):
- **cloud** — `ANTHROPIC_API_KEY` set AND `anthropic` importable → a multimodal
  Claude model returns structured traits as JSON. Model output is treated as
  **data** and validated against the renderer's vocabulary
  (`PetProfile.normalised()`); never executed.
- **local** — otherwise → OpenCV k-means dominant-colour extraction on-device.
  On any cloud failure it degrades to local and records an honest note.

**Renderer** (`companion.js`): a `Pet` class with a state machine
(idle/walk/sit/sleep) + `requestAnimationFrame` loop, drawing cats and dogs on
a 2D canvas parameterized by the profile. Behaviour model follows Cat-Pet; the
renderer is new (supports both species, trait-driven colours).

---

## 6. The original PetScope (live monitor) — still present

The pre-existing app (`petscope.py`, `core/`, `ui/`, `data/`) is unchanged in
behaviour and still works:
- `python petscope.py --dashboard-only` → live dashboard at `:8081`, no webcam.
- `python -m pytest -q` → **56/56 passing**.
- Core logic (activity classification, lethargy/anomaly health signals) is real
  and tested.

**Open risk carried over:** the live monitor's activity classifier is an
unvalidated geometric heuristic, while the README cites research-paper accuracy
figures (98.9%) that come from a different method (accelerometer CNNs). Before
any health claims ship, this needs (a) the claims reworded to match the method,
and (b) validation against real footage. This is the same honesty bar as the
companion's V2.

### Fixes already applied this stage
- `requirements.txt`: pinned `numpy<2` + capped torch/torchvision for Intel-Mac
  compatibility; documented the platform constraint; added companion deps
  (`python-multipart`, optional `anthropic`).
- `ui/templates/dashboard.html`: fixed a `handleFeedLoad is not defined`
  console error (inline handlers fired before the script defined them; now
  bound from JS).
- README: venv step, corrected dashboard port (8081), Intel-Mac note.

---

## 7. Roadmap

- [x] **V1 — Delight.** Upload → personalized animated companion. Zero health
      claims. _(Done, local fun mode verified.)_
- [x] **V1.1 — The village.** Papercraft pop-up diorama with the pet walking a
      round lane, linked from the companion and fed the real coat colour.
      _(Done, verified in-browser.)_
- [ ] **Carry markings into the village.** Pass `pattern` / `secondary_color`
      so tuxedo / pointed / tabby pets match in the village too.
- [ ] **Prove cloud likeness.** Set an API key, run a real photo through the
      cloud path, confirm trait quality.
- [ ] **V2 — Honest health triage** on the same uploads: Body Condition Score /
      weight **trend** from consistent-angle photos, a "skin/coat — worth a vet
      look" flag, and behavioural activity if video is uploaded. All framed as
      triage, never diagnosis.
- [ ] **V3 — Close the loop.** The companion's mood/behaviour mirrors the real
      analysis ("Luna seemed low-energy this week") → nudges the next upload.
- [ ] **Distribution** for real adoption: Docker image, then a Home Assistant
      add-on (the self-hoster on-ramp).

---

## 8. Open questions / to decide
- Which cloud model to standardize on for cost vs quality (opus vs sonnet vs
  haiku) once cloud likeness is proven.
- How health results are presented so they read as triage, not verdicts.
- Whether to merge the companion into the main dashboard app or keep it
  standalone.
- Whether the village should become the **main** pet screen (vs. the current
  canvas pet + a link to it).
- Whether the dog should stay a hand-drawn stand-in or get a richer model, and
  whether to add more species/breeds to the paper pet.

---

## 9. Status at a glance
- **Companion V1:** working (local fun mode); cloud likeness coded, untested.
- **Village (V1.1):** working; linked from the companion, carries the real coat
  colour; markings not yet carried through.
- **Live monitor:** working; 56/56 tests pass.
- **Git:** committed and pushed to `MoonianP/PetScope` `master` (companion,
  village, companion→village wiring, and README screenshots).
