"""Text from .txt, .docx and .pdf evidence; reports in development mode; the operator CLI."""
import io

import pytest
from fastapi.testclient import TestClient

from app.services import text_extract
from app.services.text_extract import extract_document_text

MESSAGE = "Kal tumhare ghar aa ke dekh lunga"


def make_docx(*paragraphs, table=None) -> bytes:
    import docx

    document = docx.Document()
    for p in paragraphs:
        document.add_paragraph(p)
    if table:
        grid = document.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, value in enumerate(row):
                grid.cell(r, c).text = value
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def make_pdf(*lines, pages=1) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    pdf = canvas.Canvas(buf)
    for _ in range(pages):
        y = 800
        for line in lines:
            pdf.drawString(72, y, line)
            y -= 20
        pdf.showPage()
    pdf.save()
    return buf.getvalue()


# ---- extraction ---------------------------------------------------------------------------
def test_txt_utf8_with_bom_and_latin1_fallback():
    assert extract_document_text(".txt", "﻿سلام دوست".encode("utf-8")) == "سلام دوست"
    assert extract_document_text(".txt", "café menu".encode("latin-1")) == "café menu"


def test_docx_paragraphs_and_tables():
    text = extract_document_text(".docx", make_docx(MESSAGE, "second line",
                                                    table=[["from", "Ali"], ["to", "Sara"]]))
    assert MESSAGE in text and "second line" in text and "Ali" in text


def test_pdf_text_layer_and_page_cap(monkeypatch):
    assert MESSAGE in extract_document_text(".pdf", make_pdf(MESSAGE))
    monkeypatch.setattr(text_extract, "MAX_PDF_PAGES", 2)
    many = make_pdf("page text", pages=5)
    assert extract_document_text(".pdf", many).count("page text") == 2


def test_text_is_capped(monkeypatch):
    monkeypatch.setattr(text_extract, "MAX_CHARS", 5)
    assert extract_document_text(".txt", b"abcdefghij") == "abcde"


@pytest.mark.parametrize("extension,raw", [
    (".pdf", b"%PDF-1.4\nthis is not really a pdf"),
    (".docx", b"PK\x03\x04 broken archive"),
])
def test_malformed_documents_give_no_text_not_an_error(extension, raw):
    assert extract_document_text(extension, raw) == ""


def test_image_types_are_not_documents():
    with pytest.raises(ValueError):
        extract_document_text(".png", b"x")


# ---- through the upload endpoint ----------------------------------------------------------
@pytest.fixture()
def client(app_runtime, use_tiny_model):
    from app.main import app
    from conftest import sign_in

    http = TestClient(app)
    http.headers.update(sign_in(http)[0])
    return http


def _upload(client, name, raw):
    return client.post("/api/evidence/upload", data={"consent": "true"},
                       files={"file": (name, raw)})


@pytest.mark.parametrize("name,raw", [
    ("chat.txt", MESSAGE.encode("utf-8")),
    ("chat.docx", make_docx(MESSAGE)),
    ("chat.pdf", make_pdf(MESSAGE)),
])
def test_documents_are_read_and_classified(client, name, raw):
    resp = _upload(client, name, raw)
    assert resp.status_code == 201
    body = resp.json()
    assert body["ocr_status"] == "completed" and MESSAGE in body["extracted_text"]
    assert body["classification"]["status"] == "ok"
    assert body["severity"]["status"] != "incomplete"
    assert body["ledger"]["events"] == 5 and body["ledger"]["verified"]


def test_a_pdf_without_text_is_stored_with_no_text(client):
    body = _upload(client, "scan.pdf", make_pdf()).json()
    assert body["ocr_status"] == "no_text"
    assert body["ledger"]["verified"]


# ---- development mode, end to end (the real runtime, no overrides) ------------------------
@pytest.fixture()
def dev_client(tmp_path, monkeypatch, use_tiny_model):
    from app.config import get_settings
    from app.main import app as fastapi_app
    from app.runtime import reset_runtime

    for name in ("DATABASE_URL", "STORAGE_BACKEND", "IPFS_API_URL", "ETH_RPC_URL",
                 "REGISTRY_ADDRESS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FARDNAMA_DEV_DATA_DIR", str(tmp_path / "dev"))
    monkeypatch.setenv("FARDNAMA_KEK_FILE", str(tmp_path / "no_kek_file"))
    monkeypatch.setenv("FARDNAMA_UPLOAD_DIR", str(tmp_path / "evidence"))
    get_settings.cache_clear()
    reset_runtime()
    yield TestClient(fastapi_app)
    reset_runtime()
    get_settings.cache_clear()


def test_reports_work_in_development_mode(dev_client):
    from conftest import sign_in

    headers, _ = sign_in(dev_client)
    upload = dev_client.post("/api/evidence/text", headers=headers,
                             json={"text": MESSAGE, "consent": True}).json()
    case = upload["case_id"]
    assert upload["anchor"] == {"status": "disabled"}
    timeline = dev_client.get(f"/api/cases/{case}/timeline", headers=headers)
    assert timeline.status_code == 200 and timeline.json()["entries"][0]["stage"] == "INGEST"
    created = dev_client.post(f"/api/cases/{case}/report", headers=headers,
                              json={"consent": True})
    assert created.status_code == 201
    pdf = dev_client.get(f"/api/cases/{case}/report", headers=headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    health = dev_client.get("/health").json()
    assert health["database"] == "ok" and health["storage"] == "local"
    assert health["anchoring"] == "disabled"


# ---- CLI ----------------------------------------------------------------------------------
def test_cli_create_admin_and_has_admin(dev_client, monkeypatch, capsys):
    from app import cli

    answers = iter(["password123", "a-strong-admin-passphrase", "a-strong-admin-passphrase"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": next(answers))
    assert cli.main(["has-admin"]) == 1
    assert cli.main(["create-admin", "--email", "Ops@Example.org"]) == 0
    assert "too common" in capsys.readouterr().out  # the weak first try was refused
    assert cli.main(["has-admin"]) == 0
    login = dev_client.post("/api/auth/login", json={"email": "ops@example.org",
                                                     "password": "a-strong-admin-passphrase"})
    assert login.status_code == 200 and login.json()["user"]["role"] == "admin"
