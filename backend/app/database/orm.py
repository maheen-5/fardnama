"""Database tables (SQLAlchemy 2.0) for cases, evidence, the custody ledger, roots and results.

Follows ADR-001 section 10: PostgreSQL holds ONLY hashes, content identifiers (CIDs) and metadata.
Evidence content, OCR text and derived results (classification, forensics, summaries, ELA panels)
are stored ENCRYPTED on IPFS; these tables keep their CIDs and SHA-256 hashes. Wrapped case keys are
in their own table so deleting a row crypto-shreds a case.

Append-only rules are enforced here for ORM writes (``AppendOnlyError``); tampering by direct SQL is
detected by ``CaseLedger.verify_case`` and, for the roots, by the anchors on-chain.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Boolean,
    UniqueConstraint,
    event,
    inspect,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AppendOnlyError(Exception):
    """An attempt was made to change or delete a record that may only be appended."""


class Base(DeclarativeBase):
    pass


class CaseRow(Base):
    __tablename__ = "cases"

    case_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    # users.id of the victim who created the case. Not a foreign key, so deleting (shredding) a
    # case never depends on the account table.
    owner_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    case_salt: Mapped[bytes] = mapped_column(LargeBinary)  # blinds Merkle leaves; 32 bytes
    case_commitment: Mapped[bytes] = mapped_column(LargeBinary, unique=True)  # H(case_id || salt)
    status: Mapped[str] = mapped_column(String(16), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class CaseKeyRow(Base):
    """The WRAPPED case data key. Deleting this row crypto-shreds the case."""

    __tablename__ = "case_keys"

    case_id: Mapped[str] = mapped_column(ForeignKey("cases.case_id"), primary_key=True)
    wrapped_key: Mapped[bytes] = mapped_column(LargeBinary)


class EvidenceRow(Base):
    """One evidence item: hashes and CIDs only (no content, no original file name)."""

    __tablename__ = "evidence"

    evidence_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.case_id"), index=True)
    extension: Mapped[str] = mapped_column(String(16))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256_original: Mapped[str] = mapped_column(String(64))
    sha256_copy: Mapped[str] = mapped_column(String(64))
    cid_original: Mapped[str] = mapped_column(String(128))
    cid_copy: Mapped[str] = mapped_column(String(128))
    cid_extracted_text: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    ocr_status: Mapped[str] = mapped_column(String(24), default="not_run")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class CustodyEventRow(Base):
    """One entry of the hash-chained custody log. ``subject_id`` is an evidence_id, or the case_id
    for case-level stages (SUMMARY, REPORT)."""

    __tablename__ = "custody_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.case_id"))
    subject_id: Mapped[str] = mapped_column(String(36))
    case_seq: Mapped[int] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(String(16))
    output_hash: Mapped[str] = mapped_column(String(64))
    timestamp_ms: Mapped[int] = mapped_column(BigInteger)
    prev_entry_hash: Mapped[str] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64))

    __table_args__ = (
        UniqueConstraint("case_id", "case_seq", name="uq_custody_case_seq"),
        UniqueConstraint("case_id", "entry_hash", name="uq_custody_case_entry"),
        Index("ix_custody_subject", "case_id", "subject_id", "case_seq"),
    )


class CaseRootRow(Base):
    """History of a case's Merkle roots (the cache of the latest root plus the anchor info)."""

    __tablename__ = "case_roots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.case_id"))
    idx: Mapped[int] = mapped_column(Integer)
    root: Mapped[str] = mapped_column(String(64))
    event_count: Mapped[int] = mapped_column(Integer)
    created_ms: Mapped[int] = mapped_column(BigInteger)
    tx_hash: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    block_number: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)

    __table_args__ = (
        UniqueConstraint("case_id", "idx", name="uq_root_case_idx"),
        UniqueConstraint("case_id", "root", name="uq_root_case_root"),
    )


class ResultObjectRow(Base):
    """An encrypted derived object on IPFS (classification, forensics, ELA panel, summary, ...)."""

    __tablename__ = "result_objects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.case_id"), index=True)
    subject_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(24))
    cid: Mapped[str] = mapped_column(String(128))
    sha256: Mapped[str] = mapped_column(String(64))  # SHA-256 of the PLAINTEXT
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (Index("ix_result_subject_kind", "case_id", "subject_id", "kind"),)


class CaseSeverityRow(Base):
    """Latest severity level of a case. The rationale is not here: it is an encrypted result."""

    __tablename__ = "case_severity"

    case_id: Mapped[str] = mapped_column(ForeignKey("cases.case_id"), primary_key=True)
    level: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    status: Mapped[str] = mapped_column(String(16))
    provisional: Mapped[bool] = mapped_column(Boolean, default=False)
    possible_level: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    rules_version: Mapped[str] = mapped_column(String(8))
    updated_ms: Mapped[int] = mapped_column(BigInteger)


# ---- Accounts (app/auth) --------------------------------------------------------------------

class UserRow(Base):
    """A login account. Only the Argon2id hash of the password is stored."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)  # always lowercased
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(8))  # "victim" or "admin"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True),
                                                             nullable=True)
    # Raised to invalidate every access token issued before (logout, password reset).
    token_version: Mapped[int] = mapped_column(Integer, default=0)


class RefreshTokenRow(Base):
    """A refresh token, stored only as its SHA-256. Tokens of one login share a family."""

    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    family_id: Mapped[str] = mapped_column(String(36), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True),
                                                           nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# ---- Append-only guards (ORM level) ---------------------------------------------------------

@event.listens_for(CustodyEventRow, "before_update")
def _custody_no_update(mapper, connection, target):
    raise AppendOnlyError("custody events are append-only and cannot be changed")


@event.listens_for(CustodyEventRow, "before_delete")
def _custody_no_delete(mapper, connection, target):
    raise AppendOnlyError("custody events are append-only and cannot be deleted")


@event.listens_for(CaseRootRow, "before_update")
def _root_update_rules(mapper, connection, target):
    state = inspect(target)
    for column in ("case_id", "idx", "root", "event_count", "created_ms"):
        if state.attrs[column].history.has_changes():
            raise AppendOnlyError("a recorded root cannot be changed")
    for column in ("tx_hash", "block_number"):  # anchor info may be set once, never altered
        history = state.attrs[column].history
        if history.has_changes() and history.deleted and history.deleted[0] is not None:
            raise AppendOnlyError("anchor information can only be recorded once")


@event.listens_for(CaseRootRow, "before_delete")
def _root_no_delete(mapper, connection, target):
    raise AppendOnlyError("recorded roots cannot be deleted")
