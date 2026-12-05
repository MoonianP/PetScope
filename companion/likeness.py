"""
likeness.py — turn an uploaded pet photo into a PetProfile.

Two backends, chosen automatically:

  extract_traits(image_bytes, media_type, species_hint)
    ├─ cloud  : ANTHROPIC_API_KEY set AND the `anthropic` SDK importable
    │           → a multimodal Claude model returns structured traits.
    └─ local  : otherwise → on-device dominant-colour extraction ("fun mode").

The cloud path NEVER silently swallows a failure into something that looks
like a confident result: on any error it falls back to local and records an
honest note on the profile, so the UI can say what happened. (PetScope house
rule: failures are findings — surface them.)

Model: defaults to claude-opus-5-5 (override with PETSCOPE_COMPANION_MODEL,
e.g. claude-sonnet-5-5 or claude-haiku-5-5 to cut cost). Model output is
treated as data and validated against the renderer's vocabulary in
PetProfile.normalised() — we never execute it.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from typing import Optional, Tuple

import numpy as np

from .models import PetProfile, SPECIES, PATTERNS, BUILDS

logger = logging.getLogger("petscope.companion.likeness")

DEFAULT_MODEL = os.environ.get("PETSCOPE_COMPANION_MODEL", "claude-opus-5-5")


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def cloud_available() -> bool:
    """True if a cloud likeness call could be attempted right now."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
        return True
    except ImportError:
        return False


def extract_traits(
    image_bytes: bytes,
    media_type: str,
    species_hint: Optional[str] = None,
) -> PetProfile:
    """Return a normalised PetProfile for the uploaded image."""
    if cloud_available():
        try:
            return _extract_cloud(image_bytes, media_type, species_hint).normalised()
        except Exception as exc:  # noqa: BLE001 — any failure degrades to local
            logger.warning("Cloud likeness failed (%s); falling back to fun mode.", exc)
            prof = _extract_local(image_bytes, species_hint).normalised()
            prof.notes = (
                "Cloud likeness was unavailable, so this pet was built from "
                "on-device colour analysis only (fun mode). Breed and markings "
                "are approximate."
            )
            return prof
    return _extract_local(image_bytes, species_hint).normalised()


# ---------------------------------------------------------------------------
# Cloud backend — multimodal Claude
# ---------------------------------------------------------------------------

_SYSTEM = (
    "You are a pet-appearance describer for a cartoon avatar generator. "
    "You look at one photo of a cat or dog and report ONLY its visual "
    "appearance as JSON, so a simple 2D renderer can draw a cute likeness. "
    "You are NOT a vet: say nothing about health, weight, age or emotion."
)

_INSTRUCTION = f"""Look at the pet in this photo and return a single JSON object, nothing else.

Use EXACTLY these keys and only values from the allowed lists:

{{
  "species": one of {list(SPECIES)},
  "breed": short best-guess breed name, or "unknown",
  "primary_color": main coat colour as #rrggbb hex,
  "secondary_color": second coat colour as #rrggbb hex, or null if the coat is one colour,
  "eye_color": eye colour as #rrggbb hex,
  "pattern": one of {list(PATTERNS)},
  "build": one of {list(BUILDS)}
}}

Pattern guide: solid=one colour; bicolor=two clear areas; tabby=stripes;
tuxedo=dark body with white chest/paws; pointed=pale body with dark
ears/face/legs/tail; spotted=spots/dapple; patched=irregular patches (calico/piebald).

If you are unsure of the species, pick the more likely of cat or dog.
Return only the JSON object."""


