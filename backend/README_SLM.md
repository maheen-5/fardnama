# Unified SLM: shared layer (Section 15)

Owner of the shared layer: Muhammad Noor Ul Azeem. Evidence Summarizer role: Maheen Ahmad.
Contract for the summary result: `docs/interfaces.md`, section 3.

## Pieces

| File | What it gives a role |
|---|---|
| `app/services/slm_client.py` | `OllamaClient.generate(prompt, system=, max_tokens=)` returns `SLMResult` (text + timing). `health()` checks Ollama and the model. Raises `SLMUnavailable` (answer 503, retry later) or `SLMError`. |
| `app/services/slm_roles.py` | `Role` (versioned template + fixed headings), `untrusted()` for evidence text, `run_role()` to call the model and parse the headings, `register_role()` / `get_role()`. |
| `scripts/slm_smoke.py` | One real call through the layer; writes `slm_results/slm_smoke.md`. |

## Settings

| Variable | Default |
|---|---|
| `FARDNAMA_SLM_URL` | `http://127.0.0.1:11434` |
| `FARDNAMA_SLM_MODEL` | `phi4-mini:3.8b-q4_K_M` |
| `FARDNAMA_SLM_THREADS` | `2` (Oracle Always Free: 2 OCPU) |
| `FARDNAMA_SLM_TIMEOUT` | `300` seconds |
| `FARDNAMA_SLM_CTX` | `4096` tokens |

Temperature 0 and a fixed seed: the same prompt gives the same text.

## Adding a role (example for the Evidence Summarizer)

```python
from app.services.slm_client import get_slm_client
from app.services.slm_roles import UNTRUSTED_NOTE, Role, register_role, run_role, untrusted

SUMMARIZER = register_role(Role(
    name="evidence_summarizer", version="v1",
    system="You summarise evidence for a human reviewer. Use only the facts given. " + UNTRUSTED_NOTE,
    template="...{evidence}...\nAnswer with exactly:\nSUMMARY:",
    headings=("SUMMARY",), max_tokens=200,
))

run = run_role(get_slm_client(), SUMMARIZER, evidence=untrusted(ocr_text))
run.sections["SUMMARY"], run.prompt_sha256, run.result.total_seconds
```

## Lessons from the FYP-1 spike (laptop, 2 threads)

- 3.1 GB memory; about 75 to 80 s per short summary; 2.6 to 2.9 output tokens per second.
  Run roles in a background job, one at a time.
- The model invented a "confidence 1.00" and stated a label as fact. Let code write every
  number and label; ask the model only for narrative text, and check its output before showing it.
- OCR text is untrusted: always pass it through `untrusted()`.
