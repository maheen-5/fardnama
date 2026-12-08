"""Pipeline Inspector: a live, step-by-step view of the evidence path for demonstrations.

The inspector runs the SAME service calls as POST /api/evidence/upload (hash, encrypt, store,
custody events, OCR, forensics, classification, severity, Merkle root, anchoring, verification,
SLM summary) one stage at a time, and streams what each stage did to a browser page at
/inspector. It can pause before any stage, repeat a stage, replay a recorded run and run the
automated test suites with their output streamed live.

It is a DEMONSTRATION tool:

* It is OFF unless INSPECTOR_TOKEN is set. Every /api/inspector call must carry that token.
* It shows evidence text, hashes and model prompts on screen, so use it only with synthetic or
  public research data, never with real victims' evidence.
* Each stage commits its own transaction (the upload endpoint uses one transaction), so a run can
  pause between stages without holding database locks.

Gatekeeping: main.py calls ``mount_inspector(app)`` once; nothing else in the app imports this
package.
"""
from __future__ import annotations

import os

from fastapi import FastAPI

TOKEN_ENV = "INSPECTOR_TOKEN"


def inspector_enabled() -> bool:
    return bool(os.getenv(TOKEN_ENV, "").strip())


def mount_inspector(app: FastAPI) -> bool:
    """Register the inspector page and API when INSPECTOR_TOKEN is set. Returns True if mounted."""
    if not inspector_enabled():
        return False
    from app.inspector.bus import install_log_handler
    from app.inspector.router import page_router, router

    install_log_handler()
    app.include_router(router, prefix="/api")
    app.include_router(page_router)
    return True
