"""Shared fixtures for the backend tests.

isolated_audit_log (autouse): every test writes the forensics audit log to its own temporary
file, so running the tests never adds lines to the real log in backend/logs/.

Database: every database test runs on SQLite, and on PostgreSQL when ``TEST_DATABASE_URL`` is set,
e.g. ``postgresql://user:pass@localhost:5432/fardnama_test``.

Classification: the real model (about 34 MB) is not in Git, so the tests build a TINY model with the
same structure as the file saved by fardnama-data/baseline/train_svm.py (dataset v2 and later):
    {"pipeline": TF-IDF + LinearSVC, "calibrator": CalibratedClassifierCV, "meta": {...}}
It is trained on a handful of made-up sentences, so it checks the plumbing, not accuracy.

Sign-in: every route except /health and /api/auth/signup|login|refresh needs an access token.
``auth_test_settings`` (autouse) gives each test its own JWT secret, a cheap Argon2 hasher and
empty rate-limit counters. ``sign_in(client)`` signs a new victim up through the API (or creates
an admin directly, since admins cannot sign up) and returns the Authorization header and user.
"""
import os
import uuid

import joblib
import pytest
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.frozen import FrozenEstimator
from sklearn.model_selection import KFold
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from argon2 import PasswordHasher

from app.auth import passwords, ratelimit, tokens
from app.auth.service import AuthService
from app.database.connection import init_db, make_engine, make_session_factory
from app.database.orm import Base
from app.services.audit import reset_audit_cache
from app.services.case_crypto import MasterKey
from app.services.classifier_model import reset_classifier_cache
from app.runtime import Runtime, runtime_dependency
from app.services.evidence_pipeline import EvidencePipeline
from app.services.storage import LocalStorage

TEST_PASSWORD = "a-long-test-passphrase"

TINY_DATA = {
    "Threat": ["tujhe maar dunga", "main tujhe maar dalunga", "ghar aa ke maar dunga",
               "i will kill you", "you will pay for this tonight", "tujhe zinda nahi chorunga"],
    "Hate_speech": ["tum sab kafir ho", "is qaum ke log ganday hain", "aurat ka koi haq nahi",
                    "your religion is filth", "go back to your country", "yeh log insaan nahi"],
    "Harassment": ["tu pagal hai", "bewaqoof insaan", "tu bilkul pagal",
                   "you are so stupid", "nobody likes you loser", "shakal dekhi hai apni"],
    "Neutral": ["shukriya bhai", "bohat acha video", "mashallah zabardast",
                "see you tomorrow", "thanks for the notes", "kal milte hain"],
}
LABELS = ["Threat", "Hate_speech", "Harassment", "Neutral"]


def build_tiny_model(threshold: float = 0.5) -> dict:
    texts = [t for label in LABELS for t in TINY_DATA[label]]
    y = [label for label in LABELS for _ in TINY_DATA[label]]
    features = FeatureUnion([
        ("word", TfidfVectorizer(analyzer="word", ngram_range=(1, 2))),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5))),
    ])
    pipe = Pipeline([("tfidf", features),
                     ("svm", LinearSVC(C=1.0, class_weight="balanced", max_iter=5000))])
    pipe.fit(texts, y)
    calibrator = CalibratedClassifierCV(FrozenEstimator(pipe.named_steps["svm"]),
                                        method="sigmoid", cv=KFold(n_splits=2))
    calibrator.fit(pipe.named_steps["tfidf"].transform(texts), y)
    meta = {"name": "svm-tfidf", "version": "v2", "dataset_version": "v2",
            "taxonomy_version": 2, "config": "tiny-test", "labels": LABELS,
            "low_confidence_threshold": threshold, "sklearn_version": "test"}
    return {"pipeline": pipe, "calibrator": calibrator, "meta": meta}


@pytest.fixture(scope="session")
def tiny_model_path(tmp_path_factory):
    """Path to a tiny dataset-v2-style .joblib model file."""
    path = tmp_path_factory.mktemp("model") / "svm_tiny.joblib"
    joblib.dump(build_tiny_model(), path)
    return path


@pytest.fixture
def use_tiny_model(tiny_model_path, monkeypatch):
    """Point the application at the tiny model, with an empty cache before and after."""
    monkeypatch.setenv("FARDNAMA_CLASSIFIER_MODEL", str(tiny_model_path))
    monkeypatch.delenv("FARDNAMA_CLASSIFIER_SHA256", raising=False)
    monkeypatch.delenv("FARDNAMA_LOW_CONFIDENCE", raising=False)
    reset_classifier_cache()
    yield tiny_model_path
    reset_classifier_cache()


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


@pytest.fixture(autouse=True)
def isolated_audit_log(tmp_path, monkeypatch):
    """Point the forensics audit log at a per-test file (see app/services/audit.py)."""
    path = tmp_path / "forensics_audit.log"
    monkeypatch.setenv("FARDNAMA_AUDIT_LOG", str(path))
    reset_audit_cache()
    yield path
    reset_audit_cache()


@pytest.fixture(autouse=True)
def auth_test_settings(tmp_path_factory, monkeypatch):
    """Per-test JWT secret, cheap Argon2 parameters and fresh rate-limit counters."""
    secret = tmp_path_factory.mktemp("jwt") / "jwt_secret"  # outside tmp_path: tests list it
    secret.write_text("ab" * 32, encoding="utf-8")
    monkeypatch.setenv("FARDNAMA_JWT_SECRET_FILE", str(secret))
    monkeypatch.delenv("REDIS_URL", raising=False)
    tokens.reset_secret()
    ratelimit.reset()
    passwords.use_hasher(PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1))
    yield
    tokens.reset_secret()
    ratelimit.reset()


@pytest.fixture()
def app_runtime(factory, kek, tmp_path):
    """The main app wired to a test runtime (SQLite/PostgreSQL + encrypted files in tmp)."""
    from app.main import app

    rt = Runtime(session_factory=factory, kek=kek, backend=LocalStorage(tmp_path / "store"),
                 mode="test")
    app.dependency_overrides[runtime_dependency] = lambda: rt
    yield rt
    app.dependency_overrides.pop(runtime_dependency, None)


def sign_in(client, role="victim", email=None, password=TEST_PASSWORD):
    """Return ({"Authorization": "Bearer ..."}, user dict) for a new account of ``role``."""
    email = email or f"{role}-{uuid.uuid4().hex[:10]}@example.org"
    if role == "admin":
        rt = client.app.dependency_overrides[runtime_dependency]()
        with rt.session_factory.begin() as session:
            AuthService(session).create_user(email, password, role="admin")
        resp = client.post("/api/auth/login", json={"email": email, "password": password})
    else:
        resp = client.post("/api/auth/signup", json={"email": email, "password": password})
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]
