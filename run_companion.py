#!/usr/bin/env python3
"""
run_companion.py — launch the PetScope Companion web app.

    python run_companion.py                 # http://127.0.0.1:8082
    python run_companion.py --port 9000
    python run_companion.py --host 0.0.0.0  # expose on your LAN (see note)

Fun mode vs cloud likeness:
    • With no ANTHROPIC_API_KEY set, the app runs in local "fun mode":
      pets are built from on-device colour analysis, nothing leaves the machine.
    • Set ANTHROPIC_API_KEY to enable cloud likeness (a multimodal Claude model
      reads the photo for a closer match). Uploaders consent on the page.

      export ANTHROPIC_API_KEY=...            # or: ant auth login
      export PETSCOPE_COMPANION_MODEL=claude-sonnet-5-5   # optional, cheaper

Privacy note: the default host is 127.0.0.1 (local only). Binding to 0.0.0.0
exposes uploads to your network — only do that knowingly.
"""

from __future__ import annotations

import argparse


def main() -> None:
    parser = argparse.ArgumentParser(description="PetScope Companion")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8082)
    parser.add_argument("--reload", action="store_true", help="auto-reload on code changes (dev)")
    args = parser.parse_args()

    import uvicorn

    from companion import likeness

    mode = "cloud likeness" if likeness.cloud_available() else "local fun mode"
    print(f"🐾 PetScope Companion — {mode}")
    print(f"   http://{args.host}:{args.port}")
    print(f"   Upload a cat or dog photo and meet your animated pet.\n")

    uvicorn.run(
        "companion.app:app" if args.reload else "companion.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
