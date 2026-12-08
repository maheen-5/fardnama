"""Step-by-step demo runs of the evidence pipeline for the Pipeline Inspector.

A run pushes one file through the same service calls as POST /api/evidence/upload, but one stage
at a time, publishing what each stage did. Between stages a run can wait for the presenter
("step" mode) or carry on by itself ("auto" mode, with an optional pause so the audience can
follow). Every event is also kept on the run, so any finished stage can be viewed again, a run
can be exported as a recording, and a stage can be repeated:

* repeating an ITEM stage (receive .. severity) starts a new run with the same file and options,
  runs the earlier stages for real without stopping, and pauses just before the chosen stage;
* repeating a CASE stage (merkle .. tamper) starts a new run on the SAME case and evidence item
  and pauses just before the chosen stage. The earlier stages are shown as "reused".

Differences from the upload endpoint, on purpose: each stage commits its own transaction, and OCR
runs after STORE instead of before it (the endpoint runs OCR first only to fail fast).
"""
from __future__ import annotations

import base64
import io
import itertools
import threading
import time
import traceback
from collections import OrderedDict
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any, Callable, Optional

from app.inspector import bus
from app.inspector.probes import case_snapshot, ipfs_details, proof_json, short

STEPS: list = [
    # id, title, scope, one-line explanation shown under the title
    ("receive", "Receive the file", "item",
     "Consent, file type and the file's real content are checked before anything is stored."),
    ("fingerprint", "Fingerprint the original", "item",
     "SHA-256 of the exact uploaded bytes, taken before any other processing."),
    ("case", "Open the case and its key", "item",
     "A case gets a random salt, a public commitment and its own encryption key."),
    ("store", "Encrypt and store on private IPFS", "item",
     "Original and working copy are encrypted with AES-256-GCM; only ciphertext reaches IPFS."),
    ("ocr", "Read the text (OCR)", "item",
     "Tesseract reads the working copy; the text is stored encrypted and hashed into the ledger."),
    ("forensics", "Image forensics", "item",
     "pHash links near-duplicates in the case; ELA looks for uneven JPEG compression."),
    ("classify", "Classify the text", "item",
     "The classifier labels the OCR text; the doxxing detector reports identifier kinds only."),
    ("severity", "Score severity", "item",
     "Explainable rules turn the case's labels and indicators into a level."),
    ("merkle", "Build the Merkle tree", "case",
     "Every custody event is a salted leaf; the case root covers all of them."),
    ("anchor", "Anchor the root on Ethereum", "case",
     "The EvidenceRegistry contract stores the root next to the case commitment, append-only."),
    ("verify", "Verify independently", "case",
     "Re-check the chain, the roots, the blockchain and a one-item disclosure package."),
    ("summary", "SLM evidence summary", "case",
     "Phi-4-mini writes narrative only; code writes every label and number, guardrails check it."),
    ("tamper", "Tamper test", "case",
     "Change a record the way an attacker with database access would, then try to get away "
     "with it."),
]
STEP_IDS = [s[0] for s in STEPS]
STEP_INFO = {s[0]: {"title": s[1], "scope": s[2], "about": s[3]} for s in STEPS}
ITEM_STEPS = [s[0] for s in STEPS if s[2] == "item"]
IMAGE_ONLY = {"ocr", "forensics", "classify"}

MAX_RUNS = 20
_counter = itertools.count(1)
_runs: "OrderedDict[str, Run]" = OrderedDict()
_runs_lock = threading.Lock()
_step_lock = threading.Lock()  # one stage at a time across all runs, so logs stay readable


class StepError(Exception):
    """A stage refused the input (the upload endpoint would answer with a 4xx)."""


class _Stop(Exception):
    pass


@dataclass
class RunOptions:
    filename: str
    data: bytes
    case_id: Optional[str] = None       # add to an existing case instead of opening a new one
    include_summary: bool = True
    include_tamper: bool = True
    pace_ms: int = 900                  # pause between stages in auto mode


