"""Evidence pipeline facade: cases, ingest (INGEST, COPY, STORE), results and custody.

This is the persistence-backed core of Section 1. One ``EvidencePipeline`` is created per database
session (per request); the caller commits or rolls back the session.

Typical flow for one upload:

    case = pipeline.create_case()                       # once per case
    ing = pipeline.ingest(case.case_id, raw, "png")     # INGEST, COPY, STORE custody events
    pipeline.record_ocr(case.case_id, ing.evidence_id, text)
    phashes = pipeline.case_phashes(case.case_id, exclude=ing.evidence_id)
    result = analyse_image(copy_bytes, phashes)         # Noor (Section 5)
    pipeline.record_result(case.case_id, ing.evidence_id, "FORENSICS", result)
    pipeline.record_result(case.case_id, ing.evidence_id, "CLASSIFY", classification)
    pipeline.finish(case.case_id)                       # records the Merkle root

Everything stored is encrypted with the case key; the database keeps only hashes and CIDs.
Result hashes follow docs/interfaces.md section 0.4 (``custody_payload.output_hash``).
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from hashlib import sha256
from typing import Callable, Mapping, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.orm import EvidenceRow, ResultObjectRow
from app.models.ledger import CustodyEvent
from app.services.case_crypto import MasterKey
from app.services.case_ledger import CaseLedger, LedgerCheck, LedgerError
from app.services.case_service import CaseInfo, CaseService, DeletionReport, normalise_id
from app.services.custody_payload import canonical_json, output_hash
from app.services.root_history import RootEntry
from app.services.secure_storage import SecureStorage
from app.services.storage import StorageBackend

DERIVED_KINDS = frozenset(
    {"ocr_text", "classification", "forensics", "ela_panel", "summary", "report", "severity"}
)
RESULT_STAGE_KIND = {"FORENSICS": "forensics", "CLASSIFY": "classification"}
_EXTENSION = re.compile(r"^[a-z0-9]{1,16}$")


def make_working_copy(original: bytes) -> bytes:
    """The COPY stage: the working copy that analysis runs on, hashed separately.

    For FYP-1 it is an exact byte copy. ELA depends on a JPEG's compression history, so re-encoding
    the copy would destroy the signal; analysing a copy still keeps the original untouched.
    """
    return bytes(original)


@dataclass(frozen=True)
class IngestResult:
    evidence_id: str
    sha256_original: str
    sha256_copy: str
    cid_original: str
    cid_copy: str
    events: list[CustodyEvent]


@dataclass(frozen=True)
class StoredObject:
    kind: str
    subject_id: str
    cid: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class RecordedResult:
    event: CustodyEvent
    obj: StoredObject


class EvidencePipeline:
    def __init__(
        self, session: Session, kek: MasterKey, backend: StorageBackend,
        clock: Optional[Callable[[], int]] = None,
    ) -> None:
        self._s = session
        self._backend = backend
        self.cases = CaseService(session, kek)
        self.ledger = CaseLedger(session, clock)
        self._secure = SecureStorage(backend, self.cases.crypto)

    # ---- cases --------------------------------------------------------------------------
    def create_case(self, owner_id: Optional[str] = None) -> CaseInfo:
        return self.cases.create_case(owner_id)

    def delete_case(self, case_id: str) -> DeletionReport:
        """Crypto-shred, unpin (if the backend can) and delete the case's rows."""
        return self.cases.delete_case(case_id, unpin=getattr(self._backend, "unpin", None))

    # ---- ingest -------------------------------------------------------------------------
    def ingest(self, case_id: str, raw: bytes, extension: str) -> IngestResult:
        """Store the original and its working copy (encrypted) and record INGEST, COPY and STORE."""
        info = self.cases.get_case(case_id)
        extension = extension.lower().lstrip(".")
        if not _EXTENSION.match(extension):
            raise ValueError("extension must be 1-16 letters or digits")
        if not isinstance(raw, (bytes, bytearray)) or len(raw) == 0:
            raise ValueError("raw must be non-empty bytes")
        original = bytes(raw)
        working_copy = make_working_copy(original)
        evidence_id = str(uuid.uuid4())

        stored_original = self._secure.store(
            info.case_id, info.case_commitment, evidence_id, "original", original
        )
        refs = [stored_original.ref]
        try:
            stored_copy = self._secure.store(
                info.case_id, info.case_commitment, evidence_id, "copy", working_copy
            )
            refs.append(stored_copy.ref)
            self._s.add(EvidenceRow(
                evidence_id=evidence_id, case_id=info.case_id, extension=extension,
                size_bytes=len(original), sha256_original=stored_original.sha256,
                sha256_copy=stored_copy.sha256, cid_original=stored_original.ref,
                cid_copy=stored_copy.ref, ocr_status="not_run",
            ))
            self._s.flush()
            store_hash = sha256((stored_original.ref + stored_copy.ref).encode("utf-8")).digest()
            events = [
                self.ledger.append_event(
                    info.case_id, evidence_id, "INGEST", bytes.fromhex(stored_original.sha256)),
                self.ledger.append_event(
                    info.case_id, evidence_id, "COPY", bytes.fromhex(stored_copy.sha256)),
                self.ledger.append_event(info.case_id, evidence_id, "STORE", store_hash),
            ]
        except Exception:
            unpin = getattr(self._backend, "unpin", None)
            for ref in refs:  # do not leave orphaned ciphertext pinned
                try:
                    if unpin is not None:
                        unpin(ref)
                except Exception:
                    pass
            raise
        return IngestResult(
            evidence_id=evidence_id, sha256_original=stored_original.sha256,
            sha256_copy=stored_copy.sha256, cid_original=stored_original.ref,
            cid_copy=stored_copy.ref, events=events,
        )

    # ---- stored objects -----------------------------------------------------------------
    def _check_subject(self, case: CaseInfo, subject_id: str) -> str:
        subject_id = normalise_id(subject_id, "subject_id")
        if subject_id != case.case_id:
            item = self._s.get(EvidenceRow, subject_id)
            if item is None or item.case_id != case.case_id:
                raise LedgerError("evidence item not found in this case")
        return subject_id

    def store_object(self, case_id: str, subject_id: str, kind: str, data: bytes) -> StoredObject:
        """Encrypt and store a derived object (e.g. an ELA panel PNG). Returns its CID and hash."""
        if kind not in DERIVED_KINDS:
            raise ValueError(f"kind must be one of {sorted(DERIVED_KINDS)}")
        info = self.cases.get_case(case_id)
        subject_id = self._check_subject(info, subject_id)
        stored = self._secure.store(info.case_id, info.case_commitment, subject_id, kind, data)
        self._s.add(ResultObjectRow(
            case_id=info.case_id, subject_id=subject_id, kind=kind, cid=stored.ref,
            sha256=stored.sha256, size_bytes=stored.plaintext_size,
        ))
        self._s.flush()
        return StoredObject(kind, subject_id, stored.ref, stored.sha256, stored.plaintext_size)

    def load_object(self, case_id: str, subject_id: str, kind: str) -> bytes:
        """Decrypt and verify the latest stored object of this kind."""
        info = self.cases.get_case(case_id)
        subject_id = normalise_id(subject_id, "subject_id")
        row = self._s.execute(
            select(ResultObjectRow).where(
                ResultObjectRow.case_id == info.case_id,
                ResultObjectRow.subject_id == subject_id,
                ResultObjectRow.kind == kind,
            ).order_by(ResultObjectRow.id.desc()).limit(1)
        ).scalar_one_or_none()
        if row is None:
            raise LookupError(f"no stored {kind} for this subject")
        return self._secure.retrieve(
            info.case_id, info.case_commitment, subject_id, kind, row.cid, row.sha256
        )

    def load_result(self, case_id: str, subject_id: str, kind: str) -> dict:
        return json.loads(self.load_object(case_id, subject_id, kind).decode("utf-8"))

    def load_evidence(self, case_id: str, evidence_id: str, which: str = "original") -> bytes:
        """Retrieve, decrypt and verify the original or the working copy."""
        if which not in ("original", "copy"):
            raise ValueError("which must be 'original' or 'copy'")
        info = self.cases.get_case(case_id)
        item = self._s.get(EvidenceRow, normalise_id(evidence_id, "evidence_id"))
        if item is None or item.case_id != info.case_id:
            raise LookupError("evidence item not found in this case")
        ref, digest = (
            (item.cid_original, item.sha256_original) if which == "original"
            else (item.cid_copy, item.sha256_copy)
        )
        return self._secure.retrieve(
            info.case_id, info.case_commitment, item.evidence_id, which, ref, digest
        )

    # ---- stage results (each also appends a custody event) -------------------------------
    def record_ocr(self, case_id: str, evidence_id: str, text: str) -> CustodyEvent:
        """Store the OCR text (encrypted), update the evidence row, and append the OCR event."""
        obj = self.store_object(case_id, evidence_id, "ocr_text", text.encode("utf-8"))
        item = self._s.get(EvidenceRow, obj.subject_id)
        item.cid_extracted_text = obj.cid
        item.ocr_status = "completed" if text.strip() else "no_text"
        self._s.flush()
        return self.ledger.append_event(
            case_id, obj.subject_id, "OCR", bytes.fromhex(obj.sha256)
        )

    def record_result(
        self, case_id: str, evidence_id: str, stage: str, result: Mapping
    ) -> RecordedResult:
        """Store a FORENSICS or CLASSIFY result and append its custody event.

        The stored bytes are the canonical JSON, so the event's output_hash equals
        ``custody_payload.output_hash(result)`` exactly (docs/interfaces.md section 0.4).
        """
        kind = RESULT_STAGE_KIND.get(stage)
        if kind is None:
            raise ValueError(f"stage must be one of {sorted(RESULT_STAGE_KIND)}")
        subject = normalise_id(evidence_id, "evidence_id")
        return self._record_json(case_id, subject, stage, kind, result)

    def record_summary(self, case_id: str, result: Mapping) -> RecordedResult:
        """Store the SLM case summary and append the case-level SUMMARY event."""
        info = self.cases.get_case(case_id)
        return self._record_json(info.case_id, info.case_id, "SUMMARY", "summary", result)

    def record_report(self, case_id: str, pdf_bytes: bytes) -> RecordedResult:
        """Store the generated PDF report and append the case-level REPORT event."""
        info = self.cases.get_case(case_id)
        obj = self.store_object(info.case_id, info.case_id, "report", pdf_bytes)
        event = self.ledger.append_event(
            info.case_id, info.case_id, "REPORT", bytes.fromhex(obj.sha256)
        )
        return RecordedResult(event, obj)

    def _record_json(
        self, case_id: str, subject_id: str, stage: str, kind: str, result: Mapping
    ) -> RecordedResult:
        payload = canonical_json(result)
        obj = self.store_object(case_id, subject_id, kind, payload)
        if bytes.fromhex(obj.sha256) != output_hash(result):  # must never differ
            raise RuntimeError("stored hash differs from the canonical output hash")
        event = self.ledger.append_event(case_id, subject_id, stage, bytes.fromhex(obj.sha256))
        return RecordedResult(event, obj)

    def case_phashes(self, case_id: str, exclude: Optional[str] = None) -> list[dict]:
        """``[{"evidence_id", "phash"}]`` of the case's analysed images (for analyse_image)."""
        info = self.cases.get_case(case_id)
        skip = normalise_id(exclude, "exclude") if exclude else None
        found: list[dict] = []
        for item in self._s.execute(
            select(EvidenceRow).where(EvidenceRow.case_id == info.case_id)
            .order_by(EvidenceRow.created_at, EvidenceRow.evidence_id)
        ).scalars():
            if item.evidence_id == skip:
                continue
            try:
                result = self.load_result(info.case_id, item.evidence_id, "forensics")
            except LookupError:
                continue  # not analysed (not an image, or analysis not run yet)
            value = (result.get("phash") or {}).get("value")
            if value:
                found.append({"evidence_id": item.evidence_id, "phash": value})
        return found

    # ---- ledger shortcuts ---------------------------------------------------------------
    def finish(self, case_id: str) -> RootEntry:
        """Record the case's current Merkle root (call after the last stage of an upload)."""
        return self.ledger.record_root(case_id)

    def disclose(self, case_id: str, evidence_id: str, root_index: Optional[int] = None) -> dict:
        return self.ledger.disclosure(case_id, evidence_id, root_index)

    def verify(self, case_id: str) -> LedgerCheck:
        return self.ledger.verify_case(case_id)
