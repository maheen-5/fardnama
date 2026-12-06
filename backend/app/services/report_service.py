"""Generate a report for a case and record it (Section 9).

Builds the report data, renders the PDF, stores it encrypted, and appends the case-level REPORT
event to the custody log. The REPORT event's output hash is the SHA-256 of the PDF.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from app.services.evidence_pipeline import RecordedResult
from app.services.report_builder import build_report_data
from app.services.report_pdf import render_report_pdf


@dataclass(frozen=True)
class GeneratedReport:
    pdf: bytes
    data: dict
    recorded: RecordedResult


def generate_report(
    pipeline, session, case_id: str, include_text: bool = False,
    clock: Optional[Callable[[], int]] = None,
) -> GeneratedReport:
    data = build_report_data(pipeline, session, case_id, include_text=include_text, clock=clock)
    pdf = render_report_pdf(data)
    recorded = pipeline.record_report(data["case_id"], pdf)
    return GeneratedReport(pdf=pdf, data=data, recorded=recorded)


def load_latest_report(pipeline, case_id: str) -> bytes:
    """The latest stored PDF, decrypted and checked against its recorded hash."""
    info = pipeline.cases.get_case(case_id)
    return pipeline.load_object(info.case_id, info.case_id, "report")
