"""Private-IPFS storage backend (ADR-001 sections 4 and 7).

``IpfsStorage`` implements ``StorageBackend`` on top of a Kubo node's HTTP RPC API. It is meant to
sit behind ``SecureStorage``, so the node only ever receives AES-256-GCM CIPHERTEXT.

* ``save``: ``ipfs add --cid-version=1 --raw-leaves --pin=true``; returns the CID (the reference).
* ``load``: ``ipfs cat <cid>``, streamed with a size cap so a wrong CID cannot exhaust memory.
* ``exists``: True if the CID is pinned on THIS node (pinned = the node keeps it).
* ``unpin``: removes the pin (used with crypto-shredding when a case is deleted).

Integrity on retrieval has three layers: Kubo's block hashes (the CID), the GCM authentication tag,
and the recorded SHA-256 (see ``SecureStorage.retrieve``).

The Kubo RPC API has NO authentication. It must only be reachable on the internal compose network
(``http://ipfs:5001``) and never published to the host or the internet.
"""
from __future__ import annotations

import os
import re
from typing import Optional
from uuid import UUID

import httpx

from app.services.storage import StorageBackend

DEFAULT_API_URL = "http://ipfs:5001"
API_URL_ENV = "IPFS_API_URL"
DEFAULT_MAX_BYTES = 25 * 1024 * 1024  # a 10 MB upload plus encryption overhead, with headroom
# CIDv1, base32 (multibase "b"), as produced by --cid-version=1 (raw leaf "bafk...", DAG "bafy...")
_CID_PATTERN = re.compile(r"^b[a-z2-7]{50,120}$")


class IpfsError(Exception):
    """The IPFS node reported an error or returned something unexpected."""


class IpfsUnavailableError(IpfsError):
    """The IPFS node could not be reached."""


def is_valid_cid(value: object) -> bool:
    """True for a plausible CIDv1 (base32) string. Rejects anything that could alter a request."""
    return isinstance(value, str) and _CID_PATTERN.fullmatch(value) is not None


class IpfsStorage(StorageBackend):
    """Evidence storage on a private Kubo node."""

    def __init__(
        self,
        api_url: Optional[str] = None,
        client: Optional[httpx.Client] = None,
        max_bytes: int = DEFAULT_MAX_BYTES,
        timeout: float = 30.0,
    ) -> None:
        self._max_bytes = max_bytes
        self._client = client or httpx.Client(
            base_url=(api_url or os.getenv(API_URL_ENV) or DEFAULT_API_URL), timeout=timeout
        )

    @classmethod
    def from_env(cls) -> "IpfsStorage":
        """Build from ``IPFS_API_URL`` (default ``http://ipfs:5001``)."""
        return cls()

    # ---- helpers ----------
    def _call(self, path: str, **kwargs) -> httpx.Response:
        try:
            return self._client.post(path, **kwargs)
        except httpx.RequestError as exc:  # connection refused, timeout, DNS, ...
            raise IpfsUnavailableError("the IPFS node could not be reached") from exc

    @staticmethod
    def _error_message(response: httpx.Response) -> str:
        try:
            return str(response.json().get("Message", "unknown error"))
        except (ValueError, AttributeError):
            return f"unexpected response (HTTP {response.status_code})"

    @staticmethod
    def _check_cid(ref: str) -> None:
        if not is_valid_cid(ref):
            raise ValueError("ref must be a CIDv1 (base32) string")

    # ---- StorageBackend interface ----------
    def save(self, evidence_id: str, extension: str, data: bytes) -> str:
        """Add ciphertext to IPFS and pin it. ``evidence_id`` is validated for parity with
        ``LocalStorage``; IPFS is content-addressed, so the name and extension are not used."""
        try:
            UUID(evidence_id)
        except (AttributeError, ValueError, TypeError) as exc:
            raise ValueError("evidence_id must be a valid UUID") from exc
        if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
            raise ValueError("data must be non-empty bytes")
        response = self._call(
            "/api/v0/add",
            params={"cid-version": "1", "raw-leaves": "true", "pin": "true", "quieter": "true"},
            files={"file": ("blob", bytes(data), "application/octet-stream")},
        )
        if response.status_code != 200:
            raise IpfsError(f"add failed: {self._error_message(response)}")
        try:
            cid = response.json()["Hash"]
        except (ValueError, KeyError, TypeError) as exc:
            raise IpfsError("add returned an unexpected response") from exc
        if not is_valid_cid(cid):
            raise IpfsError("add returned an invalid CID")
        return cid

    def load(self, ref: str) -> bytes:
        """Fetch the bytes for a CID, refusing anything larger than ``max_bytes``."""
        self._check_cid(ref)
        chunks: list[bytes] = []
        total = 0
        try:
            with self._client.stream("POST", "/api/v0/cat", params={"arg": ref}) as response:
                if response.status_code != 200:
                    response.read()
                    raise IpfsError(f"cat failed: {self._error_message(response)}")
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > self._max_bytes:
                        raise IpfsError("stored object is larger than the allowed maximum")
                    chunks.append(chunk)
        except httpx.RequestError as exc:
            raise IpfsUnavailableError("the IPFS node could not be reached") from exc
        return b"".join(chunks)

    def exists(self, ref: str) -> bool:
        """True if the CID is pinned on this node."""
        if not is_valid_cid(ref):
            return False
        response = self._call("/api/v0/pin/ls", params={"arg": ref, "type": "recursive"})
        if response.status_code == 200:
            try:
                return ref in response.json().get("Keys", {})
            except (ValueError, AttributeError):
                raise IpfsError("pin/ls returned an unexpected response") from None
        if "not pinned" in self._error_message(response):  # Kubo answers HTTP 500 for this
            return False
        raise IpfsError(f"pin/ls failed: {self._error_message(response)}")

    # ---- extras: pinning and health ----------
    def is_pinned(self, ref: str) -> bool:
        return self.exists(ref)

    def pin(self, ref: str) -> None:
        """Pin an object that is already on the node (``save`` already pins)."""
        self._check_cid(ref)
        response = self._call("/api/v0/pin/add", params={"arg": ref})
        if response.status_code != 200:
            raise IpfsError(f"pin failed: {self._error_message(response)}")

    def unpin(self, ref: str) -> bool:
        """Remove the pin so the node may garbage-collect the data. Returns False if not pinned."""
        self._check_cid(ref)
        response = self._call("/api/v0/pin/rm", params={"arg": ref})
        if response.status_code == 200:
            return True
        if "not pinned" in self._error_message(response):
            return False
        raise IpfsError(f"unpin failed: {self._error_message(response)}")

    def health(self) -> str:
        """The node's version string; raises ``IpfsUnavailableError`` if it cannot be reached."""
        response = self._call("/api/v0/version")
        if response.status_code != 200:
            raise IpfsError(f"version failed: {self._error_message(response)}")
        return str(response.json().get("Version", "unknown"))
