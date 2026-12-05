"""
app.py — the PetScope Companion web app (FastAPI).

Standalone on purpose: it runs with no webcam and does not touch PetScope's
live-monitoring pipeline, so a user can try the fun part in one command.
Later it can be mounted into the main dashboard.

Routes:
    GET  /                      → the companion page
    GET  /api/status           → { cloud_enabled, mode }
    POST /api/pet/upload       → multipart image (+ optional species) → PetProfile
    GET  /api/pet/{id}         → PetProfile
    POST /api/pet/{id}/name    → set the pet's name
    GET  /api/pet/{id}/image   → the uploaded source photo
    GET  /api/pets             → list stored pets
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from . import likeness, storage
from .models import SPECIES

logger = logging.getLogger("petscope.companion")

_HERE = Path(__file__).resolve().parent
_TEMPLATES = Jinja2Templates(directory=str(_HERE / "templates"))

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB — plenty for a phone photo
ACCEPTED_MEDIA = {"image/jpeg", "image/png", "image/webp", "image/gif"}

app = FastAPI(title="PetScope Companion", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=str(_HERE / "static")), name="static")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return _TEMPLATES.TemplateResponse(
        request,
        "companion.html",
        {"cloud_enabled": likeness.cloud_available()},
    )


@app.get("/api/status")
def status():
    cloud = likeness.cloud_available()
    return {"cloud_enabled": cloud, "mode": "cloud" if cloud else "local"}


@app.post("/api/pet/upload")
async def upload(
    file: UploadFile = File(...),
    species: str = Form(default=""),
):
    media_type = (file.content_type or "").lower()
    if media_type not in ACCEPTED_MEDIA:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported image type {media_type!r}. Use JPEG, PNG, WebP or GIF.",
        )

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty upload.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Image is {len(data) // (1024 * 1024)} MB; max is "
                   f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )

    species_hint = species if species in SPECIES else None
    profile = likeness.extract_traits(data, media_type, species_hint)
    profile = storage.save_pet(profile, data, media_type)
    return profile.to_dict()


@app.get("/api/pet/{pet_id}")
def get_pet(pet_id: str):
    profile = storage.get_pet(pet_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No such pet.")
    return profile.to_dict()


@app.post("/api/pet/{pet_id}/name")
def name_pet(pet_id: str, name: str = Form(...)):
    profile = storage.set_name(pet_id, name)
    if profile is None:
        raise HTTPException(status_code=404, detail="No such pet.")
    return profile.to_dict()


@app.get("/api/pet/{pet_id}/image")
def pet_image(pet_id: str):
    path = storage.image_file(pet_id)
    if path is None:
        raise HTTPException(status_code=404, detail="No image for this pet.")
    return FileResponse(path)


@app.get("/api/pets")
def pets():
    return [p.to_dict() for p in storage.list_pets()]
