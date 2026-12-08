"""End-to-end pipeline: ingest (INGEST, COPY, STORE), results, disclosure and deletion."""
import uuid
from hashlib import sha256

import pytest
from sqlalchemy import select, text

from app.database.orm import Base, CaseKeyRow, CaseRow, CustodyEventRow, EvidenceRow
from app.services.case_crypto import DecryptionError, KeyDestroyedError
from app.services.case_ledger import LedgerError
from app.services.case_service import CaseNotFoundError
from app.services.custody_payload import canonical_json, output_hash
from app.services.disclosure import verify_disclosure
from app.services.evidence_pipeline import EvidencePipeline, make_working_copy
from app.services.storage import LocalStorage

RAW = b"\x89PNG synthetic screenshot bytes " * 20
RAW_TWO = b"\x89PNG a second synthetic screenshot " * 20
OCR_TEXT = "tum ne ye kya kiya? \u0622\u067e \u06a9\u0648 \u0646\u06c1\u06cc\u06ba"
FORENSICS = {
    "schema_version": "1.0", "image_sha256": "ab" * 32,
    "phash": {"value": "c3a1", "hash_bits": 256}, "similar_evidence": [], "ela": None,
    "ela_panel_ref": None, "notes": [], "created_at": "2026-11-09T11:00:00Z",
    "disclaimer": "indicator",
}
CLASSIFICATION = {
    "schema_version": "1.0", "status": "ok", "label": "Harassment", "confidence": 0.82,
}


def whole_database_as_text(session) -> str:
    """Every value of every table, as text, to prove no plaintext is stored."""
    pieces = []
    for table in Base.metadata.sorted_tables:
        for row in session.execute(select(table)).all():
            for value in row:
                if isinstance(value, (bytes, bytearray, memoryview)):
                    value = bytes(value)
                    pieces.append(value.hex())
                    pieces.append(value.decode("latin-1"))
                else:
                    pieces.append(str(value))
    return "\n".join(pieces)


@pytest.fixture()
def case(pipeline):
    return pipeline.create_case()


# ---- Ingest --------------------------------------------------------------------------------

def test_ingest_records_hashes_cids_and_three_custody_events(pipeline, case, session):
    result = pipeline.ingest(case.case_id, RAW, "PNG")
    assert result.sha256_original == sha256(RAW).hexdigest()
    assert result.sha256_copy == sha256(make_working_copy(RAW)).hexdigest()
    assert [e.stage for e in result.events] == ["INGEST", "COPY", "STORE"]
    row = session.get(EvidenceRow, result.evidence_id)
    assert row.extension == "png" and row.size_bytes == len(RAW)
    assert row.cid_original == result.cid_original and row.cid_copy == result.cid_copy


def test_custody_output_hashes_follow_the_adr(pipeline, case):
    result = pipeline.ingest(case.case_id, RAW, "png")
    ingest, copy, store = result.events
    assert ingest.output_hash == sha256(RAW).hexdigest()
    assert copy.output_hash == sha256(make_working_copy(RAW)).hexdigest()
    expected = sha256((result.cid_original + result.cid_copy).encode("utf-8")).hexdigest()
    assert store.output_hash == expected  # ADR: H(cid_original || cid_copy)


def test_the_working_copy_is_an_exact_byte_copy_with_its_own_hash(pipeline, case):
    result = pipeline.ingest(case.case_id, RAW, "png")
    assert pipeline.load_evidence(case.case_id, result.evidence_id, "copy") == RAW
    assert result.cid_original != result.cid_copy  # stored separately (different nonce and slot)


def test_the_original_round_trips_and_is_verified(pipeline, case):
    result = pipeline.ingest(case.case_id, RAW, "png")
    assert pipeline.load_evidence(case.case_id, result.evidence_id) == RAW


