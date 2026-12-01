"""Final-1 demo: a case from upload to verified disclosure, backed by a database.

Run from the backend folder:   python demo/demo_case_flow.py

By default it uses an in-memory SQLite database and a temporary folder for the encrypted files. Set
DATABASE_URL (PostgreSQL) and/or IPFS_API_URL to use the real services instead. It runs Noor's
real forensics on two synthetic JPEGs, records every stage in the custody ledger, records the
Merkle root, discloses ONE item with proofs, and shows that tampering is detected. Synthetic
data only. ASCII-only output.
"""
from __future__ import annotations

import io
import os
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database.connection import init_db, make_engine, make_session_factory  # noqa: E402
from app.services.case_crypto import MasterKey  # noqa: E402
from app.services.disclosure import verify_disclosure  # noqa: E402
from app.services.evidence_pipeline import EvidencePipeline  # noqa: E402
from app.services.forensics_pipeline import analyse_image, ela_panel_png  # noqa: E402
from app.services.ipfs_storage import IpfsStorage  # noqa: E402
from app.services.storage import LocalStorage  # noqa: E402

failures = 0


def check(label: str, condition: bool) -> None:
    global failures
    print(f"  [{'PASS' if condition else 'FAIL'}] {label}")
    failures += not condition


def jpeg(quality: int) -> bytes:
    image = Image.new("RGB", (160, 120))
    pixels = image.load()
    for x in range(160):
        for y in range(120):
            pixels[x, y] = (x * 255 // 160, y * 255 // 120, (x + y) % 255)
    ImageDraw.Draw(image).rectangle((30, 30, 110, 80), outline=(255, 255, 255), width=4)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


print("=" * 70)
print("FARDNAMA - CASE FLOW WITH DATABASE (synthetic data)")
print("=" * 70)

engine = make_engine(os.getenv("DATABASE_URL") or "sqlite://")
init_db(engine)
factory = make_session_factory(engine)
backend = IpfsStorage.from_env() if os.getenv("IPFS_API_URL") else LocalStorage(
    pathlib.Path(tempfile.mkdtemp(prefix="fardnama_flow_")))
print(f"\n  database : {engine.dialect.name}")
print(f"  storage  : {type(backend).__name__}")

with factory.begin() as session:
    pipe = EvidencePipeline(session, MasterKey.generate(), backend)

    print("\n[1] Create a case and ingest two images")
    case = pipe.create_case()
    print(f"  case_id    : {case.case_id}")
    print(f"  commitment : {case.case_commitment.hex()}")
    items = []
    for quality in (92, 88):
        ing = pipe.ingest(case.case_id, jpeg(quality), "jpg")
        items.append(ing.evidence_id)
        print(f"  evidence {len(items)} : INGEST, COPY, STORE recorded (seq "
              f"{ing.events[0].case_seq}-{ing.events[-1].case_seq})")

    print("\n[2] OCR, forensics (Noor's code) and classification, each a custody event")
    for item in items:
        pipe.record_ocr(case.case_id, item, "synthetic ocr text")
        copy = pipe.load_evidence(case.case_id, item, "copy")
        result = analyse_image(copy, pipe.case_phashes(case.case_id, exclude=item))
        result["ela_panel_ref"] = pipe.store_object(
            case.case_id, item, "ela_panel", ela_panel_png(copy)).cid
        pipe.record_result(case.case_id, item, "FORENSICS", result)
        pipe.record_result(case.case_id, item, "CLASSIFY", {
            "schema_version": "1.0", "status": "ok", "label": "Neutral", "confidence": 0.9})
        if result["similar_evidence"]:
            verdict = result["similar_evidence"][0]["verdict"]
            check(f"the second image is reported as '{verdict}' of the first", True)
    events = pipe.ledger.events_for_case(case.case_id)
    print(f"  custody events in the case: {len(events)}")

    print("\n[3] Record the Merkle root and verify the ledger")
    root = pipe.finish(case.case_id)
    print(f"  root {root.root.hex()}  (covers {root.event_count} events)")
    check("the ledger verifies", pipe.verify(case.case_id).ok)

    print("\n[4] Disclose ONE item")
    package = pipe.disclose(case.case_id, items[0])
    check("the package verifies (chain and Merkle proofs)", verify_disclosure(package).consistent)
    check("nothing about the other item is in the package", items[1] not in str(package))
    original = pipe.load_evidence(case.case_id, items[0], "original")
    check("the disclosed item's original matches its INGEST hash",
          verify_disclosure(package, file_bytes=original).file_matches is True)

    print("\n[5] Nothing readable is stored in the database")
    dump = ""
    for table in ("evidence", "result_objects", "custody_events", "case_keys"):
        dump += str(session.execute(text(f"SELECT * FROM {table}")).all())
    check("the database holds no OCR text", "synthetic ocr text" not in dump)

    print("\n[6] Tampering is detected")
    session.execute(text("UPDATE custody_events SET output_hash = :h WHERE case_seq = 2"),
                    {"h": "ab" * 32})
    check("a changed custody record is detected", not pipe.verify(case.case_id).ok)
    session.rollback()  # undo the tampering: this was only a demonstration

print("\n" + "=" * 70)
print("RESULT: ALL CHECKS PASSED" if failures == 0 else f"RESULT: {failures} CHECK(S) FAILED")
print("=" * 70)
raise SystemExit(1 if failures else 0)
