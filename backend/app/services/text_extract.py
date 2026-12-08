"""Text from document evidence (.txt, .docx, .pdf), so chat exports can be classified too.

Images are read by OCR (app/services/ocr.py); this module covers the document types the upload
endpoint accepts. The result is recorded exactly like OCR text (encrypted ``ocr_text`` object and
an OCR custody event) and then classified.

Safety limits
  * .pdf   text layer only (no OCR of scanned pages), at most ``MAX_PDF_PAGES`` pages, parsed
           with ``strict=False``. Encrypted or malformed files give no text, never an error.
  * .docx  paragraphs and table cells of the main document only. The archive was already checked
           by file_signature; python-docx reads the XML with a non-resolving parser.
  * all    the text is cut at ``MAX_CHARS`` characters.

``extract_document_text`` returns the text (possibly empty) and never raises for bad input: a
file that cannot be read is still evidence and is stored; it simply has no text to classify.
"""
from __future__ import annotations

import io
import logging
import os

logger = logging.getLogger(__name__)

DOCUMENT_EXTENSIONS = frozenset({".txt", ".docx", ".pdf"})
MAX_CHARS = int(os.getenv("FARDNAMA_EXTRACT_MAX_CHARS", "50000"))
MAX_PDF_PAGES = int(os.getenv("FARDNAMA_EXTRACT_MAX_PDF_PAGES", "50"))


def _cap(text: str) -> str:
    text = text.replace("\x00", "").strip()
    return text[:MAX_CHARS]


def decode_text(content: bytes) -> str:
    """UTF-8 (with or without a byte-order mark), else Latin-1, which accepts any byte."""
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("latin-1")


def _docx_text(content: bytes) -> str:
    import docx  # python-docx

    document = docx.Document(io.BytesIO(content))
    parts = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(dict.fromkeys(cells)))  # merged cells repeat
        if sum(len(p) for p in parts) > MAX_CHARS:
            break
    return "\n".join(parts)


def _pdf_text(content: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content), strict=False)
    if reader.is_encrypted:
        return ""
    parts, total = [], 0
    for page in reader.pages[:MAX_PDF_PAGES]:
        text = page.extract_text() or ""
        parts.append(text)
        total += len(text)
        if total > MAX_CHARS:
            break
    return "\n".join(parts)


def extract_document_text(extension: str, content: bytes) -> str:
    """Text of a .txt, .docx or .pdf file ("" when there is none or it cannot be read)."""
    extension = extension.lower()
    try:
        if extension == ".txt":
            return _cap(decode_text(content))
        if extension == ".docx":
            return _cap(_docx_text(content))
        if extension == ".pdf":
            return _cap(_pdf_text(content))
    except Exception as exc:  # malformed or hostile file: store it, but there is no text
        logger.warning("Could not read text from a %s file: %s", extension, type(exc).__name__)
        return ""
    raise ValueError(f"not a document type: {extension}")