def test_stored_files_and_the_database_never_hold_plaintext(pipeline, case, session, tmp_path):
    result = pipeline.ingest(case.case_id, RAW, "png")
    pipeline.record_ocr(case.case_id, result.evidence_id, OCR_TEXT)
    pipeline.record_result(case.case_id, result.evidence_id, "FORENSICS", FORENSICS)
    pipeline.record_summary(case.case_id, {"summary": "a private summary of the case"})
    for path in tmp_path.iterdir():
        data = path.read_bytes()
        assert RAW[:30] not in data and OCR_TEXT.encode() not in data and b"Harassment" not in data
    dump = whole_database_as_text(session)
    assert RAW[:30].decode("latin-1") not in dump and RAW[:30].hex() not in dump
    assert "private summary" not in dump and OCR_TEXT not in dump and "tum ne ye" not in dump


def test_ingest_validates_input(pipeline, case):
    with pytest.raises(ValueError):
        pipeline.ingest(case.case_id, b"", "png")
    for bad in ("", "p/ng", "a" * 17, "../x"):
        with pytest.raises(ValueError):
            pipeline.ingest(case.case_id, RAW, bad)
    with pytest.raises(CaseNotFoundError):
        pipeline.ingest(str(uuid.uuid4()), RAW, "png")


def test_a_failed_ingest_leaves_nothing_pinned(session, kek, tmp_path, case):
    class FlakyBackend(LocalStorage):
        def __init__(self, folder):
            super().__init__(folder)
            self.saves, self.unpinned = 0, []

        def save(self, evidence_id, extension, data):
            self.saves += 1
            if self.saves == 2:
                raise OSError("disk full")
            return super().save(evidence_id, extension, data)

        def unpin(self, ref):
            self.unpinned.append(ref)

    backend = FlakyBackend(tmp_path / "flaky")
    flaky = EvidencePipeline(session, kek, backend)
    with pytest.raises(OSError):
        flaky.ingest(case.case_id, RAW, "png")
    assert len(backend.unpinned) == 1  # the first stored object was unpinned again


# ---- Derived results -----------------------------------------------------------------------

def test_ocr_text_is_stored_encrypted_and_recorded(pipeline, case, session):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    event = pipeline.record_ocr(case.case_id, item, OCR_TEXT)
    assert event.stage == "OCR" and event.output_hash == sha256(OCR_TEXT.encode()).hexdigest()
    assert pipeline.load_object(case.case_id, item, "ocr_text").decode() == OCR_TEXT
    row = session.get(EvidenceRow, item)
    assert row.ocr_status == "completed" and row.cid_extracted_text


def test_empty_ocr_text_is_recorded_as_empty(pipeline, case, session):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    pipeline.record_ocr(case.case_id, item, "  ")
    assert session.get(EvidenceRow, item).ocr_status == "no_text"


@pytest.mark.parametrize("stage,payload", [("FORENSICS", FORENSICS), ("CLASSIFY", CLASSIFICATION)])
def test_result_hash_matches_noors_canonical_rule(pipeline, case, stage, payload):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    recorded = pipeline.record_result(case.case_id, item, stage, payload)
    assert recorded.event.stage == stage
    assert recorded.event.output_hash == output_hash(payload).hex()  # docs/interfaces.md 0.4
    assert recorded.obj.sha256 == sha256(canonical_json(payload)).hexdigest()
    kind = "forensics" if stage == "FORENSICS" else "classification"
    assert pipeline.load_result(case.case_id, item, kind) == payload


def test_key_order_does_not_change_the_recorded_hash(pipeline, case):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    first = pipeline.record_result(case.case_id, item, "CLASSIFY", CLASSIFICATION)
    reordered = dict(reversed(list(CLASSIFICATION.items())))
    second = pipeline.record_result(case.case_id, item, "CLASSIFY", reordered)
    assert first.event.output_hash == second.event.output_hash


def test_the_latest_result_of_a_kind_is_loaded(pipeline, case):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    pipeline.record_result(case.case_id, item, "CLASSIFY", CLASSIFICATION)
    newer = dict(CLASSIFICATION, label="Threat")
    pipeline.record_result(case.case_id, item, "CLASSIFY", newer)
    assert pipeline.load_result(case.case_id, item, "classification")["label"] == "Threat"


