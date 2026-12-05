"""
PetScope Companion — V1.

Upload a photo of your cat or dog, and PetScope creates a personalised
animated desktop pet that looks like them and acts alive.

This is the "fun" on-ramp to PetScope. Health analysis is intentionally
NOT part of V1 — the companion exists to make uploading delightful. Later
versions add honest, vet-triage-framed health signals on the same uploads.

Likeness extraction has two backends:
  • cloud  — a multimodal Claude model reads the photo and returns traits
             (species, breed, coat colours, markings, build). Best fidelity.
             Requires ANTHROPIC_API_KEY and the user's consent on upload.
  • local  — "fun mode": dominant-colour extraction on-device, no network.
             Lower fidelity (coat colour only; species from the user's pick),
             but nothing leaves the machine.
"""

__all__ = ["__version__"]
__version__ = "0.1.0"
