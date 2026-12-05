# Severity rules (Section 8, FR8), rules version 1.0

Status: **for review by Maheen and Noor.** Owner: Zainab Waqas.

Severity gives each case one level (Low, Medium, High, Critical) and a plain-language rationale
(SDS `SeverityAssessment`: case_id, level, rationale). It is **guidance for a human reviewer, not a
finding.** It uses only the classification results (`label`, `confidence`, `low_confidence`,
`doxxing.detected`), as agreed in `docs/interfaces.md`.

## Rules

| # | Rule |
|---|---|
| 1 | Item level: Harassment = Low, Hate_speech = Medium, Threat = High. Neutral counts for nothing. |
| 2 | Confidence only gates. An item with `low_confidence` true never sets the level; it goes to **human review**. The flag is read from the result, not a hard-coded 0.5. |
| 3 | Case base level = the highest counted item (confident, non-Neutral, known label). |
| 4 | Raise one level (once each) for: **doxxing** (the same counted item has `doxxing.detected`), **repetition** (3 or more counted items), **escalation** (a later counted item is more severe than an earlier one). |
| 5 | Cap at Critical. A confident Threat with doxxing is therefore always Critical. |
| 6 | Neutral + doxxing never raises the level. It adds a `DOXXING_REVIEW` note ("check the context"). |
| 7 | **Provisional:** if review items (or unclassified items) could change the level, the case shows the level without them, marked provisional, with the level it could reach. |
| 8 | Items with `status: skipped_empty_text` are skipped (not counted as Neutral). Unknown labels go to review. |

Examples: one Harassment = Low. One Threat = High. Three Harassments = Medium. Harassment then
Threat = Critical (High + escalation). A Neutral message with a phone number = no level, review note.

## Evidence behind the rules

| Rule | Basis |
|---|---|
| Threats rank above insults; sustained harassment is a severity factor | Pew Research Center (2017, 2021) splits "less severe" (name-calling, embarrassment) from "more severe" (physical threats, stalking, sustained harassment, sexual harassment). |
| Confidence gates, never scales | Jigsaw: Perspective's scores are "an indication of probability, not severity". |
| Repetition raises severity | Ybarra (CDC): youth reporting both differential power and repetition had the highest interference with daily functioning. Palladino et al. (2017) found power imbalance, intent and repetition define perceived severity. |
| Doxxing raises severity | Douglas (2016): targeting doxxing exposes location or contact details; eSafety (Australia) notes the harm can be ongoing. |
| Threats and blackmail are common locally; coded language is missed | Digital Rights Foundation helpline reports 2024-25 (threats and blackmail among the most reported categories; harassment often uses coded language and local slang). |

## Team decisions (no study sets these values)

* The repetition threshold of 3, and the escalation rule.
* Item levels for the three labels (an ordering supported by the sources, not a measured scale).
* Doxxing raises only when the **same item** has a confident non-Neutral label. This is stricter than
  the 2026-11-29 wording of decision #4 in `docs/interfaces.md` and should be recorded there.

## Not covered (stated to the reader)

Power imbalance, anonymity, context, coded or slang language, and blackmail or sexual content (not
classifier labels). PECA offences are not used as inputs; the legal reading is for the reviewer.
