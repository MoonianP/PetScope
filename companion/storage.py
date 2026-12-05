"""
storage.py — local, file-based persistence for companion pets.

Each pet lives in its own folder under the data dir:

    companion_data/<id>/
        profile.json   — the PetProfile
        source.<ext>   — the uploaded photo

No database; this is deliberately simple and inspectable. The data dir is
gitignored — a user's pet photos are theirs and never get committed.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import List, Optional

from .models import PetProfile

logger = logging.getLogger("petscope.companion.storage")

DATA_DIR = Path(os.environ.get("PETSCOPE_COMPANION_DATA", "companion_data"))

_EXT_FOR_MEDIA = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
}


def _pet_dir(pet_id: str) -> Path:
    return DATA_DIR / pet_id


def save_pet(profile: PetProfile, image_bytes: bytes, media_type: str) -> PetProfile:
    """Persist a new pet (profile + source image). Returns the stored profile."""
    pet_dir = _pet_dir(profile.id)
    pet_dir.mkdir(parents=True, exist_ok=True)

    ext = _EXT_FOR_MEDIA.get(media_type, "img")
    img_name = f"source.{ext}"
    (pet_dir / img_name).write_bytes(image_bytes)
    profile.image_path = str(Path(profile.id) / img_name)

    _write_profile(profile)
    logger.info("Saved pet %s (%s, source=%s)", profile.id, profile.species, profile.source)
    return profile


def _write_profile(profile: PetProfile) -> None:
    path = _pet_dir(profile.id) / "profile.json"
    path.write_text(json.dumps(profile.to_dict(), indent=2), encoding="utf-8")


def get_pet(pet_id: str) -> Optional[PetProfile]:
    path = _pet_dir(pet_id) / "profile.json"
    if not path.exists():
        return None
    try:
        return PetProfile.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Could not read profile %s: %s", pet_id, exc)
        return None


def set_name(pet_id: str, name: str) -> Optional[PetProfile]:
    profile = get_pet(pet_id)
    if profile is None:
        return None
    profile.name = name.strip()[:40] or None
    _write_profile(profile)
    return profile


def image_file(pet_id: str) -> Optional[Path]:
    profile = get_pet(pet_id)
    if profile is None or not profile.image_path:
        return None
    path = DATA_DIR / profile.image_path
    return path if path.exists() else None


def list_pets() -> List[PetProfile]:
    if not DATA_DIR.exists():
        return []
    pets = []
    for child in DATA_DIR.iterdir():
        if child.is_dir():
            p = get_pet(child.name)
            if p is not None:
                pets.append(p)
    pets.sort(key=lambda p: p.created_at, reverse=True)
    return pets
