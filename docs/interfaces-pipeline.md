# FardNama: Interfaces Provided by Sections 1, 8 and 9

|                 |                                                                      |
|-----------------|----------------------------------------------------------------------|
| **Status**      | Proposed v1.0 (for review by Maheen and Noor)                        |
| **Owner**       | Zainab Waqas (Sections 1, 8, 9)                                      |
| **Reviewers**   | Maheen Ahmad, Muhammad Noor Ul Azeem                                 |
| **Used by**     | Section 11 (Flutter), Section 15 (SLM), the final report             |
| **Companion to**| `docs/interfaces.md` (Sections 5, 6/7 and 15). The rules in its section 0 apply here too. |

This file records the interfaces that Zainab's sections provide, in the same style as
`docs/interfaces.md`. It is a separate file so that it does not change the document Noor's PR #21
is editing. It also records one **amendment** to a decision in `docs/interfaces.md`.

---

## A. Amendment to decision 4 of `docs/interfaces.md` (Doxxing and severity)

`docs/interfaces.md`, section 4, decision 4 (approved 2026-11-29) says: *"doxxing.detected = true
raises severity by one level."* That wording is replaced by:

> Doxxing raises severity by **one level** only when the **same evidence item** has a confident,
> non-Neutral label and `doxxing.detected` is true. A Neutral item with `doxxing.detected` true
> never raises the level; it adds a `DOXXING_REVIEW` note so that a reviewer checks the context.

Why: the doxxing detector flags every phone number, CNIC, email or address it finds, including in
harmless messages. Raising severity on every flag would produce false alarms.

Approved by Maheen Ahmad and Noor Ul Azeem in the team chat on 2026-12-05. Rules and evidence:
`docs/severity-rules.md`.

---

## 1. Upload and case creation (Section 1)

`POST /api/evidence/upload`, multipart form:

| Field | Type | Meaning |
|-------|------|---------|
| `file` | file | The evidence. |
| `consent` | boolean | Must be `true`. |
| `case_id` | string, optional | UUID of an existing case. Omitted: a new case is created. |

What happens: the original and a working copy are stored encrypted with the case key; INGEST, COPY
and STORE are recorded in the custody ledger. For images the pipeline then records OCR, CLASSIFY and
FORENSICS. Severity is assessed for the case, the case's Merkle root is recorded and the ledger is
verified. Documents and text files are stored and recorded, but not classified.

### Response (201)

```json
{
  "case_id": "6f0e1c52-3c64-4c1b-9f3d-1e0d9b7a2c11",
  "evidence_id": "a41b7d3e-5a52-4b93-8b2c-0f3a9d6e7c10",
  "filename": "chat.png",
  "size_bytes": 48211,
  "sha256": "3b7d…90cc",
  "sha256_copy": "3b7d…90cc",
  "ocr_status": "completed",
  "extracted_text": "…",
  "classification": {
    "status": "ok", "label": "Threat", "confidence": 0.91, "low_confidence": false,
    "language": "roman_urdu", "doxxing_detected": false
  },
  "forensics": {"status": "ok", "phash": "c3a1…7f", "similar_evidence": 0, "ela_available": false},
  "severity": {"level": "High", "status": "assessed", "provisional": false},
  "ledger": {"events": 6, "root": "9f2c…e41a", "verified": true},
  "message": "Evidence stored encrypted and recorded in the custody ledger."
}
```

| Field | Notes |
|-------|-------|
| `sha256`, `sha256_copy` | SHA-256 of the exact uploaded bytes and of the working copy. Equal for FYP-1, because the working copy is an exact copy (it keeps the JPEG history that ELA needs). |
| `classification.status` | `ok`, `skipped_empty_text`, `unavailable` (the model is not installed; no CLASSIFY event is recorded) or `not_applicable` (not an image). |
| `forensics.status` | `ok`, `failed` or `not_applicable`. `ela_available` is true for JPEG only. |
| `severity` | `level` is `Low`, `Medium`, `High`, `Critical` or `null`. See section 2. |
| `ledger.verified` | `true` when the case's whole custody chain verifies after this upload. |

Earlier fields (`evidence_id`, `filename`, `size_bytes`, `sha256`, `ocr_status`, `extracted_text`)
are unchanged. `classification`, `forensics` and `ledger` are the same objects that section 1 and 2
of `docs/interfaces.md` describe, reduced to what a screen needs; the full results are stored,
encrypted, in the case.

Errors: 400 (consent missing, empty file, undecodable image), 404 (`case_id` given but unknown),
413 (file or image too large), 415 (type not allowed), 422 (`case_id` is not a UUID), 503 (OCR
unavailable, or the server has no database, master key or storage configured).

---

## 2. Severity result (Section 8)