def test_result_stages_and_subjects_are_validated(pipeline, case):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    with pytest.raises(ValueError):
        pipeline.record_result(case.case_id, item, "OCR", {"a": 1})
    with pytest.raises(LedgerError):
        pipeline.record_result(case.case_id, str(uuid.uuid4()), "CLASSIFY", CLASSIFICATION)
    with pytest.raises(ValueError):
        pipeline.store_object(case.case_id, item, "original", b"x")
    with pytest.raises(LookupError):
        pipeline.load_object(case.case_id, item, "summary")


def test_the_ela_panel_is_stored_encrypted_and_referenced_in_the_result(pipeline, case):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    panel = pipeline.store_object(case.case_id, item, "ela_panel", b"\x89PNG panel bytes")
    result = dict(FORENSICS, ela_panel_ref=panel.cid)  # the reference is part of the hashed result
    recorded = pipeline.record_result(case.case_id, item, "FORENSICS", result)
    assert recorded.event.output_hash == output_hash(result).hex()
    assert pipeline.load_object(case.case_id, item, "ela_panel") == b"\x89PNG panel bytes"


def test_case_phashes_feed_the_forensics_step(pipeline, case):
    first = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    second = pipeline.ingest(case.case_id, RAW_TWO, "png").evidence_id
    third = pipeline.ingest(case.case_id, RAW + b"!", "png").evidence_id  # never analysed
    pipeline.record_result(case.case_id, first, "FORENSICS", FORENSICS)
    other_forensics = dict(FORENSICS, phash={"value": "9f"})
    pipeline.record_result(case.case_id, second, "FORENSICS", other_forensics)
    assert pipeline.case_phashes(case.case_id) == [
        {"evidence_id": first, "phash": "c3a1"}, {"evidence_id": second, "phash": "9f"}]
    assert pipeline.case_phashes(case.case_id, exclude=second) == [
        {"evidence_id": first, "phash": "c3a1"}]
    assert third not in str(pipeline.case_phashes(case.case_id))


def test_case_phashes_never_cross_cases(pipeline, case):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    pipeline.record_result(case.case_id, item, "FORENSICS", FORENSICS)
    other = pipeline.create_case()
    assert pipeline.case_phashes(other.case_id) == []


def test_summary_and_report_are_case_level_events(pipeline, case):
    pipeline.ingest(case.case_id, RAW, "png")
    summary = pipeline.record_summary(case.case_id, {"summary": "short", "status": "ready"})
    report = pipeline.record_report(case.case_id, b"%PDF-1.4 synthetic report")
    assert summary.event.evidence_id == case.case_id == report.event.evidence_id
    assert report.event.prev_entry_hash == summary.event.entry_hash
    assert pipeline.load_result(case.case_id, case.case_id, "summary")["summary"] == "short"
    assert pipeline.load_object(case.case_id, case.case_id, "report").startswith(b"%PDF")
    assert pipeline.verify(case.case_id).ok


# ---- Whole flow: finish, disclose, verify, tamper ------------------------------------------

def full_flow(pipeline, case):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    other = pipeline.ingest(case.case_id, RAW_TWO, "png").evidence_id
    pipeline.record_ocr(case.case_id, item, OCR_TEXT)
    pipeline.record_result(case.case_id, item, "FORENSICS", FORENSICS)
    pipeline.record_result(case.case_id, item, "CLASSIFY", CLASSIFICATION)
    root = pipeline.finish(case.case_id)
    return item, other, root


def test_full_flow_discloses_and_verifies_one_item(pipeline, case):
    item, other, root = full_flow(pipeline, case)
    package = pipeline.disclose(case.case_id, item)
    result = verify_disclosure(
        package, file_bytes=RAW,
        anchor_check=lambda commitment, r: commitment == case.case_commitment and r == root.root)
    assert result.ok, result.reasons
    assert [e["stage"] for e in package["events"]] == [
        "INGEST", "COPY", "STORE", "OCR", "FORENSICS", "CLASSIFY"]
    assert other not in str(package)
    assert pipeline.verify(case.case_id).ok


def test_a_modified_stored_file_is_detected_on_retrieval(pipeline, case, tmp_path):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    for path in list(tmp_path.iterdir()):
        altered = bytearray(path.read_bytes())
        altered[30] ^= 0x01
        path.write_bytes(bytes(altered))
    with pytest.raises(DecryptionError):
        pipeline.load_evidence(case.case_id, item, "original")


