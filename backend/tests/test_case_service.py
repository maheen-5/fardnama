"""Case identity, wrapped keys in the database, and deletion (ADR-001 sections 5, 8, 12)."""
import uuid
from hashlib import sha256

import pytest
from sqlalchemy import select

from app.database.connection import _normalise
from app.database.orm import CaseKeyRow, CaseRow
from app.services.case_crypto import KeyDestroyedError, MasterKey
from app.services.case_service import CaseNotFoundError, CaseService, SqlKeyStore, normalise_id

ITEM = str(uuid.uuid4())


@pytest.fixture()
def service(session, kek):
    return CaseService(session, kek)


def test_create_case_makes_id_salt_and_commitment(service):
    info = service.create_case(owner_id="user-1")
    assert str(uuid.UUID(info.case_id)) == info.case_id
    assert len(info.case_salt) == 32 and len(info.case_commitment) == 32
    assert info.case_commitment == sha256(uuid.UUID(info.case_id).bytes + info.case_salt).digest()
    assert info.owner_id == "user-1" and info.status == "open"


def test_cases_are_independent(service):
    a, b = service.create_case(), service.create_case()
    assert a.case_id != b.case_id
    assert a.case_salt != b.case_salt and a.case_commitment != b.case_commitment


def test_get_case_returns_the_stored_case(service):
    info = service.create_case()
    assert service.get_case(info.case_id) == info
    assert service.get_case(info.case_id.upper()).case_id == info.case_id


def test_unknown_case_and_invalid_ids(service):
    with pytest.raises(CaseNotFoundError):
        service.get_case(str(uuid.uuid4()))
    with pytest.raises(ValueError):
        service.get_case("not-a-uuid")
    with pytest.raises(ValueError):
        normalise_id(None)


def test_only_a_wrapped_key_is_stored(service, session):
    info = service.create_case()
    row = session.get(CaseKeyRow, info.case_id)
    assert len(row.wrapped_key) == 1 + 12 + 32 + 16  # version, nonce, wrapped key, tag
    assert service.crypto.has_key(info.case_id)


def test_each_case_has_its_own_wrapped_key(service, session):
    a, b = service.create_case(), service.create_case()
    keys = {r.case_id: bytes(r.wrapped_key) for r in session.execute(select(CaseKeyRow)).scalars()}
    assert keys[a.case_id] != keys[b.case_id]


def test_encryption_round_trip_uses_the_database_key(service):
    info = service.create_case()
    crypto = service.crypto
    blob = crypto.encrypt(info.case_id, info.case_commitment, ITEM, "original", b"data")
    assert crypto.decrypt(info.case_id, info.case_commitment, ITEM, "original", blob) == b"data"


def test_the_wrong_master_key_cannot_use_stored_keys(session, service):
    info = service.create_case()
    other = CaseService(session, MasterKey.generate())
    with pytest.raises(Exception):
        other.crypto.encrypt(info.case_id, info.case_commitment, ITEM, "original", b"data")


def test_shredding_removes_the_key_row(service, session):
    info = service.create_case()
    assert service.crypto.shred(info.case_id) is True
    assert session.get(CaseKeyRow, info.case_id) is None
    with pytest.raises(KeyDestroyedError):
        service.crypto.encrypt(info.case_id, info.case_commitment, ITEM, "original", b"x")


def test_sql_key_store_refuses_to_overwrite(service, session):
    info = service.create_case()
    with pytest.raises(ValueError):
        SqlKeyStore(session).add(info.case_id, b"another wrapped key")


def test_delete_case_removes_every_row(service, session):
    info = service.create_case()
    report = service.delete_case(info.case_id, unpin=lambda ref: None)
    assert report.cids == [] and report.unpin_failures == []
    assert session.execute(select(CaseRow)).scalars().all() == []
    assert session.execute(select(CaseKeyRow)).scalars().all() == []
    with pytest.raises(CaseNotFoundError):
        service.get_case(info.case_id)


def test_postgres_urls_use_the_psycopg_driver():
    assert _normalise("postgresql://u:p@h:5432/d") == "postgresql+psycopg://u:p@h:5432/d"
    assert _normalise("postgres://u:p@h/d") == "postgresql+psycopg://u:p@h/d"
    assert _normalise("sqlite://") == "sqlite://"
