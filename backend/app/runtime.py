"""Runtime wiring: the database, master key and storage backend, chosen from the environment.

The upload endpoint needs three things to run the evidence pipeline:

* a database          ``DATABASE_URL`` (PostgreSQL in deployment)
* the master key      the KEK secret file (``FARDNAMA_KEK_FILE``, default /run/secrets/fardnama_kek)
* a storage backend   the private IPFS node when ``STORAGE_BACKEND=ipfs`` or ``IPFS_API_URL`` is
                      set, otherwise local files in ``FARDNAMA_UPLOAD_DIR``

Outside development nothing is invented: if one of them is missing the evidence endpoints answer
503 and say so. With ``APP_ENV=development`` (the default) missing pieces fall back to local files
under ``FARDNAMA_DEV_DATA_DIR`` (default ``data``, which is ignored by Git) so a developer can run
the app and the Flutter client without Docker. The development key is NOT secret and must never be
used for real evidence.
"""
from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.database.connection import get_database_url, init_db, make_engine, make_session_factory
from app.services.case_crypto import KEK_PATH_ENV, DEFAULT_KEK_PATH, KeyConfigError, MasterKey
from app.services.storage import LocalStorage, StorageBackend

logger = logging.getLogger(__name__)

NOT_CONFIGURED_DETAIL = "Evidence storage is not configured on this server."


class RuntimeNotConfigured(RuntimeError):
    """A required setting is missing outside development."""


@dataclass(frozen=True)
class Runtime:
    session_factory: sessionmaker[Session]
    kek: MasterKey
    backend: StorageBackend
    mode: str  # "configured" or "development"


def _dev_dir() -> Path:
    return Path(os.getenv("FARDNAMA_DEV_DATA_DIR", "data"))


def _build_backend(upload_dir: Path) -> StorageBackend:
    try:  # added by the IPFS storage change (storage_factory.py); absent on older checkouts
        from app.services.storage_factory import build_storage
    except ImportError:
        build_storage = None
    if build_storage is not None:
        return build_storage(local_dir=upload_dir)
    wants_ipfs = os.getenv("STORAGE_BACKEND", "").lower() == "ipfs" or os.getenv("IPFS_API_URL")
    if wants_ipfs:
        from app.services.ipfs_storage import IpfsStorage

        return IpfsStorage.from_env()
    return LocalStorage(upload_dir)


def _load_kek(development: bool) -> tuple[MasterKey, bool]:
    """Return (key, is_development_key)."""
    path = Path(os.getenv(KEK_PATH_ENV) or DEFAULT_KEK_PATH)
    if path.exists():
        try:
            return MasterKey.from_file(str(path)), False
        except KeyConfigError as exc:
            raise RuntimeNotConfigured(f"the master key file is unusable: {exc}") from exc
    if not development:
        raise RuntimeNotConfigured("the master key file is missing")
    dev_path = _dev_dir() / "dev_kek.hex"
    if not dev_path.exists():
        dev_path.parent.mkdir(parents=True, exist_ok=True)
        dev_path.write_text(secrets.token_hex(32), encoding="utf-8")
        try:
            dev_path.chmod(0o600)
        except OSError:
            pass
    return MasterKey.from_file(str(dev_path)), True


def build_runtime() -> Runtime:
    settings = get_settings()
    development = settings.app_env == "development"
    url = get_database_url()
    if not url:
        if not development:
            raise RuntimeNotConfigured("DATABASE_URL is not set")
        _dev_dir().mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{(_dev_dir() / 'dev.sqlite3').as_posix()}"
    engine = make_engine(url)
    init_db(engine)
    kek, dev_key = _load_kek(development)
    if dev_key:
        logger.warning("Using a DEVELOPMENT master key. Do not use it for real evidence.")
    return Runtime(
        session_factory=make_session_factory(engine),
        kek=kek,
        backend=_build_backend(settings.upload_dir),
        mode="development" if (dev_key or not get_database_url()) else "configured",
    )


@lru_cache
def get_runtime() -> Runtime:
    return build_runtime()


def reset_runtime() -> None:
    """Forget the cached runtime (tests, or after the environment changes)."""
    get_runtime.cache_clear()


def runtime_dependency() -> Runtime:
    """FastAPI dependency. Tests replace it with ``app.dependency_overrides``."""
    try:
        return get_runtime()
    except RuntimeNotConfigured as exc:
        logger.error("Evidence storage is not configured: %s", exc)
        raise HTTPException(status_code=503, detail=NOT_CONFIGURED_DETAIL) from exc
