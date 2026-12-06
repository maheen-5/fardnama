"""Check that an uploaded file's first bytes match the extension it claims.

Images are already decoded by Pillow. This covers the document types, so that a program or an
archive renamed to .pdf, .docx or .txt is refused. It looks only at the file signature and the
archive's file list, never at anything the uploader controls beyond the bytes themselves.
"""
from __future__ import annotations

import io
import zipfile

# Signatures of files that must never pass as plain text or as a PDF.
_BINARY_SIGNATURES = (
    b"MZ",                  # Windows program (exe, dll)
    b"\x7fELF",             # Linux program
    b"PK\x03\x04",          # zip, docx, jar, apk
    b"%PDF-",               # a real PDF is not a text note
    b"\xd0\xcf\x11\xe0",    # old Office or installer files
    b"\xca\xfe\xba\xbe",    # Java class or macOS universal binary
    b"\x1f\x8b",            # gzip
    b"Rar!",                # rar
    b"7z\xbc\xaf",          # 7-zip
    b"#!",                  # script with an interpreter line
)


def signature_matches(extension: str, content: bytes) -> bool:
    """True when the bytes are plausible for the extension; images are checked elsewhere."""
    if extension == ".pdf":
        return content[:1024].lstrip().startswith(b"%PDF-")
    if extension == ".docx":
        return _is_docx(content)
    if extension == ".txt":
        return not content.startswith(_BINARY_SIGNATURES)
    return True


def _is_docx(content: bytes) -> bool:
    if not content.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = set(archive.namelist())
    except (zipfile.BadZipFile, ValueError, OSError):
        return False
    return "[Content_Types].xml" in names and "word/document.xml" in names
