"""Evidence Summarizer (Section 15, FYP-1): the SLM's case summary role.

Output shape: docs/interfaces.md, section 3 (SLM case summary).

How the input is built
  Code writes every fact it already knows (item numbers, dates, file kinds, labels, confidences,
  classifier names, Doxxing match TYPES, forensics verdicts and notes). The model sees the OCR text
  only after phone numbers, CNICs and e-mail addresses have been masked, and only between
  untrusted() markers. The model is asked for narrative text and a list of missing information.

Guardrails (check_output)
  The FYP-1 spike showed the model inventing numbers and stating labels as fact, so every answer
  is checked by code before it is shown: no digit sequence that is not in the input, no personal
  identifiers, no "is a threat" style wording, at most 150 words. A summary that fails any check is
  never returned; the result is status "failed" with summary null.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Callable, Optional

from sqlalchemy import select

from app.database.orm import EvidenceRow
from app.services.doxxing import detect_doxxing, find_identifiers
from app.services.slm_client import SLMClient, SLMError, SLMUnavailable
from app.services.slm_roles import (
    UNTRUSTED_NOTE, Role, RoleOutputError, register_role, run_role, untrusted,
)
from app.services.timeline import iso_utc

SCHEMA_VERSION = "1.0"
PROMPT_VERSION = "summarizer-v1"
DISCLAIMER = "Automatically generated summary; check it against the evidence before use."

MAX_ITEMS = 10
OCR_CHARS = 600
MAX_SUMMARY_WORDS = 150

_MASKS = {"phone_number": "[phone number]", "cnic": "[CNIC]", "email": "[e-mail]"}
_IMAGE_EXTENSIONS = frozenset(
    {"png", "jpg", "jpeg", "webp", "gif", "bmp", "heic", "heif", "tif", "tiff"})

SYSTEM_PROMPT = (
    "You summarise evidence for a human reviewer of a cyberbullying case. "
    "Use only facts stated in the EVIDENCE. Never guess names, dates or motives. "
    "Labels come from automated tools: write \"classified as\", never \"is\" "
    "(write \"Item 1 was classified as Harassment\", not \"Item 1 is harassment\"). "
    "Never repeat phone numbers, CNIC numbers, e-mail addresses or home addresses. "
    + UNTRUSTED_NOTE
)

TEMPLATE = (
    "EVIDENCE\n"
    "{evidence}\n"
    "END OF EVIDENCE\n\n"
    "Answer with exactly these two headings, in this order, and nothing else:\n"
    "SUMMARY: 2 to 4 sentences, at most 120 words, stating only facts from the EVIDENCE.\n"
    "MISSING INFORMATION: information a reviewer would need that the EVIDENCE does not give, "
    "one item per line, each line starting with \"- \". If nothing is missing, write \"- None\"."
)

SUMMARIZER = register_role(Role(
    name="evidence_summarizer",
    version=PROMPT_VERSION,
    system=SYSTEM_PROMPT,
    template=TEMPLATE,
    headings=("SUMMARY", "MISSING INFORMATION"),
    max_tokens=220,
))


# ---- input -----------------------------------------------------------------------------------

def _mask_identifiers(text: str) -> str:
    """Replace phone numbers, CNICs and e-mail addresses with placeholders (spans from doxxing)."""
    for match in sorted(find_identifiers(text), key=lambda m: m.start, reverse=True):
        mask = _MASKS.get(match.match_type)
        if mask is not None:
            text = text[:match.start] + mask + text[match.end:]
    return text


def _upload_date(moment: datetime) -> str:
    if moment.tzinfo is None:  # SQLite returns naive datetimes; they are stored as UTC
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d")


def _file_kind(extension: str) -> str:
    if extension in _IMAGE_EXTENSIONS:
        return "image"
    if extension == "pdf":
        return "PDF document"
    if extension == "txt":
        return "text file"
    return f"{extension} file"


def _load(pipeline, case_id: str, subject: str, kind: str) -> Optional[dict]:
    try:
        return pipeline.load_result(case_id, subject, kind)
    except LookupError:
        return None


def _ocr_text(pipeline, case_id: str, row: EvidenceRow) -> str:
    if not row.cid_extracted_text:
        return ""
    try:
        return pipeline.load_object(case_id, row.evidence_id, "ocr_text").decode("utf-8")
    except LookupError:
        return ""


def _classification_lines(result: Optional[dict]) -> list:
    if result is None:
        return ["Classification: not run."]
    if result.get("status") != "ok" or result.get("label") is None:
        return ["Classification: skipped (no usable text)."]
    classifier = (result.get("model") or {}).get("name") or "an unnamed classifier"
    line = f"Classified as {result['label']} by {classifier}"
    confidence = result.get("confidence")
    if isinstance(confidence, (int, float)):
        line += f", confidence {confidence:.2f}"
    lines = [line + "."]
    if result.get("low_confidence"):
        lines.append("Classification is low confidence, needs human review.")
    types = (result.get("doxxing") or {}).get("match_types") or []
    if types:
        lines.append("Personal identifier types detected: "
                     + ", ".join(t.replace("_", " ") for t in types) + ".")
    else:
        lines.append("Personal identifier types detected: none.")
    return lines


def _forensics_lines(result: Optional[dict], numbers: dict) -> list:
    if result is None:
        return ["Forensics: not run."]
    lines = []
    for match in result.get("similar_evidence") or []:
        other = numbers.get(match.get("evidence_id"))
        target = f"Item {other}" if other else "an item not in this list"
        if match.get("verdict") == "near_duplicate":
            lines.append(f"Forensics: near-duplicate of {target}.")
        elif match.get("verdict") == "possibly_related":
            lines.append(f"Forensics: possibly related to {target}.")
    if not lines:
        lines.append("Forensics: no similar evidence in this case.")
    if result.get("ela") is None:
        lines.append("Error level analysis: not applicable.")
    else:
        lines.append("Error level analysis: run.")
    for note in result.get("notes") or []:
        lines.append(f"Forensics note: {note}")
    return lines


def _evidence_rows(pipeline, case_id: str) -> list:
    # EvidencePipeline has no public listing; this is the same query the report builder uses.
    return pipeline._s.execute(
        select(EvidenceRow).where(EvidenceRow.case_id == case_id)
        .order_by(EvidenceRow.created_at, EvidenceRow.evidence_id)
    ).scalars().all()


def _build(pipeline, case_id: str):
    """(evidence_text, evidence_ids, code-written missing_info notes)."""
    case_id = pipeline.cases.get_case(case_id).case_id
    rows = _evidence_rows(pipeline, case_id)
    if not rows:
        return "", [], []
    numbers = {row.evidence_id: n for n, row in enumerate(rows, start=1)}
    shown = rows[-MAX_ITEMS:]
    left_out = len(rows) - len(shown)

    blocks = [f"Evidence items in this case: {len(rows)}."]
    notes = []
    if left_out:
        first = numbers[shown[0].evidence_id]
        blocks[0] += f" Only the {len(shown)} most recent (Items {first} to {len(rows)}) are given."
        notes.append(f"{left_out} earlier evidence item{'s were' if left_out > 1 else ' was'} "
                     f"left out of the summary input (limit {MAX_ITEMS}).")

    for row in shown:
        lines = [f"Item {numbers[row.evidence_id]}: {_file_kind(row.extension)}, "
                 f"uploaded {_upload_date(row.created_at)}"]
        text = _ocr_text(pipeline, case_id, row)
        if text.strip():
            masked = _mask_identifiers(text)
            lines.append("Text:")
            lines.append(untrusted(masked[:OCR_CHARS]))
            if len(masked) > OCR_CHARS:
                lines.append(f"(text shortened to the first {OCR_CHARS} characters)")
        else:
            lines.append("Text: (no readable text)")
        lines += _classification_lines(_load(pipeline, case_id, row.evidence_id,
                                             "classification"))
        lines += _forensics_lines(_load(pipeline, case_id, row.evidence_id, "forensics"),
                                  numbers)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks), [row.evidence_id for row in shown], notes


def build_summary_input(pipeline, case_id: str) -> tuple:
    """Return (evidence_text, evidence_ids) for the case, written by code from stored results."""
    evidence_text, evidence_ids, _ = _build(pipeline, case_id)
    return evidence_text, evidence_ids


# ---- guardrails ------------------------------------------------------------------------------

_LABEL_AS_FACT = re.compile(
    r"\b(?:is|are)\s+(?:an?\s+)?(?:threats?|harassment|hate[\s_-]?speech)\b", re.IGNORECASE)


def _numbers(text: str) -> set:
    return {tok.lstrip("0") or "0" for tok in re.findall(r"\d+", text)}


def check_output(sections: dict, evidence_text: str) -> list:
    """Problems with the model's answer; an empty list means it may be shown."""
    summary = sections.get("SUMMARY", "")
    missing = sections.get("MISSING INFORMATION", "")
    problems = []
    if not summary.strip():
        problems.append("summary is empty")
    if _numbers(summary) - _numbers(evidence_text):
        problems.append("number not in the evidence")
    if detect_doxxing(summary)["detected"] or detect_doxxing(missing)["detected"]:
        problems.append("personal identifier in the output")
    if _LABEL_AS_FACT.search(summary) or _LABEL_AS_FACT.search(missing):
        problems.append("automated label stated as fact")
    if len(summary.split()) > MAX_SUMMARY_WORDS:
        problems.append(f"summary longer than {MAX_SUMMARY_WORDS} words")
    return problems


