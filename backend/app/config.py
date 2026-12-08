"""Application settings loaded from environment variables."""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

DEFAULT_CORS_ORIGINS = "http://localhost:5000,http://127.0.0.1:5000"


@dataclass(frozen=True)
class Settings:
    """Configuration values for the FardNama backend."""

    upload_dir: Path
    max_upload_bytes: int
    max_image_pixels: int
    cors_origins: list[str]
    app_env: str
    tesseract_cmd: Optional[str]


@lru_cache
def get_settings() -> Settings:
    """Return settings loaded from the process environment, cached for reuse."""
    app_env = os.getenv("APP_ENV", "development")
    configured_origins = os.getenv("CORS_ORIGINS")
    if configured_origins is None:
        # The Flutter web app runs on a pinned port (5000), so an exact origin can be listed.
        configured_origins = DEFAULT_CORS_ORIGINS
    # Credentials (the refresh cookie) are allowed, so "*" is never accepted as an origin.
    cors_origins = [
        origin.strip().rstrip("/")
        for origin in configured_origins.split(",")
        if origin.strip() and origin.strip() != "*"
    ]

    return Settings(
        upload_dir=Path(os.getenv("FARDNAMA_UPLOAD_DIR", "data/evidence")),
        max_upload_bytes=int(
            os.getenv("FARDNAMA_MAX_UPLOAD_BYTES", "10485760")
        ),
        max_image_pixels=int(
            os.getenv("FARDNAMA_MAX_IMAGE_PIXELS", "40000000")
        ),
        cors_origins=cors_origins,
        app_env=app_env,
        tesseract_cmd=os.getenv("TESSERACT_CMD"),
    )
