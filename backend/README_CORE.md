# FardNama core evidence module (starter implementation)

This module implements the assigned core pipeline: evidence upload, SHA-256 hashing of the
original bytes before processing, and OCR for image evidence. It also includes a small Merkle
root helper and tests for the report's core edge cases.

## Important scope notes

- Local file storage is used as a development placeholder; this is not the report's planned private IPFS storage.
- Merkle code is a local prototype helper, not blockchain anchoring.
- Images are read by OCR (Tesseract); `.txt`, `.docx` and `.pdf` (text layer only) have their text extracted by `app/services/text_extract.py`. Both are recorded as the OCR stage and then classified. Pasted text is accepted at `POST /api/evidence/text`.
- Tesseract must be installed separately on the computer running the backend.
- Every API route needs a signed-in user (`app/auth`, `app/api/auth.py`) except `/health` and `/api/auth/signup|login|refresh`. Victims reach only their own cases (another user's case answers 404); `/api/admin/*` needs an admin account and returns integrity metadata only. Admins are created with `python -m app.cli create-admin --email ...`.
- CORS allows exact origins only (`CORS_ORIGINS`, default `http://localhost:5000,http://127.0.0.1:5000`), with credentials for the refresh cookie.
- Do not test with real victims' sensitive evidence; use synthetic/sample files.

## Run locally (from the repository root)

1. Create and activate a Python virtual environment.
2. Install `backend/requirements.txt`.
3. Install the Tesseract OCR system executable for your OS.
4. From the `backend` directory, run `uvicorn app.main:app --reload`.
5. Open `http://127.0.0.1:8000/docs` to view the API.
6. Run tests from `backend`: `python -m pytest -q`.

Sign in first (`POST /api/auth/signup` or `/api/auth/login`, JSON `{"email", "password"}`) and send
the returned `access_token` as `Authorization: Bearer <token>`. In `/docs`, use the Authorize button.

The upload endpoint is `POST /api/evidence/upload` and accepts multipart fields:
- `file`: evidence file
- `consent`: `true` (explicit consent is required)
- `case_id` (optional): add the evidence to an existing case. Omit it to start a new case.

An upload runs the evidence pipeline: the original and its working copy are stored **encrypted**,
INGEST, COPY and STORE are recorded in the custody ledger, and for images the OCR, CLASSIFY and
FORENSICS stages follow. Severity is then assessed for the case and the Merkle root is recorded.
The response keeps the earlier fields (`evidence_id`, `filename`, `size_bytes`, `sha256`,
`ocr_status`, `extracted_text`) and adds `case_id`, `sha256_copy`, `classification`, `forensics`,
`severity` and `ledger` (`events`, `root`, `verified`). If the classifier model is not installed the
upload still succeeds and `classification.status` is `unavailable` (no CLASSIFY event is recorded).

### What the server needs (`app/runtime.py`)

| Setting | Purpose |
|---------|---------|
| `DATABASE_URL` | the database (PostgreSQL in deployment) |
| `FARDNAMA_KEK_FILE` | the master key file (default `/run/secrets/fardnama_kek`) |
| `STORAGE_BACKEND=ipfs` or `IPFS_API_URL` | store ciphertext on the private IPFS node; otherwise local files in `FARDNAMA_UPLOAD_DIR` |

With `APP_ENV=development` (the default) a missing database or key falls back to local files under
`data/` (`dev.sqlite3`, `dev_kek.hex`), which Git ignores. The development key is **not secret**; never
use it for real evidence. Outside development nothing is invented: if a setting is missing the
evidence endpoints answer 503.

Allowed extensions are configured in `app/api/evidence.py`. Change them only if the SRS/team decision supports it.


## Windows quick start (PowerShell, from the `backend` folder)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Install Tesseract (UB-Mannheim Windows build), then CLOSE AND REOPEN PowerShell so PATH refreshes.
uvicorn app.main:app --reload          # terminal 1: the server
python -m pytest -v                    # terminal 2: tests
python demo\demo_core_module.py        # terminal 2: live demo, saves demo\demo_output.txt
```

## Troubleshooting

**Upload returns an error about Tesseract / OCR (HTTP 503).** The *server* process cannot find Tesseract.
Open `http://127.0.0.1:8000/health` - the `ocr.available` field tells you what the server sees.
A terminal opened before Tesseract was installed keeps the old PATH, so restart the terminal that runs
`uvicorn`. Alternatively set the path explicitly before starting the server:

```powershell
$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
uvicorn app.main:app --reload
```

(On Windows the default install location is tried automatically.)

**Upload returns 400 "could not be decoded".** The file really is not a valid image (corrupt or wrong
extension). A missing Tesseract is no longer reported this way.

## Status codes of `POST /api/evidence/upload`

| Code | Meaning |
|------|---------|
| 201 | Stored encrypted and recorded in the ledger, SHA-256 returned, OCR done (images) |
| 400 | Consent not given, empty file, or image cannot be decoded |
| 404 | `case_id` given but no such case |
| 413 | File larger than 10 MB, or image over the pixel limit |
| 415 | File extension not allowed |
| 422 | Missing form field (`file` or `consent`), or `case_id` is not a valid UUID |
| 503 | OCR unavailable (Tesseract missing/misconfigured), or the server has no database, key or storage configured |

## Merkle tree (Final-1: ADR-001 section 6)

`app/services/merkle.py` implements the per-case salted Merkle tree specified in
`docs/architecture/ipfs-ethereum-design.md` section 6:

- `leaf = H(0x00 || case_salt || entry)` and `node = H(0x01 || left || right)`
- an unpaired last node is promoted unchanged (never duplicated)
- an empty tree has no root (`ValueError`); one leaf is its own root
- `merkle_proof` / `verify_proof` give O(log n) proofs for selective disclosure
- `new_case_salt`, `case_commitment` and `entry_hashes_from_events` connect it to the custody ledger

It is not yet called by the upload API, and persistence in PostgreSQL and on-chain anchoring are
separate Final-1 tasks.

## Selective disclosure and root history (Final-1, Section 2)

- `app/services/disclosure.py`: `build_disclosure` makes a JSON package for ONE evidence item (its custody
  events, each with a Merkle proof, plus case salt, commitment, root and optional anchor info).
  `verify_disclosure` checks the custody chain, the proofs, optionally the on-chain anchor
  (`anchor_check(case_commitment, case_root) -> bool`, e.g. the Blockchain Gateway's `verify`) and
  optionally a file against the INGEST hash. It never raises on bad input.
- `app/services/root_history.py`: `RootHistory` is the append-only list of a case's roots (no duplicates,
  event count strictly increasing, anchor info recordable once). `check_against_events` detects a
  rewritten, removed or reordered event.
- Demo (no server needed): `python demo/demo_disclosure.py`.

Both are in-memory models. Saving them in PostgreSQL and calling them from the upload pipeline are
separate Final-1 tasks.

## Per-case encryption (Final-1, Section 4)

- `app/services/case_crypto.py`: master key (KEK) loading, one data key per case (stored only WRAPPED),
  AES-256-GCM blobs `version(1) || nonce(12) || ciphertext || tag(16)` with associated data
  `case_commitment || evidence_id || object_type`, and crypto-shredding (`shred`).
- `app/services/secure_storage.py`: `SecureStorage` encrypts before saving to any `StorageBackend`
  (`LocalStorage` now, IPFS later) and, on retrieval, decrypts and re-checks the SHA-256.
- Demo (no server needed): `python demo/demo_encryption.py`.

### Master key for development (PowerShell, from the `backend` folder)

```powershell
New-Item -ItemType Directory -Force secrets | Out-Null
python -c "import secrets; print(secrets.token_hex(32))" | Out-File -Encoding ascii secrets\dev_kek.txt
$env:FARDNAMA_KEK_FILE = "secrets\dev_kek.txt"
```

On the VM the key is a Docker secret mounted at `/run/secrets/fardnama_kek`. Never commit the key file:
add `secrets/` to `.gitignore`.

Both services are not yet called by the upload API, and the key store is in memory; a PostgreSQL key table
and the IPFS backend are separate Final-1 tasks.

## Private IPFS storage (Final-1, Section 4)

- `app/services/ipfs_storage.py`: `IpfsStorage` implements `StorageBackend` on a Kubo node's HTTP RPC API:
  `ipfs add --cid-version=1 --raw-leaves --pin=true` (returns the CID), streamed `cat` with a size cap,
  `exists` (pinned on this node), `pin`, `unpin`, `health`. Use it behind `SecureStorage` so only
  ciphertext reaches the node:

  ```python
  secure = SecureStorage(IpfsStorage.from_env(), crypto)   # IPFS_API_URL, default http://ipfs:5001
  stored = secure.store(case_id, commitment, evidence_id, "original", raw_bytes)  # record stored.ref + sha256
  ```

- The Kubo RPC API has no authentication. Keep port 5001 on the internal compose network only; never
  publish it.
- Tests: the simulated-node tests always run. Four extra tests run against a REAL node when
  `IPFS_API_URL` is set (PowerShell: `$env:IPFS_API_URL = "http://localhost:5001"`), e.g. after
  `docker compose up -d ipfs` with port 5001 published locally for the test only.
- Demo: `python demo/demo_ipfs.py` (needs a running node).

Not yet wired into the upload API; recording CIDs in PostgreSQL is a separate Final-1 task.

## Cases, custody ledger and pipeline with a database (Final-1, Sections 1 and 2)

- `app/database/orm.py`: tables `cases`, `case_keys`, `evidence`, `custody_events`, `case_roots`,
  `result_objects`. Only hashes, CIDs and metadata are stored; content, OCR text and results are
  encrypted on IPFS. `app/database/connection.py` builds the engine (`DATABASE_URL`; plain
  `postgresql://` URLs use the psycopg 3 driver) and `init_db` creates missing tables.
- `app/services/case_service.py`: `create_case` (id, salt, commitment, wrapped key), `SqlKeyStore`,
  `delete_case` (crypto-shred, unpin, delete rows).
- `app/services/case_ledger.py`: `append_event` (locks the case, assigns `case_seq`, links the chain),
  `record_root`, `record_anchor`, `disclosure`, `verify_case`. Evidence chains start with INGEST;
  SUMMARY and REPORT are case-level events keyed by the case_id. A root is never recorded over a
  ledger that does not verify.
- `app/services/evidence_pipeline.py`: the facade used by the upload and by the other sections:

  ```python
  pipe = EvidencePipeline(session, kek, backend)         # one per request/session
  case = pipe.create_case()
  ing = pipe.ingest(case.case_id, raw, "png")            # INGEST, COPY, STORE
  pipe.record_ocr(case.case_id, ing.evidence_id, text)   # OCR
  phashes = pipe.case_phashes(case.case_id, exclude=ing.evidence_id)   # input of analyse_image
  pipe.record_result(case.case_id, ing.evidence_id, "FORENSICS", result)   # Noor
  pipe.record_result(case.case_id, ing.evidence_id, "CLASSIFY", result)    # Noor
  pipe.record_summary(case.case_id, summary_dict)        # SLM summary (case-level)
  pipe.finish(case.case_id)                              # record the Merkle root
  pipe.disclose(case.case_id, ing.evidence_id)           # selective disclosure package
  ```

  Result hashes use `custody_payload.output_hash` (docs/interfaces.md section 0.4). The working copy
  is an exact byte copy so ELA keeps the JPEG compression history.
- The caller owns the transaction: `with factory.begin() as session:`.
- Tests run on SQLite; set `TEST_DATABASE_URL` (PostgreSQL) to run them on PostgreSQL as well, which
  also runs the concurrent-writers test. Demo: `python demo/demo_case_flow.py` (set `DATABASE_URL`
  and `IPFS_API_URL` to use real PostgreSQL and IPFS).

The upload endpoint now uses this pipeline (see the top of this file). It needs a signed-in user and
new cases belong to that user (`cases.owner_id`); a migration tool (Alembic) can replace `init_db` later. If a stage fails after the files were stored,
the database changes are rolled back, but the ciphertext already saved in storage stays as an orphan
(it cannot be decrypted because the case key is rolled back with it).
