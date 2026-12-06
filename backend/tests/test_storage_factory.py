"""Choosing the storage backend from the environment."""
from pathlib import Path

import httpx
import pytest

from app.services import storage_factory
from app.services.ipfs_storage import IpfsStorage, IpfsUnavailableError
from app.services.storage import LocalStorage
from app.services.storage_factory import build_storage


def test_local_is_the_default(tmp_path):
    backend = build_storage(tmp_path, env={})
    assert isinstance(backend, LocalStorage) and backend.base_dir == Path(tmp_path)


def test_local_can_be_chosen_in_any_case_and_with_spaces(tmp_path):
    assert isinstance(build_storage(tmp_path, env={"STORAGE_BACKEND": " Local "}), LocalStorage)


def test_an_empty_value_means_local(tmp_path):
    assert isinstance(build_storage(tmp_path, env={"STORAGE_BACKEND": ""}), LocalStorage)


def test_ipfs_is_built_without_a_check_when_asked(tmp_path):
    env = {"STORAGE_BACKEND": "ipfs", "IPFS_API_URL": "http://ipfs-test:5001"}
    backend = build_storage(tmp_path, env=env, check=False)
    assert isinstance(backend, IpfsStorage)


def test_ipfs_start_up_fails_clearly_when_the_node_is_down(tmp_path):
    env = {"STORAGE_BACKEND": "ipfs", "IPFS_API_URL": "http://127.0.0.1:1"}  # nothing listens here
    with pytest.raises(IpfsUnavailableError):
        build_storage(tmp_path, env=env)


def test_ipfs_start_up_passes_when_the_node_answers(tmp_path, monkeypatch):
    def handler(request):
        return httpx.Response(200, json={"Version": "0.32.1"})

    client = httpx.Client(base_url="http://ipfs:5001", transport=httpx.MockTransport(handler))
    monkeypatch.setattr(
        storage_factory, "IpfsStorage", lambda api_url=None: IpfsStorage(client=client)
    )
    assert isinstance(build_storage(tmp_path, env={"STORAGE_BACKEND": "ipfs"}), IpfsStorage)


def test_an_unknown_backend_is_refused(tmp_path):
    with pytest.raises(ValueError, match="STORAGE_BACKEND"):
        build_storage(tmp_path, env={"STORAGE_BACKEND": "s3"})
