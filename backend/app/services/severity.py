"""Severity assessment of a case (Section 8, requirement FR8).

Input: the classification result of every evidence item (docs/interfaces.md, section 1).
Output: ONE level per case (Low, Medium, High, Critical) plus a plain-language rationale, as in the
SDS ``SeverityAssessment`` (case_id, level, rationale). The level is guidance for a human reviewer,
not a finding.

Rules (rules version 1.0, see docs/severity-rules.md for the evidence behind them)::

    item level      Harassment = Low, Hate_speech = Medium, Threat = High. Neutral counts 0.
    confidence      Only gates. A result with ``low_confidence`` true does NOT set the level; it
                    goes to human review (a score is a probability, not a severity).
    base level      the highest item level among the counted items.
    raise one level for each factor present (at most once each):
        doxxing      a counted item (confident, non-Neutral) also has doxxing.detected == true
        repetition   3 or more counted items
        escalation   a later counted item is more severe than an earlier one
    cap             Critical.
    Neutral + doxxing never changes the level; it only adds a DOXXING_REVIEW note.
    provisional     if the review items could change the level, the case shows the level without
                    them, marked "provisional", and the level it could reach.

Nothing here reads the evidence text, only labels, flags and counts, so no personal data enters
the assessment. Thresholds (3 items, escalation) are team decisions, not values taken from a study.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Mapping, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.orm import CaseSeverityRow, EvidenceRow
from app.services.custody_payload import canonical_json

RULES_VERSION = "1.0"
SCHEMA_VERSION = "1.0"

LEVELS = ("Low", "Medium", "High", "Critical")
ITEM_LEVEL = {"Harassment": "Low", "Hate_speech": "Medium", "Threat": "High"}
KNOWN_LABELS = frozenset(ITEM_LEVEL) | {"Neutral"}
REPETITION_MIN_ITEMS = 3

DISCLAIMER = (
    "Automated indicator for a human reviewer; not a finding. It does not measure power "
    "imbalance, context, or coded and slang language."
)
LIMITS = (
    "Power imbalance, anonymity and context cannot be measured automatically.",
    "The classifier can miss coded language and local slang.",
    "Blackmail and sexual content are not separate classifier labels.",
)

FACTOR_TEXT = {
    "DOXXING": "Personal identifiers (phone, CNIC, email or address) were found in an item that "
               "is also classified as abusive. Raised by one level.",
    "REPETITION": "Three or more abusive items are in this case. Raised by one level.",
    "ESCALATION": "A later item is more severe than an earlier one. Raised by one level.",
}


def _rank(level: str) -> int:
    return LEVELS.index(level)


@dataclass(frozen=True)
class ItemFinding:
    """What severity needs from one evidence item (never the text itself)."""

    evidence_id: str
    status: str = "ok"                    # "ok", "skipped_empty_text" or "not_classified"
    label: Optional[str] = None
    confidence: Optional[float] = None
    low_confidence: bool = False
    doxxing_detected: bool = False
    match_types: tuple = ()


def finding_from_result(evidence_id: str, result: Optional[Mapping]) -> ItemFinding:
    """Build a finding from a classification result. ``None`` means no result was stored."""
    if result is None:
        return ItemFinding(evidence_id, status="not_classified")
    doxxing = result.get("doxxing") or {}
    return ItemFinding(
        evidence_id=evidence_id,
        status=str(result.get("status") or "ok"),
        label=result.get("label"),
        confidence=result.get("confidence"),
        low_confidence=bool(result.get("low_confidence")),
        doxxing_detected=bool(doxxing.get("detected")),
        match_types=tuple(doxxing.get("match_types") or ()),
    )


@dataclass
class SeverityResult:
    level: Optional[str]                  # None when nothing counted yet
    status: str                           # assessed | needs_review | no_indicators | incomplete
    provisional: bool = False
    possible_level: Optional[str] = None  # level the review items could lead to
    factors: list = field(default_factory=list)
    counted: list = field(default_factory=list)
    review: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    rationale: list = field(default_factory=list)

    def to_dict(self, created_at: str, checks: Optional[Mapping] = None) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "rules_version": RULES_VERSION,
            "level": self.level,
            "status": self.status,
            "provisional": self.provisional,
            "possible_level": self.possible_level,
            "factors": list(self.factors),
            "counted_items": list(self.counted),
            "review_items": list(self.review),
            "skipped_items": list(self.skipped),
            "notes": list(self.notes),
            "rationale": list(self.rationale),
            "checks": dict(checks) if checks else None,
            "limits": list(LIMITS),
            "created_at": created_at,
            "disclaimer": DISCLAIMER,
        }


def _level_of(items: Sequence[ItemFinding]) -> tuple[Optional[str], list]:
    """Level and factors for items that count (confident, non-Neutral, known label)."""
    if not items:
        return None, []
    base = max(_rank(ITEM_LEVEL[i.label]) for i in items)
    factors = []
    if any(i.doxxing_detected for i in items):
        factors.append("DOXXING")
    if len(items) >= REPETITION_MIN_ITEMS:
        factors.append("REPETITION")
    ranks = [_rank(ITEM_LEVEL[i.label]) for i in items]
    if any(later > earlier for n, earlier in enumerate(ranks) for later in ranks[n + 1:]):
        factors.append("ESCALATION")
    return LEVELS[min(base + len(factors), len(LEVELS) - 1)], factors


def score_case(findings: Sequence[ItemFinding]) -> SeverityResult:
    """Apply the rules to the findings, which must already be in the order the items were added."""
    counted, review, skipped, notes = [], [], [], []
    for f in findings:
        if f.status != "ok" or f.label is None:
            skipped.append({"evidence_id": f.evidence_id, "reason": (
                "no classification result yet" if f.status == "not_classified"
                else "no readable text found")})
        elif f.label not in KNOWN_LABELS:
            review.append({"evidence_id": f.evidence_id, "reason": "UNKNOWN_LABEL",
                           "label": f.label})
        elif f.low_confidence:
            review.append({"evidence_id": f.evidence_id, "reason": "LOW_CONFIDENCE",
                           "label": f.label, "doxxing": f.doxxing_detected})
        elif f.label == "Neutral":
            if f.doxxing_detected:
                notes.append({"evidence_id": f.evidence_id, "code": "DOXXING_REVIEW",
                              "text": "A personal identifier was found in an item classified as "
                                      "Neutral. Severity is not raised; please check the context.",
                              "match_types": list(f.match_types)})
        else:
            counted.append(f)

    level, factors = _level_of(counted)
    # Review items that carry a real label could change the outcome: try them in.
    candidates = [f for f in findings
                  if f.status == "ok" and f.label in ITEM_LEVEL
                  and (f in counted or any(r["evidence_id"] == f.evidence_id
                                           and r["reason"] == "LOW_CONFIDENCE" for r in review))]
    possible, _ = _level_of(candidates)
    provisional = bool(review) and possible != level
    incomplete = any(s["reason"] == "no classification result yet" for s in skipped)

    result = SeverityResult(
        level=level, status="assessed", provisional=provisional,
        possible_level=possible if provisional else None,
        factors=factors, review=review, skipped=skipped, notes=notes,
        counted=[{"evidence_id": f.evidence_id, "label": f.label,
                  "item_level": ITEM_LEVEL[f.label]} for f in counted],
    )
    if level is None:
        result.status = "needs_review" if review else "no_indicators"
    if incomplete:
        result.status = "incomplete" if level is None else result.status
        result.provisional = True
    result.rationale = _rationale(result, incomplete)
    return result


def _rationale(r: SeverityResult, incomplete: bool) -> list:
    lines = []
    if r.level is None:
        lines.append("No item was classified as abusive with enough confidence to set a level.")
    else:
        top = max(r.counted, key=lambda c: _rank(c["item_level"]))
        lines.append(
            f"Strongest item: {top['label']} ({top['item_level']}). "
            f"{len(r.counted)} abusive item(s) counted.")
        for code in r.factors:
            lines.append(FACTOR_TEXT[code])
        lines.append(f"Resulting level: {r.level}.")
    if r.review:
        lines.append(f"{len(r.review)} item(s) have a low-confidence or unrecognised label and "
                     "need human review; they do not set the level.")
    if r.provisional and r.possible_level:
        lines.append(f"Provisional: after review the level could be {r.possible_level}.")
    elif r.provisional and r.level is None and r.review:
        lines.append("Provisional: after review the case could have a level.")
    if incomplete:
        lines.append("Some items have not been classified yet, so this level may change.")
    for n in r.notes:
        lines.append(n["text"])
    return lines


class SeverityService:
    """Reads the stored classification results of a case, scores it and stores the assessment.

    The rationale is stored encrypted (derived result, kind ``severity``); the database keeps only
    the level and status, as the other derived results do (ADR-001 section 10).
    """

    def __init__(self, session: Session, pipeline, clock: Optional[Callable[[], int]] = None):
        self._s = session
        self._pipeline = pipeline
        self._clock = clock or (lambda: int(time.time() * 1000))

    def _findings(self, case_id: str) -> list:
        rows = self._s.execute(
            select(EvidenceRow).where(EvidenceRow.case_id == case_id)
            .order_by(EvidenceRow.created_at, EvidenceRow.evidence_id)
        ).scalars().all()
        out = []
        for row in rows:
            try:
                result = self._pipeline.load_result(case_id, row.evidence_id, "classification")
            except LookupError:
                result = None
            out.append(finding_from_result(row.evidence_id, result))
        return out

    def assess(self, case_id: str) -> dict:
        info = self._pipeline.cases.get_case(case_id)
        case_id = info.case_id
        result = score_case(self._findings(case_id))
        ledger = self._pipeline.verify(case_id)
        now_ms = self._clock()
        payload = result.to_dict(
            created_at=datetime.fromtimestamp(now_ms / 1000, timezone.utc)
            .strftime("%Y-%m-%dT%H:%M:%SZ"),
            checks={"ledger_verified": bool(ledger.ok), "ledger_problems": len(ledger.problems)},
        )
        self._pipeline.store_object(case_id, case_id, "severity", canonical_json(payload))
        row = self._s.get(CaseSeverityRow, case_id)
        if row is None:
            row = CaseSeverityRow(case_id=case_id)
            self._s.add(row)
        row.level = payload["level"]
        row.status = payload["status"]
        row.provisional = payload["provisional"]
        row.possible_level = payload["possible_level"]
        row.rules_version = RULES_VERSION
        row.updated_ms = now_ms
        self._s.flush()
        return payload

    def get(self, case_id: str) -> dict:
        info = self._pipeline.cases.get_case(case_id)
        return self._pipeline.load_result(info.case_id, info.case_id, "severity")
