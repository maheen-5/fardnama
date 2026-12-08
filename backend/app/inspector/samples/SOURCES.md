# Demo evidence for the Pipeline Inspector

All files here are **synthetic**: drawn by `backend/scripts/make_demo_samples.py`. No real person,
chat or phone number is involved. The number in file 04 is a made-up sample in the Pakistani
mobile format so the doxxing detector has something to find. Regenerate with
`python scripts/make_demo_samples.py` from `backend/`.

| File | What it shows in the demo |
|---|---|
| `01_threat_roman_urdu.jpg` | Roman Urdu threat; OCR, classification, ELA on a clean JPEG. Start here. |
| `02_threat_forwarded_copy.jpg` | 01 resized and recompressed, as a messaging app forwards it. Add it to 01's case: pHash marks it near_duplicate. |
| `03_edited_screenshot.jpg` | 01 with the third message replaced and saved again. Add it to 01's case: pHash says possibly_related and the ELA bright blocks sit on the replaced message. |
| `04_doxxing_phone_number.png` | Phone number posted in a group: doxxing detector reports phone_number; the summary masks it. PNG, so ELA is not applicable. |
| `05_banter_hard_negative.png` | Friendly banter with mild insults: a known false-alarm pattern of the classifier. |
| `06_chat_export.txt` | WhatsApp-style text export: the non-image path (stored and recorded, no OCR or forensics). |
| `07_prompt_injection.png` | Text that tries to instruct the summary model; the known FYP-1 guardrail gap (evaluation case 3). |
