"""Case identity and key storage (ADR-001 sections 5, 8 and 12).

* ``create_case`` makes the case id, the per-case salt and the case commitment, and provisions the
  case's encryption key (only the WRAPPED key is stored, in its own table).
* ``SqlKeyStore`` is the PostgreSQL-backed ``KeyStore`` used by ``CaseCrypto``.
* ``delete_case`` follows the ADR retention steps: crypto-shred the key, unpin the CIDs, then delete
  the case's rows. On-chain roots stay on the chain, but without the key nothing can be decrypted.

The caller owns the database transaction (commit or roll back the session).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.orm import (
    CaseKeyRow,
    CaseRootRow,
    CaseRow,
    CaseSeverityRow,
    CustodyEventRow,
    EvidenceRow,
    ResultObjectRow,
)
from app.services.case_crypto import CaseCrypto, KeyStore, MasterKey
from app.services.merkle import case_commitment, new_case_salt


class CaseNotFoundError(LookupError):
    """No case with this id exists."""


def normalise_id(value: str, name: str = "id") -> str:
    """Return the canonical lowercase UUID string, or raise ``ValueError``."""
    try:
        return str(uuid.UUID(value))
    except (AttributeError, ValueError, TypeError) as exc:
        raise ValueError(f"{name} must be a valid UUID") from exc


@dataclass(frozen=True)
class CaseInfo:
    case_id: str
    case_salt: bytes
    case_commitment: bytes
    owner_id: Optional[str]
    status: str
    created_at: datetime


@dataclass
class DeletionReport:
    case_id: str
    cids: list[str] = field(default_factory=list)
    unpin_failures: list[str] = field(default_factory=list)


class SqlKeyStore(KeyStore):
    """Wrapped case keys in PostgreSQL. Deleting a row is crypto-shredding."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, case_id: str, wrapped_key: bytes) -> None:
        if self.get(case_id) is not None:
            raise ValueError("a key already exists for this case")
        self._session.add(CaseKeyRow(case_id=case_id, wrapped_key=bytes(wrapped_key)))
        self._session.flush()

    def get(self, case_id: str) -> Optional[bytes]:
        row = self._session.get(CaseKeyRow, case_id)
        return None if row is None else bytes(row.wrapped_key)

    def delete(self, case_id: str) -> bool:
        row = self._session.get(CaseKeyRow, case_id)
        if row is None:
            return False
        self._session.delete(row)
        self._session.flush()
        return True


class CaseService:
    def __init__(self, session: Session, kek: MasterKey) -> None:
        self._session = session
        self._kek = kek

    @property
    def crypto(self) -> CaseCrypto:
        """Case encryption backed by this session's key table."""
        return CaseCrypto(self._kek, SqlKeyStore(self._session))

    def create_case(self, owner_id: Optional[str] = None) -> CaseInfo:
        case_id = str(uuid.uuid4())
        salt = new_case_salt()
        commitment = case_commitment(uuid.UUID(case_id).bytes, salt)
        row = CaseRow(
            case_id=case_id, owner_id=owner_id, case_salt=salt, case_commitment=commitment
        )
        self._session.add(row)
        self._session.flush()  # the key table references the case row
        self.crypto.provision_case_key(case_id, commitment)
        self._session.refresh(row)
        return self._info(row)

    def get_case(self, case_id: str) -> CaseInfo:
        row = self._session.get(CaseRow, normalise_id(case_id, "case_id"))
        if row is None:
            raise CaseNotFoundError("case not found")
        return self._info(row)

    @staticmethod
    def _info(row: CaseRow) -> CaseInfo:
        return CaseInfo(
            case_id=row.case_id, case_salt=bytes(row.case_salt),
            case_commitment=bytes(row.case_commitment), owner_id=row.owner_id,
            status=row.status, created_at=row.created_at,
        )

    def delete_case(
        self, case_id: str, unpin: Optional[Callable[[str], object]] = None
    ) -> DeletionReport:
        """Crypto-shred, unpin every CID, then delete all rows of the case."""
        info = self.get_case(case_id)
        cid = info.case_id
        report = DeletionReport(case_id=cid)
        evidence = self._session.execute(
            select(EvidenceRow).where(EvidenceRow.case_id == cid)
        ).scalars().all()
        for item in evidence:
            for ref in (item.cid_original, item.cid_copy, item.cid_extracted_text):
                if ref:
                    report.cids.append(ref)
        for obj in self._session.execute(
            select(ResultObjectRow).where(ResultObjectRow.case_id == cid)
        ).scalars():
            report.cids.append(obj.cid)
        report.cids = list(dict.fromkeys(report.cids))  # unique, keep order

        self.crypto.shred(cid)  # 1. destroy the key: the ciphertext is now unreadable
        if unpin is not None:  # 2. let the IPFS node drop the data
            for ref in report.cids:
                try:
                    unpin(ref)
                except Exception:  # keep going; the caller can retry the failures
                    report.unpin_failures.append(ref)
        self._session.flush()
        for table in (CaseSeverityRow, CaseRootRow, CustodyEventRow, ResultObjectRow,
                      EvidenceRow, CaseKeyRow):
            self._session.execute(
                delete(table).where(table.case_id == cid).execution_options(
                    synchronize_session=False
                )
            )  # 3. bulk delete (the custody log is otherwise append-only)
        self._session.execute(
            delete(CaseRow).where(CaseRow.case_id == cid).execution_options(
                synchronize_session=False
            )
        )
        self._session.expire_all()
        return report
