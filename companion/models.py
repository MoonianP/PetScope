"""
models.py — the PetProfile: everything the animated companion needs to look
like a specific real pet.

Kept deliberately small and JSON-serialisable. The frontend renderer
(companion.js) consumes exactly these fields to draw the pet, so treat the
field names here as a contract with the client.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Optional

# ---------------------------------------------------------------------------
# Controlled vocabularies — the renderer only knows how to draw these values.
# Keep them small; the likeness layer must map onto them.
# ---------------------------------------------------------------------------
SPECIES = ("cat", "dog")

PATTERNS = (
    "solid",       # one coat colour all over
    "bicolor",     # two clear colour areas
    "tabby",       # striped / mackerel
    "tuxedo",      # dark body, white chest/paws
    "pointed",     # pale body, dark ears/face/legs/tail (e.g. Siamese)
    "spotted",     # spots / dapple
    "patched",     # irregular patches (calico / piebald)
)

BUILDS = ("slim", "medium", "stocky")

# A neutral fallback coat so the renderer always has something sensible.
_DEFAULT_PRIMARY = "#b8946a"      # warm tan
_DEFAULT_EYE = {"cat": "#8bba5a", "dog": "#6b4a2b"}  # green-ish cat, brown dog


def _is_hex(s: Optional[str]) -> bool:
    if not isinstance(s, str) or not s.startswith("#") or len(s) != 7:
        return False
    try:
        int(s[1:], 16)
        return True
    except ValueError:
        return False


@dataclass
class PetProfile:
    """A personalised pet the companion can render and animate."""

    species: str = "cat"
    breed: str = "unknown"
    primary_color: str = _DEFAULT_PRIMARY
    secondary_color: Optional[str] = None
    eye_color: str = "#8bba5a"
    pattern: str = "solid"
    build: str = "medium"

    name: Optional[str] = None          # user sets this after upload
    source: str = "local"               # "cloud" | "local"
    notes: str = ""                     # honest caveats (e.g. "fun mode")

    image_path: Optional[str] = None    # relative to the data dir
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: float = field(default_factory=time.time)

    def normalised(self) -> "PetProfile":
        """Clamp every field onto a value the renderer can actually draw.

        The cloud model is instructed to use the controlled vocabularies, but
        we never trust free-form model output as a rendering instruction — we
        validate and fall back. (Same posture as the rest of PetScope: model
        output is data, not a command.)
        """
        if self.species not in SPECIES:
            self.species = "cat"
        if self.pattern not in PATTERNS:
            self.pattern = "solid"
        if self.build not in BUILDS:
            self.build = "medium"
        if not _is_hex(self.primary_color):
            self.primary_color = _DEFAULT_PRIMARY
        if self.secondary_color is not None and not _is_hex(self.secondary_color):
            self.secondary_color = None
        if not _is_hex(self.eye_color):
            self.eye_color = _DEFAULT_EYE.get(self.species, "#8bba5a")
        # Patterns that need a second colour but didn't get one → derive a safe one.
        if self.pattern in ("bicolor", "tabby", "tuxedo", "pointed", "spotted", "patched") \
                and self.secondary_color is None:
            self.secondary_color = "#ffffff" if self.pattern in ("tuxedo",) else "#3a2f28"
        if isinstance(self.breed, str):
            self.breed = self.breed.strip()[:60] or "unknown"
        else:
            self.breed = "unknown"
        return self

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "PetProfile":
        allowed = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in allowed}).normalised()