def test_a_modified_database_record_is_detected(pipeline, case, session):
    full_flow(pipeline, case)
    session.execute(text("UPDATE custody_events SET output_hash = :h WHERE case_seq = 3"),
                    {"h": "ab" * 32})
    check = pipeline.verify(case.case_id)
    assert not check.ok and check.problems


def test_evidence_cannot_be_read_through_another_case(pipeline, case):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    other = pipeline.create_case()
    with pytest.raises(LookupError):
        pipeline.load_evidence(other.case_id, item)


# ---- Deletion ------------------------------------------------------------------------------

def test_deleting_a_case_shreds_unpins_and_removes_rows(session, kek, tmp_path):
    class Unpinning(LocalStorage):
        def __init__(self, folder):
            super().__init__(folder)
            self.unpinned = []

        def unpin(self, ref):
            self.unpinned.append(ref)

    backend = Unpinning(tmp_path / "store")
    pipe = EvidencePipeline(session, kek, backend)
    case = pipe.create_case()
    item = pipe.ingest(case.case_id, RAW, "png").evidence_id
    pipe.record_ocr(case.case_id, item, OCR_TEXT)
    pipe.record_result(case.case_id, item, "CLASSIFY", CLASSIFICATION)
    pipe.finish(case.case_id)
    stored_files = list((tmp_path / "store").iterdir())

    report = pipe.delete_case(case.case_id)
    # original, copy, OCR text and classification: the OCR CID is listed once, not twice
    assert len(report.cids) == 4 and sorted(backend.unpinned) == sorted(report.cids)
    assert report.unpin_failures == []
    for model in (CaseRow, CaseKeyRow, EvidenceRow, CustodyEventRow):
        assert session.execute(select(model)).scalars().all() == []
    assert all(f.exists() for f in stored_files)  # ciphertext remains, but is unreadable for good
    with pytest.raises(CaseNotFoundError):
        pipe.cases.get_case(case.case_id)


def test_a_shredded_case_can_never_be_decrypted(pipeline, case, session):
    item = pipeline.ingest(case.case_id, RAW, "png").evidence_id
    pipeline.cases.crypto.shred(case.case_id)
    with pytest.raises(KeyDestroyedError):
        pipeline.load_evidence(case.case_id, item)


# ---- Integration with Noor's forensics (Section 5) -----------------------------------------

def _jpeg(quality: int) -> bytes:
    import io

    from PIL import Image, ImageDraw
    image = Image.new("RGB", (160, 120))
    pixels = image.load()
    for x in range(160):
        for y in range(120):
            pixels[x, y] = (x * 255 // 160, y * 255 // 120, (x + y) % 255)
    ImageDraw.Draw(image).rectangle((30, 30, 110, 80), outline=(255, 255, 255), width=4)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def test_noors_forensics_runs_on_the_stored_copy_and_finds_the_near_duplicate(pipeline, case):
    from app.services.forensics_pipeline import analyse_image, custody_output_hash, ela_panel_png

    recorded = {}
    for name, quality in (("first", 92), ("second", 88)):
        item = pipeline.ingest(case.case_id, _jpeg(quality), "jpg").evidence_id
        working_copy = pipeline.load_evidence(case.case_id, item, "copy")
        result = analyse_image(working_copy, pipeline.case_phashes(case.case_id, exclude=item))
        panel = pipeline.store_object(case.case_id, item, "ela_panel", ela_panel_png(working_copy))
        result["ela_panel_ref"] = panel.cid
        saved = pipeline.record_result(case.case_id, item, "FORENSICS", result)
        assert saved.event.output_hash == custody_output_hash(result).hex()
        recorded[name] = (item, result)

    first_item, first = recorded["first"]
    second_item, second = recorded["second"]
    assert first["similar_evidence"] == [] and first["ela"] is not None
    assert [m["evidence_id"] for m in second["similar_evidence"]] == [first_item]
    assert second["similar_evidence"][0]["verdict"] == "near_duplicate"
    assert pipeline.load_object(case.case_id, second_item, "ela_panel")[:4] == b"\x89PNG"
    pipeline.finish(case.case_id)
    assert pipeline.verify(case.case_id).ok