@dataclass
class Run:
    id: str
    number: int
    options: RunOptions
    mode: str = "step"                  # "step" or "auto"
    stop_before: Optional[str] = None
    parent: Optional[str] = None
    status: str = "created"             # created | paused | running | done | failed | stopped
    current: Optional[str] = None
    step_status: dict = field(default_factory=dict)
    step_ms: dict = field(default_factory=dict)
    ctx: dict = field(default_factory=dict)
    events: list = field(default_factory=list)
    created_ms: int = field(default_factory=bus.now_ms)
    gate: threading.Event = field(default_factory=threading.Event)
    aborted: bool = False

    # ---- publishing ----------------------------------------------------------------------
    def _pub(self, kind: str, step: Optional[str] = None, **payload: Any) -> None:
        event = bus.publish("run", kind, run_id=self.id, step=step or self.current, **payload)
        self.events.append(event)

    def detail(self, view: str, title: Optional[str] = None, **data: Any) -> None:
        self._pub("detail", view=view, title=title, data=data)

    def log(self, text: str, tag: str = "info") -> None:
        self._pub("log", tag=tag, text=text)

    def meta(self) -> dict:
        return {
            "id": self.id, "number": self.number, "filename": self.options.filename,
            "size_bytes": len(self.options.data), "mode": self.mode, "status": self.status,
            "current": self.current, "parent": self.parent, "step_status": self.step_status,
            "step_ms": self.step_ms, "created_ms": self.created_ms,
            "case_id": self.ctx.get("case_id"), "evidence_id": self.ctx.get("evidence_id"),
            "include_summary": self.options.include_summary,
            "include_tamper": self.options.include_tamper, "existing_case": self.options.case_id,
        }

    def export(self) -> dict:
        return {"format": "fardnama-inspector-recording", "version": 1, "run": self.meta(),
                "steps": [{"id": s, **STEP_INFO[s]} for s in STEP_IDS], "events": self.events}

    # ---- control -------------------------------------------------------------------------
    def next_step(self) -> None:
        self.mode = "step"
        self.gate.set()

    def run_to_end(self) -> None:
        self.mode = "auto"
        self.stop_before = None
        self.gate.set()

    def pause(self) -> None:
        self.mode = "step"

    def stop(self) -> None:
        self.aborted = True
        self.gate.set()

    # ---- main loop -----------------------------------------------------------------------
    def start(self) -> None:
        threading.Thread(target=self._main, name=f"inspector-{self.id}", daemon=True).start()

    def _set(self, step: str, status: str) -> None:
        self.step_status[step] = status
        self._pub("step_status", step=step, status=status)

    def _wait_gate(self, step: str) -> None:
        self.status = "paused"
        self.current = step
        self._pub("paused", step=step, next=step)
        self.gate.wait()
        self.gate.clear()
        if self.aborted:
            raise _Stop()
        self.status = "running"

    def _main(self) -> None:
        self._pub("run_started", step=None, meta=self.meta())
        try:
            for step in STEP_IDS:
                if self.step_status.get(step) == "reused":
                    continue
                reason = self._skip_reason(step)
                if reason:
                    self.current = step
                    self._set(step, "skipped")
                    self.detail("note", "Skipped", text=reason)
                    continue
                if self.mode == "step" or step == self.stop_before:
                    if step == self.stop_before:
                        self.stop_before = None
                        self.mode = "step"
                    self._wait_gate(step)
                elif self.options.pace_ms and self.stop_before is None:
                    time.sleep(self.options.pace_ms / 1000)
                if self.aborted:
                    raise _Stop()
                self._run_step(step)
            self.status = "done"
            self.current = None
            self._pub("run_done", step=None, meta=self.meta())
        except _Stop:
            self.status = "stopped"
            self._pub("run_stopped", step=None, meta=self.meta())
        except StepError as exc:
            self.status = "failed"
            self._pub("run_failed", error=str(exc), meta=self.meta())
        except Exception as exc:  # show the problem on the page instead of losing the thread
            self.status = "failed"
            self.log("".join(traceback.format_exception_only(type(exc), exc)).strip(), "error")
            self._pub("run_failed", error=f"{type(exc).__name__}: {exc}"[:300], meta=self.meta())

    def _skip_reason(self, step: str) -> Optional[str]:
        if step in IMAGE_ONLY and not self.ctx.get("is_image", True):
            return ("Not an image: like the upload endpoint, documents and text files are stored "
                    "and recorded only (status not_applicable).")
        if step == "summary" and not self.options.include_summary:
            return "The SLM summary was switched off for this run."
        if step == "tamper" and not self.options.include_tamper:
            return "The tamper test was switched off for this run."
        return None

    def _run_step(self, step: str) -> None:
        with _step_lock:
            self.current = step
            self.status = "running"
            self._set(step, "running")
            started = time.perf_counter()
            try:
                getattr(Steps, step)(self)
            except StepError as exc:
                self.step_ms[step] = round((time.perf_counter() - started) * 1000)
                self.detail("error", "Refused", text=str(exc))
                self.log(f"refused: {exc}", "error")
                self._set(step, "failed")
                raise
            except Exception:
                self.step_ms[step] = round((time.perf_counter() - started) * 1000)
                self._set(step, "failed")
                raise
            self.step_ms[step] = round((time.perf_counter() - started) * 1000)
            self._set(step, "done")
            self._pub("step_done", step=step, ms=self.step_ms[step])


# ---- helpers --------------------------------------------------------------------------------

def _runtime():
    from app.runtime import get_runtime

    return get_runtime()


def _pipeline(session):
    from app.services.evidence_pipeline import EvidencePipeline

    runtime = _runtime()
    return EvidencePipeline(session, runtime.kek, runtime.backend)


def _timed(fn: Callable, *args, **kwargs):
    started = time.perf_counter()
    value = fn(*args, **kwargs)
    return value, round((time.perf_counter() - started) * 1000, 2)


def _thumb(data: bytes, width: int = 720, fmt: str = "JPEG") -> Optional[str]:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as img:
            img = img.convert("RGB")
            if img.width > width:
                img = img.resize((width, round(img.height * width / img.width)))
            out = io.BytesIO()
            img.save(out, fmt, quality=85)
        return f"data:image/{fmt.lower()};base64," + base64.b64encode(out.getvalue()).decode()
    except Exception:
        return None