def _extract_cloud(
    image_bytes: bytes,
    media_type: str,
    species_hint: Optional[str],
) -> PetProfile:
    import anthropic

    client = anthropic.Anthropic()
    b64 = base64.standard_b64encode(image_bytes).decode("utf-8")

    hint = ""
    if species_hint in SPECIES:
        hint = f"\n\nThe uploader says this is a {species_hint}."

    resp = client.messages.create(
        model=DEFAULT_MODEL,
        max_tokens=1024,
        output_config={"effort": "low"},   # simple extraction — keep it cheap/fast
        system=_SYSTEM,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": media_type,
                        "data": b64,
                    },
                },
                {"type": "text", "text": _INSTRUCTION + hint},
            ],
        }],
    )

    if resp.stop_reason == "refusal":
        raise RuntimeError("model declined to describe the image")

    text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
    data = _parse_json_object(text)
    data["source"] = "cloud"
    if species_hint in SPECIES:
        # Trust the human's own call on their pet's species over the model's.
        data["species"] = species_hint
    return PetProfile.from_dict(data)


def _parse_json_object(text: str) -> dict:
    """Pull the first JSON object out of a model reply, tolerating code fences."""
    s = text.strip()
    if s.startswith("```"):
        s = s.split("```", 2)[1] if "```" in s[3:] else s.strip("`")
        if s.lstrip().startswith("json"):
            s = s.lstrip()[4:]
    start, end = s.find("{"), s.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError(f"no JSON object in model reply: {text[:120]!r}")
    return json.loads(s[start:end + 1])


# ---------------------------------------------------------------------------
# Local backend — on-device dominant colour ("fun mode")
# ---------------------------------------------------------------------------

def _extract_local(image_bytes: bytes, species_hint: Optional[str]) -> PetProfile:
    species = species_hint if species_hint in SPECIES else "cat"
    primary, secondary = _dominant_colors(image_bytes)

    # Heuristic pattern: two clearly distinct colours → bicolor, else solid.
    pattern = "bicolor" if secondary and _color_distance(primary, secondary) > 90 else "solid"

    eye = "#8bba5a" if species == "cat" else "#6b4a2b"
    return PetProfile(
        species=species,
        breed="unknown",
        primary_color=primary,
        secondary_color=secondary if pattern != "solid" else None,
        eye_color=eye,
        pattern=pattern,
        build="medium",
        source="local",
        notes=(
            "Fun mode: built from on-device colour analysis only — nothing was "
            "sent to the cloud. Breed and markings are approximate. Add an API "
            "key for a closer likeness."
        ),
    )


def _dominant_colors(image_bytes: bytes) -> Tuple[str, Optional[str]]:
    """Two dominant coat colours from the centre of the image, via k-means.

    Falls back to a neutral tan if OpenCV can't decode the bytes — fun mode
    should degrade to *something drawable*, never crash the upload.
    """
    try:
        import cv2
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)  # BGR
        if img is None:
            raise ValueError("cv2 could not decode image")

        h, w = img.shape[:2]
        # Centre crop (the pet is usually middle-ish), then downsample for speed.
        y0, y1 = int(h * 0.2), int(h * 0.8)
        x0, x1 = int(w * 0.2), int(w * 0.8)
        crop = img[y0:y1, x0:x1]
        crop = cv2.resize(crop, (64, 64), interpolation=cv2.INTER_AREA)

        pixels = crop.reshape(-1, 3).astype(np.float32)
        k = 3
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
        _compact, labels, centers = cv2.kmeans(
            pixels, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS
        )
        counts = np.bincount(labels.flatten(), minlength=k)
        order = np.argsort(counts)[::-1]
        bgr_primary = centers[order[0]]
        bgr_secondary = centers[order[1]] if len(order) > 1 else None

        primary = _bgr_to_hex(bgr_primary)
        secondary = _bgr_to_hex(bgr_secondary) if bgr_secondary is not None else None
        return primary, secondary
    except Exception as exc:  # noqa: BLE001
        logger.warning("Local colour extraction failed (%s); using default coat.", exc)
        return "#b8946a", None


def _bgr_to_hex(bgr) -> str:
    b, g, r = (int(max(0, min(255, round(float(c))))) for c in bgr)
    return f"#{r:02x}{g:02x}{b:02x}"


def _color_distance(hex_a: str, hex_b: str) -> float:
    a = _hex_to_rgb(hex_a)
    b = _hex_to_rgb(hex_b)
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def _hex_to_rgb(h: str) -> Tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
