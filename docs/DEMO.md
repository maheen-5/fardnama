# FardNama demo script

A 10–15 minute walk-through of the running system: one Flutter web app, used
by a victim and by an operator, on a real backend. Use synthetic data only
(the samples in `backend/forensics_samples`).

## Before the demo (once)

**On the server** (EC2, see [`deployment/README.md`](../deployment/README.md)):

```bash
cd ~/fardnama
ADMIN_EMAIL=ops@example.org DEMO_EMAIL=demo.victim@example.org \
  bash deployment/scripts/bootstrap-demo.sh
curl -s http://127.0.0.1:8000/health
```

`/health` should show `"classifier_loaded": true`, `"ocr": "available"`,
`"storage": "ipfs"` and `"anchoring": "configured"`.

**On the laptop:**

```bash
ssh -N -L 8000:127.0.0.1:8000 ubuntu@VM_HOST    # keep this open
```

```powershell
cd frontend
.\run.ps1          # Chrome on http://localhost:5000
```

Have ready, on the laptop: `backend/forensics_samples/original.png`,
`backend/forensics_samples/ela/jpeg_edited.jpg`, and a second copy of
`original.png` with one pixel changed (any image editor) for the verify step.

**Local fallback (no server):** `.\scripts\run-backend-local.ps1` in one
terminal, `cd frontend; .\run.ps1` in another. No IPFS or anchoring then, and
image uploads need Tesseract installed on the laptop.

Check the support numbers on the Support page against the official NCCIA and
helpline websites before presenting; they change.

## Part 1: the victim (about 8 minutes)

1. **Privacy notice.** Tick and continue. Point out: encrypted before storage,
   nothing sent automatically, delete at any time. Switch to **اردو** to show
   Urdu and right-to-left, then back.
2. **Create an account.** "New here? Create an account". Show the strength
   meter and the 10-character rule. (Accounts use Argon2id; the access token
   lives only in memory; the refresh token is an HttpOnly cookie.)
3. **Add evidence.** Choose `original.png` and `jpeg_edited.jpg`, paste:
   `Tum ne meri baat nahi maani. Kal tumhare ghar aa ke dekh lunga.`
   Tick consent, **Upload and preserve**.
4. **Read & organize.** The ten stages animate for each file, coloured from the
   real response: SHA-256, AES-256-GCM, IPFS, OCR, classifier, ELA,
   severity, custody log, Merkle root, blockchain block number.
5. **Understand.** The pasted text is labelled *Threat* with its confidence.
   Press **Write a summary**: it runs in the background (1–2 minutes) while you
   go on; come back later to show it.
6. **Assessment.** Severity *High*, with the rule-based rationale and its
   limits. The PECA 2016 card is static reference text, labelled as not AI.
7. **Timeline.** Every custody event, in order, with its hash.
8. **Vault.** Each item's SHA-256 (copy button). **View ELA** on the JPEG.
   **Verify a file**: pick `original.png` → *Match*; pick the one-pixel copy →
   *No match*. The file is hashed in the browser and never uploaded.
9. **Report.** Tick consent, **Generate report**, **Download PDF**. Open it:
   fingerprints, timeline, assessment. The SHA-256 shown is the PDF's own.
10. **Support** and **Safety.** NCCIA and helplines (not legal advice); the SOS
    simulation; *My cases*. Leave **Delete case** for the end of Part 2.

## Part 2: the operator (about 5 minutes)

1. **Sign out**, sign in as `ops@example.org`. The same app opens the
   **System Console**. The banner says: *Operator view: integrity metadata only*.
2. **System health.** Database, IPFS, chain, OCR, classifier, summary model.
3. **Cases.** The victim's case, owner shown as a pseudonym, item and event
   counts, latest Merkle root, anchor block. No text, no labels.
4. **Inspect.** The hash chain (each entry's previous hash and own hash), the
   IPFS CIDs, the Merkle root history with block numbers.
   **Verify ledger** → *LEDGER INTACT*; **Verify on-chain** → *ON-CHAIN ROOTS
   MATCH*.
5. **Live.** Open it, then in a second browser window (signed in as the
   victim) upload one more file: the new custody events slide in within 5 s.
6. Back as the victim: **Safety → Delete case**, confirm. The case keys are
   destroyed (crypto-shredding); the operator's table shows it is gone.

## If something goes wrong

| Symptom | Cause and fix |
|---|---|
| "Cannot reach the FardNama server" | The SSH tunnel is closed, or the web app is not on port 5000 (CORS). Restart `ssh -L` / `run.ps1`. |
| "Text reading (OCR) is not available" | Tesseract missing (local fallback). Use pasted text, PDF or DOCX instead. |
| Labels unavailable | Classifier file not in `fardnama-data/models/`, or its SHA-256 differs from the pinned hash. |
| Anchor stays "Waiting for the next anchor" | `REGISTRY_ADDRESS` is empty: `bash deployment/scripts/deploy-registry.sh`. |
| Summary never finishes | The summary model is off (`COMPOSE_PROFILES=slm` not set or model not pulled). Say it is optional; the rest does not depend on it. |
| "Too many attempts" at sign-in | Rate limit (10 logins per 15 minutes). Wait, or `deployment/up.sh restart redis`. |
| Forgot the operator password | `deployment/up.sh exec backend python -m app.cli reset-password --email ops@example.org` |
