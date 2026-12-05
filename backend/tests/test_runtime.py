"""Tests for the runtime wiring: what is built from the environment, and what is refused."""
import pytest

from app import runtime as runtime_module
from app.config import get_settings
from app.runtime import RuntimeNotConfigured, build_runtime
from app.services.storage import LocalStorage


@pytest.fixture()
def clean_env(monkeypatch, tmp_path):
    for name in ("DATABASE_URL", "FARDNAMA_KEK_FILE", "STORAGE_BACKEND", "IPFS_API_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FARDNAMA_DEV_DATA_DIR", str(tmp_path / "dev"))
    monkeypatch.setenv("FARDNAMA_UPLOAD_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("FARDNAMA_KEK_FILE", str(tmp_path / "no_such_kek"))
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()
    runtime_module.reset_runtime()


def test_development_falls_back_to_local_files(clean_env, tmp_path):
    clean_env.setenv("APP_ENV", "development")
    built = build_runtime()
    assert built.mode == "development"
    assert isinstance(built.backend, LocalStorage)
    assert (tmp_path / "dev" / "dev.sqlite3").exists()
    assert len((tmp_path / "dev" / "dev_kek.hex").read_text()) == 64


def test_development_key_is_created_once(clean_env, tmp_path):
    clean_env.setenv("APP_ENV", "development")
    build_runtime()
    first = (tmp_path / "dev" / "dev_kek.hex").read_text()
    build_runtime()
    assert (tmp_path / "dev" / "dev_kek.hex").read_text() == first


def test_production_without_database_is_refused(clean_env):
    clean_env.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeNotConfigured, match="DATABASE_URL"):
        build_runtime()


def test_production_without_key_is_refused(clean_env, tmp_path):
    clean_env.setenv("APP_ENV", "production")
    clean_env.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'prod.sqlite3').as_posix()}")
    with pytest.raises(RuntimeNotConfigured, match="master key"):
        build_runtime()
    assert not (tmp_path / "dev").exists()  # nothing invented outside development


def test_production_with_key_file_and_database_is_configured(clean_env, tmp_path):
    key_file = tmp_path / "kek"
    key_file.write_text("ab" * 32)
    clean_env.setenv("APP_ENV", "production")
    clean_env.setenv("FARDNAMA_KEK_FILE", str(key_file))
    clean_env.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'prod.sqlite3').as_posix()}")
    built = build_runtime()
    assert built.mode == "configured"


def test_bad_key_file_is_refused(clean_env, tmp_path):
    key_file = tmp_path / "kek"
    key_file.write_text("too short")
    clean_env.setenv("APP_ENV", "production")
    clean_env.setenv("FARDNAMA_KEK_FILE", str(key_file))
    clean_env.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'prod.sqlite3').as_posix()}")
    with pytest.raises(RuntimeNotConfigured, match="unusable"):
        build_runtime()