Stored encrypted as the case's `severity` object and summarised in the database
(`case_severity`: `level`, `status`, `provisional`, `possible_level`, `rules_version`). Produced by
`SeverityService.assess(case_id)` and not a public endpoint in FYP-1. Rules: `docs/severity-rules.md`.

```json
{
  "schema_version": "1.0",
  "rules_version": "1.0",
  "level": "Critical",
  "status": "assessed",
  "provisional": false,
  "possible_level": null,
  "factors": ["DOXXING"],
  "counted_items": [{"evidence_id": "…", "label": "Threat", "item_level": "High"}],
  "review_items": [],
  "skipped_items": [],
  "notes": [],
  "rationale": ["Highest counted item: Threat (High).", "Raised one level for doxxing."],
  "checks": {"ledger_verified": true, "ledger_problems": 0},
  "limits": ["…"],
  "created_at": "2026-12-05T12:00:00Z",
  "disclaimer": "Guidance for a human reviewer; not a finding."
}
```

| Field | Type | Meaning |
|-------|------|---------|
| `level` | `Low`, `Medium`, `High`, `Critical` or `null` | `null` when no item counts. |
| `status` | `assessed`, `no_indicators`, `needs_review` or `incomplete` | `assessed`: a level was set. `no_indicators`: nothing abusive was found. `needs_review`: no level yet, only review items. `incomplete`: no level yet and some items have no classification (for example only documents were uploaded). |
| `provisional` | boolean | `true` when review or unclassified items could change the level. |
| `possible_level` | string or `null` | The level the case could reach if the review items count. |
| `factors` | list | Any of `DOXXING`, `REPETITION`, `ESCALATION`; each raises the level once. |
| `review_items` | list | Items sent to a human: `LOW_CONFIDENCE` or `UNKNOWN_LABEL`. |
| `skipped_items` | list | Items with no readable text, or no classification result yet. |
| `notes` | list | For example `DOXXING_REVIEW` on a Neutral item that carries an identifier. |

The result is an indicator for a human reviewer. Screens and reports keep the disclaimer.

---

## 3. Timeline and report (Section 9)

| Call | Purpose |
|------|---------|
| `GET /api/cases/{case_id}/timeline` | The case's custody events in order. |
| `POST /api/cases/{case_id}/report` | Build, store and record the PDF report. Body `{"consent": true, "include_text": false}`. |
| `GET /api/cases/{case_id}/report` | Download the latest stored PDF (`application/pdf`). |

### Timeline response (200)

```json
{
  "schema_version": "1.0",
  "case_id": "6f0e1c52-…",
  "entries": [
    {
      "position": 1, "timestamp": "2026-12-05T12:00:00Z", "case_level": false, "item_number": 1,
      "evidence_id": "a41b7d3e-…", "stage": "INGEST",
      "description": "Evidence received and the original file hashed (SHA-256)",
      "output_hash": "…", "entry_hash": "…"
    }
  ]
}
```

The timeline is built from the custody log only. It shows when evidence was **preserved and
processed**, not the dates inside the messages. Case-level events (`SUMMARY`, `REPORT`) have
`case_level` true, `item_number` null and `evidence_id` null.

### Create report (POST, 201)

```json
{
  "schema_version": "1.0", "case_id": "6f0e1c52-…",
  "report_sha256": "…", "size_bytes": 20481, "generated_at": "2026-12-05T12:05:00Z",
  "severity_level": "High", "text_included": false,
  "disclaimer": "…"
}
```

The PDF is deterministic: the same case state produces the same bytes, and its SHA-256
(`report_sha256`) is recorded as the case-level `REPORT` custody event. OCR text is left out unless
`include_text` is true. The report holds the evidence hashes, classification and forensics
summaries, the severity result, the summary (when ready), the timeline, the integrity check with
Merkle roots and any on-chain anchors, a disclaimer and a list of what is not included.

Errors: 400 (consent not `true`), 404 (unknown case, or no report yet on GET), 422 (invalid case id
or a ledger that does not verify), 503 (not configured on this server).

---

## 4. Who uses it

| Section | Uses |
|---------|------|
| 9 Report (Zainab) | The severity result, the timeline entries, the classification and forensics results. |
| 11 Flutter (Maheen) | The upload response (case id, severity level, ledger status), the timeline, and the report download. |
| 15 SLM (Noor) | `case_id` from the upload; the summary is recorded with `record_summary` as the case-level `SUMMARY` event. |

---

## 5. Agreement

| Member | Section(s) | Sign-off status | Agreed (date) |
|--------|-----------|-----------------|---------------|
| Zainab Waqas | 1, 8, 9 (provider) | Proposed | |
| Maheen Ahmad | 11 (user) | Pending | |
| Muhammad Noor Ul Azeem | 15 (user) | Pending | |
