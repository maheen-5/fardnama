"""Tests for the forensics audit log (app/services/audit.py) and its use in /api/forensics."""
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.main import app
from app.services import audit
from app.services.audit import GENESIS_HASH, audited, record, verify_audit_log
from app.services.hashing import sha256_bytes
from conftest import sign_in

client = TestClient(app)


@pytest.fixture(autouse=True)
def signed_in(app_runtime):
    """Every request in this file is made by a signed-in user (test runtime from conftest)."""
    headers, user = sign_in(client)
    client.headers.update(headers)
    yield user
    client.headers.pop("Authorization", None)


def png_bytes(color=(240, 240, 240), text="hello") -> bytes:
    img = Image.new("RGB", (120, 80), color)
    ImageDraw.Draw(img).text((10, 30), text, fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


# --- the log itself -------------------------------------------------------------------------

def test_entries_form_a_hash_chain(isolated_audit_log):
    for i in range(3):
        record("phash", outcome="ok", status_code=200, input_sha256=[f"{i:064x}"])
    entries = lines(isolated_audit_log)
    assert entries[0]["prev_hash"] == GENESIS_HASH
    assert entries[1]["prev_hash"] == entries[0]["entry_hash"]
    assert entries[2]["prev_hash"] == entries[1]["entry_hash"]
    assert verify_audit_log(isolated_audit_log) == {
        "ok": True, "entries": 3, "first_bad_line": None, "reason": None}


def test_edited_line_is_detected(isolated_audit_log):
    for _ in range(3):
        record("ela", outcome="ok", status_code=200)
    rows = isolated_audit_log.read_text(encoding="utf-8").splitlines()
    rows[1] = rows[1].replace('"outcome": "ok"', '"outcome": "rejected"')
    isolated_audit_log.write_text("\n".join(rows) + "\n", encoding="utf-8")
    result = verify_audit_log(isolated_audit_log)
    assert result["ok"] is False and result["first_bad_line"] == 2
    assert "edited" in result["reason"]


def test_deleted_line_is_detected(isolated_audit_log):
    for _ in range(3):
        record("ela", outcome="ok", status_code=200)
    rows = isolated_audit_log.read_text(encoding="utf-8").splitlines()
    isolated_audit_log.write_text("\n".join([rows[0], rows[2]]) + "\n", encoding="utf-8")
    result = verify_audit_log(isolated_audit_log)
    assert result["ok"] is False and result["first_bad_line"] == 2


def test_chain_continues_after_a_restart(isolated_audit_log):
    record("phash", outcome="ok", status_code=200)
    audit.reset_audit_cache()             # as if the backend restarted
    record("phash", outcome="ok", status_code=200)
    assert verify_audit_log(isolated_audit_log)["entries"] == 2
    assert verify_audit_log(isolated_audit_log)["ok"] is True


def test_missing_log_verifies_as_empty(tmp_path):
    assert verify_audit_log(tmp_path / "none.log")["entries"] == 0


def test_audited_records_rejections_and_errors(isolated_audit_log):
    class Rejected(Exception):
        status_code = 415

    for exc in (Rejected(), RuntimeError("boom")):
        try:
            with audited("ela"):
                raise exc
        except Exception:
            pass
    first, second = lines(isolated_audit_log)
    assert (first["outcome"], first["status_code"], first["error_type"]) == (
        "rejected", 415, "Rejected")
    assert (second["outcome"], second["status_code"], second["error_type"]) == (
        "error", 500, "RuntimeError")
    assert "boom" not in isolated_audit_log.read_text(encoding="utf-8")


def test_unwritable_log_does_not_break_the_caller(tmp_path, monkeypatch):
    monkeypatch.setenv("FARDNAMA_AUDIT_LOG", str(tmp_path))   # a directory, cannot be opened
    audit.reset_audit_cache()
    assert record("phash", outcome="ok", status_code=200) is None


# --- through the API ------------------------------------------------------------------------

def test_api_call_is_logged_with_hashes_only(isolated_audit_log):
    image = png_bytes()
    resp = client.post("/api/forensics/phash",
                       files={"file": ("ali_khan_private_chat.png", image, "image/png")},
                       data={"consent": "true"})
    assert resp.status_code == 200
    (entry,) = lines(isolated_audit_log)
    assert entry["action"] == "phash" and entry["outcome"] == "ok"
    assert entry["input_sha256"] == [sha256_bytes(image)]
    assert len(entry["result_sha256"]) == 64
    assert "ali_khan" not in isolated_audit_log.read_text(encoding="utf-8")


def test_compare_logs_both_inputs(isolated_audit_log):
    a, b = png_bytes(), png_bytes(text="other")
    resp = client.post("/api/forensics/phash/compare",
                       files={"file_a": ("a.png", a, "image/png"),
                              "file_b": ("b.png", b, "image/png")},
                       data={"consent": "true"})
    assert resp.status_code == 200
    assert lines(isolated_audit_log)[0]["input_sha256"] == [sha256_bytes(a), sha256_bytes(b)]


def test_ela_image_logs_the_hash_of_the_png_returned(isolated_audit_log):
    resp = client.post("/api/forensics/ela/image",
                       files={"file": ("x.png", png_bytes(), "image/png")},
                       data={"consent": "true"})
    assert resp.status_code == 200
    assert lines(isolated_audit_log)[0]["result_sha256"] == sha256_bytes(resp.content)


def test_missing_consent_is_logged_as_rejected(isolated_audit_log):
    resp = client.post("/api/forensics/ela",
                       files={"file": ("x.png", png_bytes(), "image/png")},
                       data={"consent": "false"})
    assert resp.status_code == 400
    (entry,) = lines(isolated_audit_log)
    assert (entry["outcome"], entry["status_code"], entry["input_sha256"]) == ("rejected", 400, [])


def test_wrong_file_type_is_logged_without_the_filename(isolated_audit_log):
    resp = client.post("/api/forensics/phash",
                       files={"file": ("secret_name.exe", b"MZ\x90\x00",
                                       "application/octet-stream")},
                       data={"consent": "true"})
    assert resp.status_code == 415
    (entry,) = lines(isolated_audit_log)
    assert entry["outcome"] == "rejected" and entry["status_code"] == 415
    assert "secret_name" not in isolated_audit_log.read_text(encoding="utf-8")


def test_whole_session_verifies(isolated_audit_log):
    for consent in ("true", "false", "true"):
        client.post("/api/forensics/phash",
                    files={"file": ("x.png", png_bytes(), "image/png")},
                    data={"consent": consent})
    assert verify_audit_log(isolated_audit_log) == {
        "ok": True, "entries": 3, "first_bad_line": None, "reason": None}
