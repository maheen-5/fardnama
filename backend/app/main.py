"""FastAPI entry point for the FardNama evidence core module.

Zainab is the gatekeeper for this file: router registrations and app-wide settings go through her.

Every route needs a signed-in user (app/auth) except /health and /api/auth/signup, /login and
/refresh. Victims see only their own cases; /api/admin/* is for operators and returns integrity
metadata only, never evidence content.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.cases import router as cases_router
from app.api.classify import router as classify_router
from app.api.evidence import router as evidence_router
from app.api.forensics import router as forensics_router
from app.api.reports import router as reports_router
from app.api.summary import router as summary_router
from app.config import get_settings
from app.inspector import mount_inspector
from app.services.health import public_health

logger = logging.getLogger("app.startup")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Load the classifier once at start-up so a missing model shows in the log before the demo,
    not on the first upload."""
    from app.services.blockchain_gateway import anchoring_configured
    from app.services.classifier_model import ClassifierUnavailable, get_classifier

    try:
        clf = get_classifier()
        logger.info("Classifier ready: %s %s.", clf.meta.get("name"), clf.meta.get("version"))
    except ClassifierUnavailable as exc:
        logger.warning("CLASSIFIER NOT LOADED: uploads will be stored but not classified, and "
                       "severity will stay incomplete. %s", exc)
    if not anchoring_configured():
        logger.warning("Anchoring disabled: ETH_RPC_URL or REGISTRY_ADDRESS is not set.")
    yield


app = FastAPI(
    title="FardNama Evidence Core API",
    version="0.2.0",
    description="Evidence upload, integrity, analysis and reporting, with sign-in.",
    lifespan=lifespan,
)

# Exact origins only (CORS_ORIGINS); credentials are needed for the refresh cookie.
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    if request.url.path.startswith("/api/") or request.url.path == "/health":
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(auth_router, prefix="/api")
app.include_router(evidence_router, prefix="/api")
app.include_router(cases_router, prefix="/api")
app.include_router(forensics_router, prefix="/api")
app.include_router(classify_router, prefix="/api")
app.include_router(reports_router, prefix="/api")
app.include_router(summary_router, prefix="/api")
app.include_router(admin_router, prefix="/api")

# Pipeline Inspector (demo only): mounted only when INSPECTOR_TOKEN is set. See app/inspector.
mount_inspector(app)


@app.get("/health")
def health():
    """Public health summary: short status words only (no paths, addresses or counts)."""
    return public_health()
