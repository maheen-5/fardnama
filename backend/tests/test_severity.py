"""Tests for severity scoring (Section 8): rules, edge cases from the team review, persistence."""
import pytest
from sqlalchemy import select

from app.database.orm import CaseSeverityRow
from app.services.severity import (
    ItemFinding,
    SeverityService,
    finding_from_result,
    score_case,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 40


def f(i, label="Neutral", dox=False, low=False, status="ok", conf=0.9):
    return ItemFinding(
        evidence_id=f"ev{i}", status=status, label=label,
        confidence=None if label is None else conf, low_confidence=low, doxxing_detected=dox,
        match_types=("phone_number",) if dox else (),
    )


# ---- item levels and the base level ---------------------------------------------------------
@pytest.mark.parametrize(
    "label,level", [("Harassment", "Low"), ("Hate_speech", "Medium"), ("Threat", "High")])
def test_single_item_level(label, level):
    r = score_case([f(1, label)])
    assert (r.level, r.status, r.provisional, r.factors) == (level, "assessed", False, [])


def test_hate_speech_is_a_known_label_not_unknown():
    r = score_case([f(1, "Hate_speech")])
    assert r.review == [] and r.level == "Medium"


def test_case_level_is_the_highest_item():
    assert score_case([f(1, "Harassment"), f(2, "Hate_speech")]).level == "High"  # + escalation
    assert score_case([f(1, "Threat"), f(2, "Harassment")]).level == "High"      # no escalation


def test_neutral_only_gives_no_level():
    r = score_case([f(1), f(2)])
    assert r.level is None and r.status == "no_indicators" and not r.provisional


# ---- doxxing -----------------------------------------------------------------------------------
def test_phone_number_in_neutral_message_never_raises_anything():
    r = score_case([f(1, "Neutral", dox=True)])
    assert r.level is None and r.status == "no_indicators"
    assert [n["code"] for n in r.notes] == ["DOXXING_REVIEW"]
    assert r.notes[0]["match_types"] == ["phone_number"]


def test_neutral_with_doxxing_does_not_raise_a_real_item():
    r = score_case([f(1, "Harassment"), f(2, "Neutral", dox=True)])
    assert r.level == "Low" and r.factors == []


def test_confident_threat_plus_doxxing_is_critical():
    r = score_case([f(1, "Threat", dox=True)])
    assert r.level == "Critical" and r.factors == ["DOXXING"]


def test_harassment_with_doxxing_goes_up_one_level_only():
    assert score_case([f(1, "Harassment", dox=True)]).level == "Medium"


def test_doxxing_on_a_low_confidence_item_does_not_count():
    r = score_case([f(1, "Threat", dox=True, low=True)])
    assert r.level is None and r.status == "needs_review"


# ---- repetition and escalation ---------------------------------------------------------------
def test_two_items_do_not_count_as_repetition():
    assert score_case([f(1, "Harassment"), f(2, "Harassment")]).level == "Low"


def test_three_items_count_as_repetition():
    r = score_case([f(i, "Harassment") for i in range(3)])
    assert r.level == "Medium" and r.factors == ["REPETITION"]


def test_repeated_threats_are_critical():
    assert score_case([f(i, "Threat") for i in range(3)]).level == "Critical"


def test_escalation_needs_a_later_more_severe_item():
    up = score_case([f(1, "Harassment"), f(2, "Threat")])
    down = score_case([f(1, "Threat"), f(2, "Harassment")])
    assert up.factors == ["ESCALATION"] and up.level == "Critical"
    assert down.factors == [] and down.level == "High"


def test_cap_at_critical():
    r = score_case([f(1, "Harassment"), f(2, "Hate_speech"), f(3, "Threat", dox=True)])
    assert r.level == "Critical" and r.factors == ["DOXXING", "REPETITION", "ESCALATION"]


# ---- confidence, review, provisional --------------------------------------------------------
def test_low_confidence_item_goes_to_review_and_does_not_set_level():
    r = score_case([f(1, "Threat", low=True, conf=0.4)])
    assert r.level is None and r.status == "needs_review"
    assert r.review[0]["reason"] == "LOW_CONFIDENCE" and r.provisional
    assert r.possible_level == "High"


def test_case_is_provisional_when_review_could_change_the_level():
    r = score_case([f(1, "Harassment"), f(2, "Threat", low=True)])
    assert (r.level, r.provisional, r.possible_level) == ("Low", True, "Critical")


def test_not_provisional_when_review_item_cannot_change_level():
    r = score_case([f(1, "Threat"), f(2, "Harassment", low=True)])
    assert r.level == "High" and not r.provisional and len(r.review) == 1


def test_flag_is_used_not_a_hardcoded_threshold():
    # 0.45 with low_confidence False (a different configured threshold) still counts.
    assert score_case([f(1, "Threat", conf=0.45, low=False)]).level == "High"
    # 0.95 flagged low (a stricter threshold) goes to review.
    assert score_case([f(1, "Threat", conf=0.95, low=True)]).level is None


def test_unknown_label_goes_to_review():
    for label in ("Abuse", "Insult", "Doxxing", "Hate"):
        r = score_case([f(1, label)])
        assert r.level is None and r.review[0]["reason"] == "UNKNOWN_LABEL"


# ---- skipped / incomplete -------------------------------------------------------------------
def test_empty_text_item_is_skipped_not_neutral():
    r = score_case([f(1, None, status="skipped_empty_text"), f(2, "Harassment")])
    assert r.level == "Low" and r.skipped[0]["reason"] == "no readable text found"


def test_unclassified_item_marks_the_case_provisional():
    r = score_case([f(1, "Threat"), f(2, None, status="not_classified")])
    assert r.level == "High" and r.provisional
    assert any("not been classified" in line for line in r.rationale)


def test_only_unclassified_items_is_incomplete():
    assert score_case([f(1, None, status="not_classified")]).status == "incomplete"


def test_empty_case():
    assert score_case([]).status == "no_indicators"


# ---- results ---------------------------------------------------------------------------------
def test_finding_from_result_reads_interface_shape():
    result = {"status": "ok", "label": "Threat", "confidence": 0.9, "low_confidence": False,
              "doxxing": {"detected": True, "match_types": ["cnic"]}}
    got = finding_from_result("e", result)
    assert (got.label, got.doxxing_detected, got.match_types) == ("Threat", True, ("cnic",))
    skipped = finding_from_result("e", {"status": "skipped_empty_text", "label": None,
                                        "confidence": None, "low_confidence": False,
                                        "doxxing": {"detected": False, "match_types": []}})
    assert skipped.status == "skipped_empty_text" and skipped.label is None
    assert finding_from_result("e", None).status == "not_classified"


def test_assessment_holds_no_text_or_identifier_values():
    d = score_case([f(1, "Threat", dox=True)]).to_dict("2026-12-05T00:00:00Z")
    assert set(d["counted_items"][0]) == {"evidence_id", "label", "item_level"}
    assert d["disclaimer"] and d["limits"] and d["rules_version"] == "1.0"


# ---- service: storage, encryption, ledger, deletion --------------------------------------------
def classification(label, dox=False, low=False, conf=0.9):
    types = ["phone_number"] if dox else []
    return {"schema_version": "1.0", "status": "ok", "label": label, "confidence": conf,
            "low_confidence": low, "doxxing": {"detected": dox, "match_types": types}}


def make_case(pipeline, results):
    case = pipeline.create_case()
    ids = []
    for n, res in enumerate(results):
        ev = pipeline.ingest(case.case_id, PNG + bytes([n]), "png").evidence_id
        if res is not None:
            pipeline.record_result(case.case_id, ev, "CLASSIFY", res)
        ids.append(ev)
    return case, ids


def test_service_assess_stores_level_and_encrypted_rationale(pipeline, session):
    case, ids = make_case(pipeline, [classification("Threat", dox=True)])
    out = SeverityService(session, pipeline, clock=lambda: 1_700_000_000_000).assess(case.case_id)
    assert out["level"] == "Critical" and out["checks"]["ledger_verified"] is True
    row = session.get(CaseSeverityRow, case.case_id)
    assert (row.level, row.status, row.provisional) == ("Critical", "assessed", False)
    assert not hasattr(row, "rationale")
    assert SeverityService(session, pipeline).get(case.case_id) == out


def test_service_reassess_replaces_the_level(pipeline, session):
    case, ids = make_case(pipeline, [classification("Harassment")])
    svc = SeverityService(session, pipeline)
    assert svc.assess(case.case_id)["level"] == "Low"
    ev = pipeline.ingest(case.case_id, PNG + b"zz", "png").evidence_id
    pipeline.record_result(case.case_id, ev, "CLASSIFY", classification("Threat"))
    assert svc.assess(case.case_id)["level"] == "Critical"  # escalation
    rows = session.execute(select(CaseSeverityRow)).scalars().all()
    assert len(rows) == 1 and rows[0].level == "Critical"


def test_service_item_without_classification_is_provisional(pipeline, session):
    case, _ = make_case(pipeline, [classification("Threat"), None])
    out = SeverityService(session, pipeline).assess(case.case_id)
    assert out["level"] == "High" and out["provisional"] is True


def test_service_get_before_assess_raises(pipeline, session):
    case, _ = make_case(pipeline, [classification("Threat")])
    with pytest.raises(LookupError):
        SeverityService(session, pipeline).get(case.case_id)


def test_delete_case_removes_severity_row(pipeline, session):
    case, _ = make_case(pipeline, [classification("Threat")])
    SeverityService(session, pipeline).assess(case.case_id)
    pipeline.delete_case(case.case_id)
    assert session.get(CaseSeverityRow, case.case_id) is None
