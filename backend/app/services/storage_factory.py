"""Choose the evidence storage backend from the environment (Section 4: local to IPFS migration).

``STORAGE_BACKEND``  ``local`` (default) or ``ipfs``
``IPFS_API_URL``     the Kubo RPC address, default ``http://ipfs:5001`` (internal network only)

Usage where the pipeline is built (replaces ``LocalStorage(UPLOAD_DIR)``)::

    backend = build_storage(local_dir=settings.upload_dir)
    pipeline = EvidencePipeline(session, master_key, backend)

Evidence is always encrypted by ``SecureStorage`` before it reaches the backend, so the IPFS node
only ever receives ciphertext. A reference stored by one backend (a file name, or a CID) cannot be
read by the other, so do not switch a database that already holds evidence: start a fresh one.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping, Optional

from app.services.ipfs_storage import IpfsStorage
from app.services.storage import LocalStorage, StorageBackend

BACKEND_ENV = "STORAGE_BACKEND"
CHOICES = ("local", "ipfs")


def build_storage(
    local_dir: Path, env: Optional[Mapping[str, str]] = None, check: bool = True
) -> StorageBackend:
    """Return ``LocalStorage`` or ``IpfsStorage``, as ``STORAGE_BACKEND`` says.

    With ``check`` true, an IPFS node that cannot be reached stops the start-up with a clear
    error, instead of failing on the first upload.
    """
    env = os.environ if env is None else env
    choice = (env.get(BACKEND_ENV) or "local").strip().lower()
    if choice == "local":
        return LocalStorage(Path(local_dir))
    if choice == "ipfs":
        storage = IpfsStorage(api_url=env.get("IPFS_API_URL") or None)
        if check:
            storage.health()  # raises IpfsUnavailableError if the node is down
        return storage
    raise ValueError(f"{BACKEND_ENV} must be one of {', '.join(CHOICES)}, not {choice!r}")