def _magic(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG image signature (89 50 4E 47 0D 0A 1A 0A)"
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG image signature (FF D8 FF)"
    if data.startswith(b"%PDF-"):
        return "PDF signature (%PDF-)"
    if data.startswith(b"PK\x03\x04"):
        return "ZIP container (PK 03 04), as every .docx is"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WebP image signature (RIFF....WEBP)"
    return "no binary signature (plain text)"


def _event_view(event) -> dict:
    return {"case_seq": event.case_seq, "stage": event.stage, "output_hash": event.output_hash,
            "prev_entry_hash": event.prev_entry_hash, "entry_hash": event.entry_hash,
            "timestamp_ms": event.timestamp_ms}


def _events_detail(run: Run, events: list, title: str) -> None:
    run.detail("events", title, events=[_event_view(e) for e in events],
               formula="entry = SHA-256( prev_entry ‖ len(stage) ‖ stage ‖ output_hash ‖ ts_ms )")
    for e in events:
        run.log(f"custody  #{e.case_seq:<3} {e.stage:<9} out={short(e.output_hash, 8)}  "
                f"prev={short(e.prev_entry_hash, 8)}  entry={short(e.entry_hash, 8)}", "ledger")


def _gateway():
    try:
        from app.services.blockchain_gateway import cached_gateway

        return cached_gateway(), None
    except Exception as exc:
        return None, str(exc)


# ---- the stages -----------------------------------------------------------------------------

class Steps:
    """One static method per stage; each takes the run and publishes what it did."""

    @staticmethod
    def receive(run: Run) -> None:
        from PIL import Image, UnidentifiedImageError

        from app.api.evidence import ALLOWED_EXTENSIONS, IMAGE_EXTENSIONS, MAX_IMAGE_PIXELS
        from app.config import get_settings
        from app.services.file_signature import signature_matches

        name, data = run.options.filename, run.options.data
        ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
        run.ctx.update(extension=ext, is_image=ext in IMAGE_EXTENSIONS)
        run.log(f"POST /api/evidence/upload  file={name}  {len(data):,} bytes  consent=true",
                "http")
        checks = [{"label": "Explicit consent given for this upload", "ok": True}]
        ext_ok = ext in ALLOWED_EXTENSIONS
        checks.append({"label": (f"Extension {ext} is allowed" if ext_ok else
                                 f"Extension {ext or '(none)'} is NOT allowed "
                                 "(allowed: png, jpg, jpeg, webp, bmp, tif, tiff, pdf, txt, docx)"),
                       "ok": ext_ok})
        limit = get_settings().max_upload_bytes
        size_ok = 0 < len(data) <= limit
        checks.append({"label": (f"Size {len(data):,} B is within the {limit:,} B limit"
                                 if size_ok else
                                 f"Size {len(data):,} B is NOT valid (empty or over "
                                 f"the {limit:,} B limit)"),
                       "ok": size_ok})
        if ext in IMAGE_EXTENSIONS:
            try:
                with Image.open(io.BytesIO(data)) as img:
                    width, height = img.size
                    fmt = img.format
                with Image.open(io.BytesIO(data)) as img:
                    img.verify()
                decoded = True
            except (UnidentifiedImageError, OSError, ValueError):
                width = height = 0
                fmt, decoded = None, False
            checks.append({"label": (f"Decodes as an image ({fmt}, {width}×{height})" if decoded
                                     else "Does NOT decode as an image (file is not a real "
                                          "image)"),
                           "ok": decoded})
            checks.append({"label": f"{width * height:,} pixels within the "
                                    f"{MAX_IMAGE_PIXELS:,} pixel limit",
                           "ok": width * height <= MAX_IMAGE_PIXELS})
        else:
            sig_ok = signature_matches(ext, data) if ext else False
            checks.append({"label": ("Content matches the extension (signature check)" if sig_ok
                                     else "Content does NOT match the extension "
                                          "(signature check)"),
                           "ok": sig_ok})
        head = data[:64]
        run.detail("hexdump", "First 64 bytes of the file", hex=head.hex(),
                   ascii="".join(chr(b) if 32 <= b < 127 else "·" for b in head),
                   signature=_magic(data))
        run.detail("checks", "Input checks", checks=checks)
        if run.ctx["is_image"]:
            run.detail("image", "The evidence (preview)", src=_thumb(data), caption=name)
        for c in checks:
            run.log(f"{'ok  ' if c['ok'] else 'FAIL'} {c['label']}",
                    "check" if c["ok"] else "error")
        failed = [c["label"] for c in checks if not c["ok"]]
        if failed:
            raise StepError("upload refused: " + "; ".join(failed))

    @staticmethod
    def fingerprint(run: Run) -> None:
        from app.services.evidence_pipeline import make_working_copy
        from app.services.hashing import sha256_bytes

        data = run.options.data
        digest, ms = _timed(sha256_bytes, data)
        copy = make_working_copy(data)
        copy_digest = sha256_bytes(copy)
        run.ctx["sha256"] = digest
        run.detail("hash", "SHA-256 of the original bytes", hex=digest, ms=ms,
                   note=f"{len(data):,} bytes hashed in {ms} ms")
        run.detail("code", "Rule", text=(
            "sha256_original = SHA-256(raw uploaded bytes)   # before OCR, forensics or storage\n"
            "working_copy    = exact byte copy of the original; analysis only ever reads the copy\n"
            "sha256_copy     = SHA-256(working_copy)"))
        run.detail("checks", "Working copy", checks=[
            {"label": f"Working copy SHA-256 {short(copy_digest)} equals the original's",
             "ok": copy_digest == digest}])
        one_bit = bytearray(data)
        one_bit[len(one_bit) // 2] ^= 0x01
        flipped = sha256(bytes(one_bit)).hexdigest()
        diff = bin(int(digest, 16) ^ int(flipped, 16)).count("1")
        run.detail("compare", "Avalanche effect: flip ONE bit in the middle of the file",
                   a=digest, b=flipped, a_label="original", b_label="1 bit changed",
                   note=f"{diff} of 256 hash bits changed")
        run.log(f"sha256   {digest}  original  ({ms} ms)", "hash")
        run.log(f"sha256   {copy_digest}  working copy", "hash")

    @staticmethod
    def case(run: Run) -> None:
        import uuid

        from app.database.orm import CaseKeyRow
        from app.services.merkle import case_commitment

        runtime = _runtime()
        with runtime.session_factory.begin() as session:
            pipeline = _pipeline(session)
            if run.options.case_id:
                info = pipeline.cases.get_case(run.options.case_id)
                existing = len(pipeline.ledger.events_for_case(info.case_id))
                run.detail("note", "Adding to an existing case",
                           text=f"This case already has {existing} custody events; the new item "
                                "gets its own chain and its events become new leaves.")
            else:
                info, ms = _timed(pipeline.create_case)
                run.log(f"case     created {info.case_id}  ({ms} ms)", "db")
            wrapped = session.get(CaseKeyRow, info.case_id)
            recomputed = case_commitment(uuid.UUID(info.case_id).bytes, info.case_salt)
            run.ctx.update(case_id=info.case_id)
            run.detail("kv", "Case", rows=[
                ["case_id", info.case_id, "stays in the database, never on the chain"],
                ["case_salt", info.case_salt.hex()[:8] + "… (32 random bytes)",
                 "secret; blinds every Merkle leaf of this case"],
                ["case_commitment", info.case_commitment.hex(),
                 "the ONLY case identifier that goes on the chain"],
                ["data key (DEK)", "256-bit random, never shown",
                 "one per case; encrypts every object of this case"],
                ["wrapped DEK", f"{len(wrapped.wrapped_key)} bytes in case_keys",
                 "DEK encrypted with AES-256-GCM under the master key (KEK)"],
                ["master key (KEK)", "Docker secret /run/secrets/fardnama_kek",
                 "never in Git, the database, IPFS or logs"],
            ])
            run.detail("code", "Commitment", text=(
                "case_commitment = SHA-256( case_id as 16 UUID bytes ‖ case_salt )\n"
                f"                = {recomputed.hex()}"))
            run.detail("checks", "Recomputed", checks=[
                {"label": "Recomputed commitment equals the stored one",
                 "ok": recomputed == info.case_commitment}])
        run.log(f"case     commitment {short(info.case_commitment.hex(), 12)}  "
                f"DEK wrapped ({len(wrapped.wrapped_key)} B)", "crypto")

    @staticmethod
    def store(run: Run) -> None:
        from app.services.case_crypto import NONCE_LEN, build_aad

        runtime = _runtime()
        data, ext = run.options.data, run.ctx["extension"]
        with runtime.session_factory.begin() as session:
            pipeline = _pipeline(session)
            info = pipeline.cases.get_case(run.ctx["case_id"])
            ingest, ms = _timed(pipeline.ingest, info.case_id, data, ext)
            run.ctx.update(evidence_id=ingest.evidence_id)
            run.log(f"ingest   evidence {ingest.evidence_id}  ({ms} ms incl. encryption + IPFS)",
                    "db")
            backend = runtime.backend
            is_ipfs = hasattr(backend, "_client")
            for label, cid in (("original", ingest.cid_original), ("copy", ingest.cid_copy)):
                blob = backend.load(cid)
                aad = build_aad(info.case_commitment, ingest.evidence_id, label)
                ct_len = len(blob) - 1 - NONCE_LEN - 16
                pinned = None
                if is_ipfs:
                    try:
                        pinned = backend.is_pinned(cid)
                    except Exception:
                        pinned = None
                run.detail("blob", f"Encrypted {label} on {'IPFS' if is_ipfs else 'disk'}",
                           version=blob[0], nonce=blob[1:1 + NONCE_LEN].hex(),
                           ciphertext_bytes=ct_len, tag=blob[-16:].hex(), total=len(blob),
                           plain_head=data[:16].hex(), cipher_head=blob[1 + NONCE_LEN:][:16].hex(),
                           aad=f"commitment(32) ‖ evidence_id(16) ‖ len ‖ '{label}'  = "
                               f"{len(aad)} bytes", cid=cid, pinned=pinned)
                if is_ipfs:
                    run.log("ipfs     POST /api/v0/add?cid-version=1&raw-leaves=true&pin=true  "
                            f"({len(blob):,} B ciphertext) -> {cid}", "ipfs")
                else:
                    run.log(f"storage  saved {len(blob):,} B ciphertext as {cid}", "ipfs")
            if is_ipfs:
                node = ipfs_details(backend)
                run.detail("kv", "Private IPFS node", rows=[
                    ["version", node.get("version"), "Kubo, image tag pinned in compose"],
                    ["peers", node.get("peers"), "0: no other node holds the swarm key"],
                    ["bootstrap list", node.get("bootstrap"), "emptied: no public discovery"],
                    ["routing", node.get("routing"), "none: nothing announced to the public DHT"],
                    ["objects in repo", node.get("repo_objects"), "ciphertext blocks only"],
                ])
            if is_ipfs:
                run.detail("note", "The CID is not the SHA-256", text=(
                    "The CID addresses the ciphertext on IPFS; the SHA-256 is of the plaintext. "
                    "Both are stored. On retrieval IPFS checks the CID, the GCM tag checks the "
                    "ciphertext, and the decrypted bytes are checked against the SHA-256."))
            else:
                run.detail("warning", "Local file storage", text=(
                    "This server stores ciphertext as local files (development mode). With "
                    "STORAGE_BACKEND=ipfs the same ciphertext goes to the private IPFS node."))
            _events_detail(run, ingest.events, "Custody events INGEST, COPY, STORE")

    @staticmethod
    def ocr(run: Run) -> None:
        from app.services.ocr import extract_text_from_image_bytes, ocr_status

        runtime = _runtime()
        try:
            text, ms = _timed(extract_text_from_image_bytes, run.options.data)
        except RuntimeError as exc:
            raise StepError(f"OCR unavailable (the endpoint would answer 503): {exc}") from exc
        except ValueError as exc:
            raise StepError("the image could not be decoded") from exc
        run.ctx["ocr_text"] = text
        version = ocr_status().get("tesseract_version")
        run.detail("text", f"Text read by Tesseract {version or ''}".strip(), text=text,
                   note=f"{len(text)} characters, {len(text.splitlines())} lines, {ms} ms")
        run.log(f"ocr      tesseract eng  {len(text)} chars in {ms} ms", "ocr")
        with runtime.session_factory.begin() as session:
            pipeline = _pipeline(session)
            event = pipeline.record_ocr(run.ctx["case_id"], run.ctx["evidence_id"], text)
            _events_detail(run, [event], "Custody event OCR (hash of the encrypted text object)")

    @staticmethod
    def forensics(run: Run) -> None:
        from app.services.evidence_pipeline import make_working_copy
        from app.services.forensics_pipeline import analyse_image, ela_panel_png

        runtime = _runtime()
        copy = make_working_copy(run.options.data)
        with runtime.session_factory.begin() as session:
            pipeline = _pipeline(session)
            case_id, evidence_id = run.ctx["case_id"], run.ctx["evidence_id"]
            others = pipeline.case_phashes(case_id, exclude=evidence_id)
            try:
                result, ms = _timed(analyse_image, copy, others)
            except ValueError as exc:
                run.detail("error", "Forensic analysis failed", text=str(exc))
                return
            bits = result["phash"]["hash_bits"]
            run.detail("phash", f"Perceptual hash ({bits} bits)", hex=result["phash"]["value"],
                       compared=len(others), ms=ms)
            run.detail("similar", "Compared with the other images in this case",
                       matches=result["similar_evidence"], compared=len(others))
            panel_src = None
            if result["ela"] is not None:
                panel = ela_panel_png(copy)
                stored = pipeline.store_object(case_id, evidence_id, "ela_panel", panel)
                result["ela_panel_ref"] = stored.cid
                panel_src = _thumb(panel, width=1200, fmt="PNG")
                run.detail("ela", "Error level analysis (JPEG)", metrics=result["ela"],
                           src=panel_src)
            else:
                run.detail("note", "ELA not applicable", text=" ".join(result["notes"]) or
                           "ELA is reported for JPEG only.")
            recorded = pipeline.record_result(case_id, evidence_id, "FORENSICS", result)
            run.log(f"forensic phash {short(result['phash']['value'], 8)}  compared with "
                    f"{len(others)} item(s)  ela={'yes' if result['ela'] else 'n/a'}  ({ms} ms)",
                    "forensics")
            _events_detail(run, [recorded.event], "Custody event FORENSICS")

    @staticmethod
    def classify(run: Run) -> None:
        from app.services.classification import classify_text, low_confidence_threshold
        from app.services.classifier_model import ClassifierUnavailable

        runtime = _runtime()
        text = run.ctx.get("ocr_text", "")
        try:
            result, ms = _timed(classify_text, text)
        except ClassifierUnavailable as exc:
            run.detail("warning", "Classifier unavailable", text=(
                "The upload endpoint reports classification status 'unavailable' and carries on. "
                f"Server detail: {str(exc)[:200]}"))
            run.log("classify unavailable (model file not found or hash mismatch)", "warn")
            return
        if result["status"] != "ok":
            run.detail("note", "Nothing to classify", text=f"status {result['status']}")
        else:
            model = result.get("model") or {}
            run.detail("scores", "Classifier output", scores=result["scores"],
                       label=result["label"], confidence=result["confidence"],
                       threshold=low_confidence_threshold(), low=result["low_confidence"],
                       language=result["language"], ms=ms,
                       model=f"{model.get('name')} {model.get('version')} "
                             f"(dataset {model.get('dataset_version')})")
            run.log(f"classify {result['label']}  conf={result['confidence']:.2f}  "
                    f"lang={result['language']}  low_conf={result['low_confidence']}  "
                    f"model={model.get('name')} {model.get('version')}  ({ms} ms)", "classify")
        dox = result.get("doxxing") or {}
        run.detail("kv", "Doxxing detector (pattern rules)", rows=[
            ["detected", str(dox.get("detected")), "reported next to the label, never as one"],
            ["identifier kinds", ", ".join(dox.get("match_types") or []) or "none",
             "kinds only: the values are never returned, logged or stored"],
        ])
        with runtime.session_factory.begin() as session:
            pipeline = _pipeline(session)
            recorded = pipeline.record_result(run.ctx["case_id"], run.ctx["evidence_id"],
                                              "CLASSIFY", result)
            _events_detail(run, [recorded.event], "Custody event CLASSIFY")

    @staticmethod
    def severity(run: Run) -> None:
        from app.services.severity import SeverityService

        runtime = _runtime()
        with runtime.session_factory.begin() as session:
            pipeline = _pipeline(session)
            result, ms = _timed(SeverityService(session, pipeline).assess, run.ctx["case_id"])
        run.detail("severity", "Case severity (rules v" + str(result.get("rules_version")) + ")",
                   level=result.get("level"), status=result.get("status"),
                   provisional=result.get("provisional"),
                   possible_level=result.get("possible_level"),
                   rationale=result.get("rationale") or [], factors=result.get("factors") or [],
                   ms=ms)
        run.log(f"severity level={result.get('level')}  status={result.get('status')}  "
                f"provisional={result.get('provisional')}  ({ms} ms)", "severity")

    @staticmethod
    def merkle(run: Run) -> None:
        from app.services.merkle import entry_hashes_from_events, proof_from_json, verify_proof

        runtime = _runtime()
        case_id, evidence_id = run.ctx["case_id"], run.ctx["evidence_id"]
        with runtime.session_factory.begin() as session:
            pipeline = _pipeline(session)
            entry, ms = _timed(pipeline.finish, case_id)
            snap = case_snapshot(session, pipeline.ledger, case_id, focus_subject=evidence_id)
            events = sorted(pipeline.ledger.events_for_case(case_id), key=lambda e: e.case_seq)
            entries = entry_hashes_from_events(events)
            salt = bytes(pipeline.cases.get_case(case_id).case_salt)
            leaf_index = next(i for i, e in enumerate(events)
                              if e.evidence_id == evidence_id and e.stage == "INGEST")
            proof = proof_json(salt, entries, leaf_index)
            ok = verify_proof(salt, entries[leaf_index], proof_from_json(proof), entry.root)
        run.ctx["root"] = entry.root.hex()
        run.detail("tree", f"Case Merkle tree: {len(entries)} leaves, root #{entry.index}",
                   levels=snap["levels"], events=snap["events"], root=entry.root.hex(),
                   proof_leaf=leaf_index, proof=proof, proof_ok=ok, ms=ms)
        run.detail("code", "Rules", text=(
            "leaf_i = SHA-256( 0x00 ‖ case_salt ‖ entry_i )      # one leaf per custody event\n"
            "node   = SHA-256( 0x01 ‖ left ‖ right )             # pairs left to right\n"
            "an unpaired last node is promoted unchanged (never duplicated)\n"
            f"proof for the INGEST leaf (#{leaf_index}): {len(proof)} sibling hashes = O(log n)"))
        run.detail("roots", "Root history (append-only)", roots=snap["roots"])
        run.detail("checks", "Proof", checks=[
            {"label": f"Merkle proof of leaf {leaf_index} recomputes the root", "ok": ok}])
        run.log(f"merkle   {len(entries)} leaves  root #{entry.index} = {entry.root.hex()}",
                "merkle")

    @staticmethod
    def anchor(run: Run) -> None:
        from app.services.blockchain_gateway import anchor_case

        runtime = _runtime()
        gateway, error = _gateway()
        if gateway is None:
            run.detail("warning", "Anchoring " + ("unavailable" if error else "disabled"), text=(
                error or "ETH_RPC_URL or REGISTRY_ADDRESS is not set, so the upload reports "
                "anchor status 'disabled'. Deploy the contract and set REGISTRY_ADDRESS."))
            run.log("anchor   disabled", "warn")
            return
        w3 = gateway._w3
        block_before = int(w3.eth.block_number)
        run.detail("kv", "Chain", rows=[
            ["RPC", str(w3.provider.endpoint_uri) if hasattr(w3.provider, "endpoint_uri")
             else "in-process", "local Anvil node in Docker"],
            ["chain id", str(w3.eth.chain_id), "31337 = local development chain"],
            ["EvidenceRegistry", gateway.address, "deployed with npm run deploy:local"],
            ["anchoring account", gateway.sender, "must be on the contract's anchorer allow-list"],
            ["block before", str(block_before), ""],
        ])
        with runtime.session_factory.begin() as session:
            pipeline = _pipeline(session)
            commitment = pipeline.ledger.commitment_for(run.ctx["case_id"])
            try:
                with session.begin_nested():
                    outcomes, ms = _timed(anchor_case, pipeline.ledger, gateway, run.ctx["case_id"])
            except Exception as exc:
                run.detail("warning", "Anchoring failed: status pending", text=(
                    "Like the upload endpoint, a chain failure never loses the evidence: only "
                    f"the anchoring is rolled back and retried later. Error: {str(exc)[:200]}"))
                run.log(f"anchor   pending ({type(exc).__name__})", "warn")
                return
        contract = gateway._contract
        for outcome in outcomes:
            if outcome.status == "already_recorded":
                run.log(f"anchor   root #{outcome.index} already anchored in block "
                        f"{outcome.block_number}", "chain")
                continue
            receipt = w3.eth.get_transaction_receipt(outcome.tx_hash)
            logs = contract.events.RootAnchored().process_receipt(receipt)
            args = dict(logs[0]["args"]) if logs else {}
            run.detail("tx", f"Transaction for root #{outcome.index} ({outcome.status})",
                       tx_hash=outcome.tx_hash, block=outcome.block_number,
                       gas_used=int(receipt["gasUsed"]), sender=receipt["from"],
                       to=receipt["to"], status=int(receipt["status"]),
                       event={k: (v.hex() if isinstance(v, (bytes, bytearray)) else str(v))
                              for k, v in args.items()},
                       call=f"anchorRoot(commitment, root #{outcome.index}, event_count)")
            run.log(f"anchor   tx {outcome.tx_hash}  block {outcome.block_number}  "
                    f"gas {int(receipt['gasUsed']):,}  RootAnchored(index={args.get('index')})",
                    "chain")
        latest = gateway.latest_anchor(commitment)
        run.detail("checks", "Read back from the contract", checks=[
            {"label": f"latest anchor root equals the case root {short(run.ctx.get('root'))}",
             "ok": latest is not None and latest.root.hex() == run.ctx.get("root")},
            {"label": f"anchors stored for this commitment: {gateway.anchor_count(commitment)}",
             "ok": True},
        ])
        run.detail("note", "What is on the chain", text=(
            "Only the case commitment, the 32-byte root, the event count and the block time. "
            "No case id, file, CID, text or identity. The contract only appends: there is no "
            "function to change or delete an anchor."))

    @staticmethod
    def verify(run: Run) -> None:
        from app.services.blockchain_gateway import check_case_anchors
        from app.services.disclosure import verify_disclosure

        runtime = _runtime()
        gateway, _ = _gateway()
        case_id, evidence_id = run.ctx["case_id"], run.ctx["evidence_id"]
        with runtime.session_factory() as session:
            pipeline = _pipeline(session)
            check = pipeline.verify(case_id)
            checks = [{"label": "Every custody chain re-hashes correctly; case_seq has no gaps; "
                                "every recorded root matches the events", "ok": check.ok}]
            checks += [{"label": p, "ok": False} for p in check.problems]
            if gateway is not None:
                report = check_case_anchors(pipeline.ledger, gateway, case_id)
                checks.append({"label": f"{report.checked} anchored root(s) match the chain "
                                        f"(pending: {report.pending or 'none'})", "ok": report.ok})
                checks += [{"label": p, "ok": False} for p in report.problems]
            original = pipeline.load_evidence(case_id, evidence_id, "original")
            checks.append({"label": "Original fetched from storage, decrypted (GCM tag ok) and "
                                    "its SHA-256 matches", "ok": original == run.options.data})
            package = pipeline.disclose(case_id, evidence_id)
            result = verify_disclosure(package, gateway.verify if gateway else None,
                                       file_bytes=run.options.data)
        run.detail("checks", "Independent verification", checks=checks)
        run.detail("disclosure", "Selective disclosure of this one item",
                   events=len(package["events"]),
                   proof_lengths=[len(e["proof"]) for e in package["events"]],
                   root=package["case_root"], commitment=package["case_commitment"],
                   anchor=package.get("anchor"), consistent=result.consistent,
                   anchored=result.anchored, file_matches=result.file_matches,
                   reasons=result.reasons)
        run.log(f"verify   ledger={'ok' if check.ok else 'FAIL'}  disclosure consistent="
                f"{result.consistent} anchored={result.anchored} file={result.file_matches}",
                "verify")

    @staticmethod
    def summary(run: Run) -> None:
        from app.services.blockchain_gateway import anchor_case
        from app.services.slm_client import get_slm_client
        from app.services.slm_roles import RoleOutputError, parse_sections
        from app.services.summarizer import (
            MAX_SUMMARY_WORDS, SUMMARIZER, _LABEL_AS_FACT, _numbers, build_summary_input,
            summarize_case,
        )
        from app.services.doxxing import detect_doxxing

        runtime = _runtime()
        client = get_slm_client()
        health = client.health() if hasattr(client, "health") else {}
        run.detail("kv", "Model", rows=[
            ["runtime", getattr(client, "base_url", "?"), "Ollama, self-hosted"],
            ["model", client.model, "phi4-mini q4_K_M, about 3 GB in memory"],
            ["reachable / pulled", f"{health.get('reachable')} / {health.get('model_available')}",
             ""],
            ["settings", "temperature 0, fixed seed, "
                         f"{getattr(client, 'threads', '?')} CPU threads", "same input, same text"],
            ["prompt version", SUMMARIZER.version, ""],
        ])
        recorder = _RecordingClient(client)
        case_id = run.ctx["case_id"]
        with runtime.session_factory.begin() as session:
            pipeline = _pipeline(session)
            evidence_text, _ids = build_summary_input(pipeline, case_id)
            run.detail("prompt", "Input written by code (identifiers masked, OCR text fenced)",
                       text=evidence_text, system=SUMMARIZER.system)
            run.log(f"slm      POST {getattr(client, 'base_url', '')}/api/generate  "
                    f"model={client.model}  max_tokens={SUMMARIZER.max_tokens}", "slm")
            ticker = _Ticker(run)
            ticker.start()
            try:
                result = summarize_case(pipeline, case_id, recorder)
            finally:
                ticker.stop()
            gen = recorder.result
            if gen is not None:
                run.detail("slm", "Model answer (raw)", raw=gen.text,
                           prompt_tokens=gen.prompt_tokens,
                           output_tokens=gen.output_tokens, load_s=gen.load_seconds,
                           prompt_s=gen.prompt_seconds, output_s=gen.output_seconds,
                           total_s=gen.total_seconds,
                           rate=gen.output_tokens_per_second)
                run.log(f"slm      {gen.output_tokens} tokens in {gen.total_seconds}s  "
                        f"({gen.output_tokens_per_second} tok/s)", "slm")
                try:
                    sections = parse_sections(gen.text, SUMMARIZER.headings)
                    summary_text = sections.get("SUMMARY", "")
                    missing = sections.get("MISSING INFORMATION", "")
                    extra = sorted(_numbers(summary_text) - _numbers(evidence_text))
                    phrase = _LABEL_AS_FACT.search(summary_text) or _LABEL_AS_FACT.search(missing)
                    words = len(summary_text.split())
                    guard = [
                        {"label": "Answer has exactly the two headings", "ok": True},
                        {"label": "SUMMARY is not empty", "ok": bool(summary_text.strip())},
                        {"label": "Every number in SUMMARY appears in the input"
                                  + (f" (extra: {', '.join(extra)})" if extra else ""),
                         "ok": not extra},
                        {"label": "No phone number, CNIC, e-mail or address in the output",
                         "ok": not (detect_doxxing(summary_text)["detected"]
                                    or detect_doxxing(missing)["detected"])},
                        {"label": "Labels written as 'classified as', not stated as fact"
                                  + (f" (found: '{phrase.group(0)}')" if phrase else ""),
                         "ok": phrase is None},
                        {"label": f"SUMMARY has {words} words (limit {MAX_SUMMARY_WORDS})",
                         "ok": words <= MAX_SUMMARY_WORDS},
                    ]
                except RoleOutputError as exc:
                    guard = [{"label": f"Answer has exactly the two headings ({exc})", "ok": False}]
                run.detail("checks", "Guardrails (code, not the model)", checks=guard)
            run.detail("summary", "Result (docs/interfaces.md section 3)", result=result)
            run.log(f"slm      status={result['status']}  error={result['error']}", "slm")
            if result["status"] == "ready":
                entry = pipeline.finish(case_id)
                run.detail("note", "Recorded", text=(
                    "The summary is stored encrypted and recorded as a case-level SUMMARY custody "
                    f"event, so the case root changes: root #{entry.index} = "
                    f"{short(entry.root.hex(), 12)} covering {entry.event_count} events."))
                gateway, _ = _gateway()
                if gateway is not None:
                    try:
                        with session.begin_nested():
                            outcomes = anchor_case(pipeline.ledger, gateway, case_id)
                        for o in outcomes:
                            if o.status == "anchored":
                                run.log(f"anchor   root #{o.index} tx {o.tx_hash} block "
                                        f"{o.block_number}", "chain")
                                run.detail("tx", f"Root #{o.index} anchored", tx_hash=o.tx_hash,
                                           block=o.block_number, call="anchorRoot(...)")
                    except Exception as exc:
                        run.log(f"anchor   pending ({type(exc).__name__})", "warn")

    @staticmethod
    def tamper(run: Run) -> None:
        from sqlalchemy import text

        from app.database.orm import CaseRootRow
        from app.models.ledger import compute_entry_hash
        from app.services.blockchain_gateway import check_case_anchors
        from app.services.case_ledger import CaseLedger
        from app.services.disclosure import verify_disclosure
        from app.services.merkle import entry_hashes_from_events, merkle_root

        runtime = _runtime()
        gateway, _ = _gateway()
        case_id, evidence_id = run.ctx["case_id"], run.ctx["evidence_id"]

        # Part 1: change ONE byte of the file a victim might later present.
        forged_file = bytearray(run.options.data)
        forged_file[len(forged_file) // 2] ^= 0xFF
        with runtime.session_factory() as session:
            pipeline = _pipeline(session)
            package = pipeline.disclose(case_id, evidence_id)
            res = verify_disclosure(package, None, file_bytes=bytes(forged_file))
        run.detail("checks", "1. A file with one byte changed is presented as the evidence",
                   checks=[{"label": "SHA-256 of the presented file compared with the INGEST hash "
                                     "in the ledger", "ok": bool(res.file_matches)}],
                   expect_fail=True)
        run.log("tamper   file with 1 byte changed -> "
                f"{'MATCHES?!' if res.file_matches else 'rejected: SHA-256 differs from INGEST'}",
                "tamper")

        # Part 2 and 3 run inside a transaction that is rolled back at the end.
        session = runtime.session_factory()
        try:
            ledger = CaseLedger(session)
            events = sorted(ledger.events_for_case(case_id), key=lambda e: e.case_seq)
            chain = [e for e in events if e.evidence_id == evidence_id]
            target = next((e for e in chain if e.stage in ("OCR", "CLASSIFY")), chain[1])
            forged = target.output_hash[:-1] + ("0" if target.output_hash[-1] != "0" else "1")

            # 2. naive: rewrite one output hash
            session.execute(text("UPDATE custody_events SET output_hash = :h "
                                 "WHERE case_id = :c AND case_seq = :s"),
                            {"h": forged, "c": case_id, "s": target.case_seq})
            session.expire_all()  # forget cached rows so the checks read what is in the table
            naive = ledger.verify_case(case_id)
            run.detail("checks", f"2. Attacker edits the {target.stage} record (event "
                                 f"#{target.case_seq}) directly in the database",
                       checks=[{"label": "Database check: re-hash every custody chain",
                                "ok": naive.ok}]
                       + [{"label": p, "ok": False} for p in naive.problems[:3]],
                       expect_fail=True)
            run.log(f"tamper   UPDATE custody_events SET output_hash=… WHERE case_seq="
                    f"{target.case_seq}  -> chain check {'passes?!' if naive.ok else 'FAILS'}",
                    "tamper")

            # 3. careful: re-hash the rest of that chain AND rewrite every stored root
            prev = bytes.fromhex(target.prev_entry_hash)
            for e in chain[chain.index(target):]:
                out = bytes.fromhex(forged if e.case_seq == target.case_seq else e.output_hash)
                new_entry = compute_entry_hash(prev, e.stage, out, e.timestamp_ms)
                session.execute(text("UPDATE custody_events SET prev_entry_hash = :p, "
                                     "entry_hash = :e WHERE case_id = :c AND case_seq = :s"),
                                {"p": prev.hex(), "e": new_entry.hex(), "c": case_id,
                                 "s": e.case_seq})
                prev = new_entry
            session.expire_all()
            forged_events = sorted(ledger.events_for_case(case_id), key=lambda e: e.case_seq)
            entries = entry_hashes_from_events(forged_events)
            salt = bytes(_pipeline(session).cases.get_case(case_id).case_salt)
            rows = session.query(CaseRootRow).filter(CaseRootRow.case_id == case_id).all()
            for row in rows:
                session.execute(text("UPDATE case_roots SET root = :r WHERE case_id = :c "
                                     "AND idx = :i"),
                                {"r": merkle_root(salt, entries[:row.event_count]).hex(),
                                 "c": case_id, "i": row.idx})
            session.expire_all()
            careful = ledger.verify_case(case_id)
            checks = [{"label": "Database check: re-hash every chain and compare the stored roots",
                       "ok": careful.ok}]
            if gateway is not None:
                report = check_case_anchors(ledger, gateway, case_id)
                checks.append({"label": "Blockchain check: compare the stored roots with the "
                                        "roots anchored on Ethereum", "ok": report.ok})
                checks += [{"label": p, "ok": False} for p in report.problems[:3]]
            else:
                checks.append({"label": "No anchoring configured: nothing outside the database "
                                        "can expose this", "ok": False})
            run.detail("checks", "3. A careful attacker re-hashes the chain and rewrites every "
                                 "stored root", checks=checks, expect_fail=True)
            run.log("tamper   chain re-hashed + case_roots rewritten -> database "
                    f"{'fooled' if careful.ok else 'not fooled'}; blockchain "
                    f"{'disagrees: TAMPERING DETECTED' if gateway else 'not configured'}",
                    "tamper")
        finally:
            session.rollback()
            session.close()
        with runtime.session_factory() as session:
            after = _pipeline(session).verify(case_id)
        run.detail("checks", "Rolled back: the real records were never changed", checks=[
            {"label": "Case verifies again after the rollback", "ok": after.ok}])
        run.log("tamper   transaction rolled back; case verifies again", "tamper")


class _RecordingClient:
    """Wraps the SLM client and keeps the last answer so the page can show its timings."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.model = inner.model
        self.result = None

    def generate(self, prompt: str, **kwargs: Any):
        self.result = self._inner.generate(prompt, **kwargs)
        return self.result


class _Ticker:
    """Logs 'still generating' every 5 s while the model works (one answer can take a minute)."""

    def __init__(self, run: Run) -> None:
        self._run = run
        self._stop = threading.Event()

    def start(self) -> None:
        started = time.time()

        def tick() -> None:
            while not self._stop.wait(5):
                self._run.log(f"slm      generating… {round(time.time() - started)} s", "slm")
        threading.Thread(target=tick, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()


# ---- registry -------------------------------------------------------------------------------

def _register(run: Run) -> Run:
    with _runs_lock:
        _runs[run.id] = run
        while len(_runs) > MAX_RUNS:
            oldest = next(iter(_runs))
            if _runs[oldest].status in ("paused", "running"):
                break
            _runs.pop(oldest)
    return run


def new_run(options: RunOptions, *, mode: str = "step", stop_before: Optional[str] = None,
            parent: Optional[Run] = None, reuse_until: Optional[str] = None) -> Run:
    number = next(_counter)
    run = Run(id=f"run-{number}", number=number, options=options, mode=mode,
              stop_before=stop_before, parent=parent.id if parent else None)
    if parent is not None and reuse_until is not None:
        run.ctx = {k: v for k, v in parent.ctx.items()}
        for step in STEP_IDS[:STEP_IDS.index(reuse_until)]:
            run.step_status[step] = "reused"
    _register(run)
    run.start()
    return run


def repeat(parent: Run, step: str) -> Run:
    """Start a run that pauses just before ``step`` (see the module docstring)."""
    if step not in STEP_INFO:
        raise ValueError("unknown step")
    if STEP_INFO[step]["scope"] == "case" and parent.ctx.get("evidence_id"):
        return new_run(parent.options, mode="step", stop_before=step, parent=parent,
                       reuse_until=step)
    return new_run(parent.options, mode="auto", stop_before=step, parent=parent)


def get_run(run_id: str) -> Optional[Run]:
    with _runs_lock:
        return _runs.get(run_id)


def list_runs() -> list:
    with _runs_lock:
        return [r.meta() for r in reversed(_runs.values())]
