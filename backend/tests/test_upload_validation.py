"""Upload validation: wrong, disguised or oddly named files must be refused.

These checks go through the public upload endpoint. A refused upload must
not leave a file behind.
"""

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api import evidence as evidence_api
from app.main import app
from app.runtime import Runtime, runtime_dependency
from app.services.storage import LocalStorage
from conftest import sign_in

client = TestClient(app)


@pytest.fixture(autouse=True)
def runtime(factory, kek, tmp_path):
    """Use a test runtime so accepted uploads go through the real pipeline."""
    backend = LocalStorage(tmp_path / "store")
    app.dependency_overrides[runtime_dependency] = lambda: Runtime(
        session_factory=factory, kek=kek, backend=backend, mode="test")
    yield
    app.dependency_overrides.pop(runtime_dependency, None)


@pytest.fixture(autouse=True)
def signed_in(runtime):
    """Every request in this file is made by a signed-in victim."""
    headers, user = sign_in(client)
    client.headers.update(headers)
    yield user
    client.headers.pop("Authorization", None)


def _png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (60, 30), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def _upload(name, content, tmp_path, monkeypatch):
    monkeypatch.setattr(evidence_api, "extract_text_from_image_bytes", lambda data: "")
    return client.post(
        "/api/evidence/upload",
        data={"consent": "true"},
        files={"file": (name, content, "application/octet-stream")},
    )


@pytest.mark.parametrize(
    "name",
    ["run.exe", "script.bat", "app.js", "install.sh", "bundle.zip",
     "page.html", "shell.php", "vector.svg", "lib.dll", "macro.docm"],
)
def test_disallowed_extensions_are_refused(name, tmp_path, monkeypatch):
    response = _upload(name, b"some bytes", tmp_path, monkeypatch)
    assert response.status_code == 415
    assert not any((tmp_path / 'store').rglob('*')) if (tmp_path / 'store').exists() else True


def test_upper_case_disallowed_extension_is_refused(tmp_path, monkeypatch):
    response = _upload("RUN.EXE", b"MZ fake program", tmp_path, monkeypatch)
    assert response.status_code == 415
    assert not any((tmp_path / 'store').rglob('*')) if (tmp_path / 'store').exists() else True


def test_upper_case_allowed_extension_is_accepted(tmp_path, monkeypatch):
    response = _upload("PHOTO.PNG", _png_bytes(), tmp_path, monkeypatch)
    assert response.status_code == 201


def test_file_without_extension_is_refused(tmp_path, monkeypatch):
    response = _upload("evidence", b"some bytes", tmp_path, monkeypatch)
    assert response.status_code == 415
    assert not any((tmp_path / 'store').rglob('*')) if (tmp_path / 'store').exists() else True


def test_double_extension_ending_in_a_bad_type_is_refused(tmp_path, monkeypatch):
    response = _upload("photo.png.exe", _png_bytes(), tmp_path, monkeypatch)
    assert response.status_code == 415
    assert not any((tmp_path / 'store').rglob('*')) if (tmp_path / 'store').exists() else True


@pytest.mark.parametrize("name", ["evil.exe.png", "fake.jpg", "fake.webp", "fake.tiff"])
def test_program_renamed_to_an_image_is_refused(name, tmp_path, monkeypatch):
    response = _upload(name, b"MZ\x90\x00 this is a program, not a picture", tmp_path, monkeypatch)
    assert response.status_code == 400
    assert not any((tmp_path / 'store').rglob('*')) if (tmp_path / 'store').exists() else True


def test_path_in_the_file_name_cannot_escape_the_store(tmp_path, monkeypatch):
    response = _upload("../../outside.txt", b"note", tmp_path, monkeypatch)
    assert response.status_code == 201
    assert response.json()["filename"] == "outside.txt"
    assert not (tmp_path.parent / "outside.txt").exists()
    assert not (tmp_path / "outside.txt").exists()


def _docx_bytes():
    import zipfile
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<w:document/>")
    return buffer.getvalue()


PROGRAM = b"MZ\x90\x00\x03 this is a Windows program"


@pytest.mark.parametrize(
    "name, content",
    [
        ("report.pdf", PROGRAM),
        ("report.pdf", b"just some words, not a pdf"),
        ("report.docx", PROGRAM),
        ("report.docx", b"PK\x03\x04 broken archive"),
        ("note.txt", PROGRAM),
        ("note.txt", b"\x7fELF program"),
        ("note.txt", b"#!/bin/sh\nrm -rf /"),
        ("note.txt", _docx_bytes()),
    ],
)
def test_document_with_the_wrong_content_is_refused(name, content, tmp_path, monkeypatch):
    response = _upload(name, content, tmp_path, monkeypatch)
    assert response.status_code == 400
    assert "does not match" in response.json()["detail"]


@pytest.mark.parametrize(
    "name, content",
    [
        ("report.pdf", b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF"),
        ("report.docx", _docx_bytes()),
        ("note.txt", "A plain note in Roman Urdu".encode()),
        ("note.txt", "یہ ایک سادہ نوٹ ہے".encode()),
    ],
)
def test_genuine_documents_are_accepted(name, content, tmp_path, monkeypatch):
    response = _upload(name, content, tmp_path, monkeypatch)
    assert response.status_code == 201
