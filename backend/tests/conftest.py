"""Shared fixtures: every database test runs on SQLite, and on PostgreSQL when
``TEST_DATABASE_URL`` is set, e.g. ``postgresql://user:pass@localhost:5432/fardnama_test``."""
import os

import pytest

from app.database.connection import init_db, make_engine, make_session_factory
from app.database.orm import Base
from app.services.case_crypto import MasterKey
from app.services.evidence_pipeline import EvidencePipeline
from app.services.storage import LocalStorage


@pytest.fixture(params=["sqlite", "postgres"])
def engine(request):
    if request.param == "sqlite":
        eng = make_engine("sqlite://")
    else:
        url = os.getenv("TEST_DATABASE_URL")
        if not url:
            pytest.skip("set TEST_DATABASE_URL to run the PostgreSQL variant")
        eng = make_engine(url)
        Base.metadata.drop_all(eng)
    init_db(eng)
    yield eng
    if request.param == "postgres":
        Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture()
def factory(engine):
    return make_session_factory(engine)


@pytest.fixture()
def session(factory):
    with factory() as db_session:
        yield db_session
        db_session.rollback()


@pytest.fixture()
def kek():
    return MasterKey.generate()


@pytest.fixture()
def pipeline(session, kek, tmp_path):
    return EvidencePipeline(session, kek, LocalStorage(tmp_path), clock=lambda: 1_700_000_000_000)