# ---- result ----------------------------------------------------------------------------------

def _quantisation(model_tag: str) -> Optional[str]:
    """'phi4-mini:3.8b-q4_K_M' -> 'q4'; None if the tag names no quantisation."""
    m = re.search(r"(?:^|[:\-_.])(q\d+)(?:_[a-z0-9]+)*$", model_tag.lower())
    return m.group(1) if m else None


def model_info(model_tag: str) -> dict:
    """The section 3 ``model`` object for a model tag."""
    return {"name": model_tag, "quantisation": _quantisation(model_tag),
            "prompt_version": PROMPT_VERSION}


def _parse_missing(text: str, raw: str) -> list:
    items: list = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("- ") or line == "-":
            items.append(line[1:].strip())
        elif items:
            items[-1] = f"{items[-1]} {line}"
        else:
            raise RoleOutputError("missing information is not a '- ' list", raw)
    return [i for i in items if i and i.rstrip(".").lower() != "none"]


def summarize_case(pipeline, case_id: str, client: SLMClient,
                   clock: Optional[Callable[[], int]] = None) -> dict:
    """Generate the case summary (docs/interfaces.md section 3). Records it only when ready."""
    case_id = pipeline.cases.get_case(case_id).case_id
    now_ms = (clock or (lambda: int(time.time() * 1000)))()
    evidence_text, evidence_ids, notes = _build(pipeline, case_id)

    result = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "status": "failed",
        "summary": None,
        "evidence_used": evidence_ids,
        "missing_info": [],
        "language": "en",
        "model": model_info(client.model),
        "generated_at": iso_utc(now_ms),
        "error": None,
        "disclaimer": DISCLAIMER,
    }
    if not evidence_ids:
        result["error"] = "case has no evidence"
        return result

    try:
        run = run_role(client, SUMMARIZER, evidence=evidence_text)
        missing = _parse_missing(run.sections["MISSING INFORMATION"], run.raw_text)
    except RoleOutputError:
        result["error"] = "model output had the wrong format"
        return result
    except SLMUnavailable:
        result["error"] = "model unavailable"
        return result
    except SLMError:
        result["error"] = "model returned an unusable answer"
        return result

    problems = check_output(run.sections, evidence_text)
    if problems:
        result["error"] = "guardrail: " + "; ".join(problems)
        return result

    result.update(status="ready", summary=run.sections["SUMMARY"],
                  missing_info=notes + missing)
    pipeline.record_summary(case_id, result)
    return result
