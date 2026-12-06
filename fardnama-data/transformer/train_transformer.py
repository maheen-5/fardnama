"""Fine-tune a multilingual transformer on FardNama dataset v3 (FYP-1 Final).

Same job as baseline/train_svm.py, with a transformer instead of TF-IDF + SVM, so the two reports can be
put side by side:

  1. Reads data/processed/v<version>/{train,val,test}.csv (+ hard_negatives.csv), version from taxonomy.yaml.
  2. Fine-tunes a pretrained model (default XLM-R base) for single-label classification.
     Class weights in the loss (default: square root of the "balanced" weights) so Threat and
     Hate_speech are not drowned out by Neutral (80% of train). Full balanced weights (x25 for
     Hate_speech) tend to make fine-tuning unstable; --class-weight balanced is there to try it.
  3. Evaluates on val after every epoch and keeps the epoch with the best val macro-F1.
  4. Temperature scaling on val: one number T so that softmax(logits / T) gives honest probabilities
     (`scores` / `confidence` in docs/interfaces.md). T never changes the predicted label.
  5. Evaluates ONCE on test: the same tables as the SVM report (per class, confusion matrix, per language,
     per source, hard-negative false alarms, calibration quality) plus a comparison with the SVM report
     of the same dataset and config (results/svm_<version>_<config>.json) on the same test rows.
  6. Measures CPU speed for one text at a time with 2 threads (the Oracle VM has 2 OCPUs), because the
     backend will run the model on CPU.
  7. Saves the model folder and a Markdown + JSON report.

Models (--model): xlmr = xlm-roberta-base, mdistilbert = distilbert-base-multilingual-cased
(about twice as fast, usually a little weaker), or any Hugging Face model id. Plain DistilBERT is
English-only and cannot read Urdu, so it is not offered.

Usage (from the project root, normally on a Kaggle GPU; see transformer/README_TRANSFORMER.md):
  python transformer/train_transformer.py                          # XLM-R, config all
  python transformer/train_transformer.py --model mdistilbert
  python transformer/train_transformer.py --limit 400 --epochs 1   # 2-minute smoke run
  python transformer/train_transformer.py --out-dir /kaggle/working

Outputs (under --out-dir, default the project root):
  models/<name>_<version>_<config>/   model + tokenizer + fardnama_meta.json (labels, temperature, max_len)
  results/<name>_<version>_<config>.md   and   .json
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from sklearn.metrics import classification_report, confusion_matrix, f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harmonize"))
sys.path.insert(0, str(ROOT / "baseline"))
from common import load_taxonomy  # noqa: E402
from train_svm import CONFIGS, calibration_report, group_scores, read, report_notes  # noqa: E402

MODELS = {"xlmr": "xlm-roberta-base", "mdistilbert": "distilbert-base-multilingual-cased"}
META_FILE = "fardnama_meta.json"


# ---- plain numpy helpers (tested without torch) ------------------------------------------------

def class_weights(y: pd.Series, labels: list[str], mode: str = "sqrt") -> np.ndarray:
    """Loss weight per label. balanced = n / (k * count), as scikit-learn; sqrt = its square root."""
    counts = y.value_counts()
    balanced = np.array([len(y) / (len(labels) * max(int(counts.get(c, 0)), 1)) for c in labels], dtype=float)
    if mode == "balanced":
        return balanced
    if mode == "sqrt":
        return np.sqrt(balanced)
    if mode == "none":
        return np.ones(len(labels))
    raise ValueError(f"unknown class weight mode {mode!r}; use balanced, sqrt or none")


def softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def nll(logits: np.ndarray, y: np.ndarray, temperature: float) -> float:
    p = softmax(logits / temperature)
    return float(-np.mean(np.log(np.clip(p[np.arange(len(y)), y], 1e-12, None))))


def fit_temperature(logits: np.ndarray, y: np.ndarray) -> float:
    """The T in [0.05, 20] that minimises the negative log-likelihood of softmax(logits / T)."""
    res = minimize_scalar(lambda log_t: nll(logits, y, math.exp(log_t)), bounds=(math.log(0.05), math.log(20)),
                          method="bounded")
    return round(math.exp(res.x), 4)


def bucket_batches(lengths: list[int], batch_size: int, seed: int, bucket: int = 50) -> list[np.ndarray]:
    """Shuffled batches of similar-length texts (less padding = faster), deterministic for a seed.
    Every index appears exactly once."""
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(lengths))
    lengths = np.asarray(lengths)
    batches = []
    for start in range(0, len(idx), batch_size * bucket):
        chunk = idx[start:start + batch_size * bucket]
        chunk = chunk[np.argsort(lengths[chunk], kind="stable")]
        batches += [chunk[i:i + batch_size] for i in range(0, len(chunk), batch_size)]
    order = rng.permutation(len(batches))
    return [batches[i] for i in order]


def false_alarm_summary(pred: np.ndarray) -> dict:
    """Hard negatives (casual profanity) should stay Neutral; anything else is a false alarm."""
    return {
        "rows": int(len(pred)),
        "predicted": {str(k): int(v) for k, v in pd.Series(pred).value_counts().items()},
        "false_alarm_rate": round(float(np.mean(pred != "Neutral")), 4) if len(pred) else None,
    }


def svm_comparison(r: dict, svm: dict | None) -> dict | None:
    """Side-by-side numbers with the SVM report of the same dataset and config."""
    if not svm:
        return None
    rows = [("Test macro-F1", svm["test_macro_f1"], r["test_macro_f1"])]
    for c in r["labels"]:
        if c in svm["test_report"]:
            rows.append((f"{c} F1", svm["test_report"][c]["f1-score"], r["test_report"][c]["f1-score"]))
    for lang, g in r["by_language"].items():
        if lang in svm.get("by_language", {}):
            rows.append((f"{lang} macro-F1", svm["by_language"][lang]["macro_f1"], g["macro_f1"]))
    if svm.get("hard_negatives") and r.get("hard_negatives"):
        rows.append(("Hard-negative false-alarm rate", svm["hard_negatives"]["false_alarm_rate"],
                     r["hard_negatives"]["false_alarm_rate"]))
    if svm.get("calibration_quality") and r.get("calibration_quality"):
        rows.append(("Calibration error (ECE)", svm["calibration_quality"]["ece"], r["calibration_quality"]["ece"]))
    return {
        "svm_report": f"svm_{svm['dataset']}_{svm['config']}",
        "same_test_rows": svm["rows"]["test"] == r["rows"]["test"],
        "rows": [{"measure": m, "svm": round(float(a), 4), "this_model": round(float(b), 4)} for m, a, b in rows],
    }


def fmt_rate(x) -> str:
    return "–" if x is None else f"{x:.1%}"


def to_markdown(r: dict) -> str:
    L, rep, t = r["labels"], r["test_report"], r["training"]
    md = [
        f"# Transformer classifier — {r['model_name']}, dataset {r['dataset']}, config `{r['config']}`",
        "",
        f"Base model: `{r['base_model']}`. Excluded sources: {', '.join(r['excluded_sources']) or 'none'}. "
        f"Rows: train {r['rows']['train']:,}, val {r['rows']['val']:,}, test {r['rows']['test']:,}"
        + (f" (smoke run: --limit {r['limit']})" if r.get("limit") else "") + ".",
        f"Fine-tuning: {t['epochs']} epochs, lr {t['lr']}, batch {t['batch_size']}, max {t['max_len']} tokens, "
        f"class weights `{t['class_weight']}` ({', '.join(f'{c} {w:.2f}' for c, w in zip(L, t['weights']))}), "
        f"seed {t['seed']}. Best val epoch: **{r['best_epoch']}**. "
        f"Temperature (fitted on val): **{r['temperature']}**; labels are the argmax of the logits.",
        "",
        f"## Test macro-F1: **{r['test_macro_f1']}**",
        "",
        "| Class | Precision | Recall | F1 | Test rows |",
        "|---|---|---|---|---|",
        *[f"| {c} | {rep[c]['precision']:.3f} | {rep[c]['recall']:.3f} | {rep[c]['f1-score']:.3f} | "
          f"{int(rep[c]['support']):,} |" for c in L],
        "",
        "## Confusion matrix (rows = true, columns = predicted)",
        "",
        "| true \\ pred | " + " | ".join(L) + " |",
        "|---" * (len(L) + 1) + "|",
        *[f"| {L[i]} | " + " | ".join(f"{v:,}" for v in row) + " |"
          for i, row in enumerate(r["confusion_matrix"]["matrix"])],
        "",
        "## By language",
        "",
        "| Language | Test rows | Macro-F1 | " + " | ".join(f"{c} recall" for c in L) + " |",
        "|---" * (len(L) + 3) + "|",
    ]
    for lang, g in r["by_language"].items():
        rec = [f"{g['per_class'][c]['recall']:.3f}" if c in g["per_class"] else "–" for c in L]
        md.append(f"| {lang} | {g['rows']:,} | {g['macro_f1']} | " + " | ".join(rec) + " |")
    md += ["", "## By source", "", "| Source | Test rows | Macro-F1 |", "|---|---|---|"]
    md += [f"| {s} | {g['rows']:,} | {g['macro_f1']} |" for s, g in r["by_source"].items()]
    if r.get("hard_negatives"):
        h = r["hard_negatives"]
        md += ["", "## Hard negatives (casual profanity, should stay Neutral)", "",
               f"{h['rows']} held-out rows. False-alarm rate: **{fmt_rate(h['false_alarm_rate'])}**. "
               f"Predicted: {h['predicted']}"]
    q = r["calibration_quality"]
    lc = q["low_confidence"]
    md += ["", "## Calibration quality (test set, after temperature scaling)", "",
           "| Measure | Value |", "|---|---|",
           f"| Brier score (0 = perfect) | {q['brier']} |",
           f"| Expected calibration error, top label (0 = perfect) | {q['ece']} |",
           f"| Same, before temperature scaling | {r['ece_before_temperature']} |",
           f"| Mean confidence | {q['mean_confidence']} |",
           f"| Rows below low_confidence threshold {lc['threshold']} | {lc['rows']:,} ({lc['share']:.1%}) |",
           f"| Accuracy below threshold | {lc['accuracy_below']} |",
           f"| Accuracy at or above threshold | {lc['accuracy_at_or_above']} |"]
    if r.get("svm_comparison"):
        c = r["svm_comparison"]
        md += ["", f"## Comparison with the SVM (`{c['svm_report']}`)", "",
               "Same test rows." if c["same_test_rows"] else
               "**Warning: the SVM report has a different number of test rows; the numbers are not comparable.**",
               "", "| Measure | SVM | This model |", "|---|---|---|"]
        md += [f"| {x['measure']} | {x['svm']} | {x['this_model']} |" for x in c["rows"]]
    if r.get("cpu_latency"):
        s = r["cpu_latency"]
        md += ["", "## CPU speed (one text at a time)", "",
               f"{s['texts']} test texts, {s['threads']} CPU threads, on the training machine's CPU "
               f"({s['machine']}), not the Oracle VM: median **{s['median_ms']} ms**, 90th percentile "
               f"{s['p90_ms']} ms per text."]
    md += ["", "## Training history", "", "| Epoch | Train loss | Val macro-F1 | Minutes |", "|---|---|---|---|"]
    md += [f"| {h['epoch']} | {h['train_loss']} | {h['val_macro_f1']} | {h['minutes']} |" for h in r["history"]]
    notes = [n.replace("check the top features", "check the per-language errors") for n in report_notes(r)]
    md += ["", "## Notes for the report", "", *notes, ""]
    return "\n".join(md)


# ---- torch parts ---------------------------------------------------------------------------------

def autocast(torch, device, enabled: bool):
    return torch.autocast(device_type=device.type, dtype=torch.float16, enabled=enabled and device.type == "cuda")


def make_scaler(torch, enabled: bool):
    try:
        return torch.amp.GradScaler("cuda", enabled=enabled)
    except (AttributeError, TypeError):  # older torch
        return torch.cuda.amp.GradScaler(enabled=enabled)


def pad_batch(tokenizer, enc, idx, device):
    batch = tokenizer.pad({k: [enc[k][i] for i in idx] for k in enc.keys()}, return_tensors="pt")
    return {k: v.to(device) for k, v in batch.items()}


def predict_logits(model, tokenizer, texts, max_len: int, batch_size: int, device, fp16: bool) -> np.ndarray:
    """Logits for every text, in input order. Sorted by length inside, which makes it much faster."""
    import torch
    texts = list(texts)
    out = np.zeros((len(texts), model.config.num_labels), dtype=np.float32)
    if not texts:
        return out
    enc = tokenizer(texts, truncation=True, max_length=max_len)
    order = np.argsort([len(x) for x in enc["input_ids"]], kind="stable")
    model.eval()
    with torch.no_grad():
        for start in range(0, len(order), batch_size):
            idx = order[start:start + batch_size]
            with autocast(torch, device, fp16):
                logits = model(**pad_batch(tokenizer, enc, idx, device)).logits
            out[idx] = logits.float().cpu().numpy()
    return out


def predict_with_confidence(model, tokenizer, meta: dict, texts, device=None, batch_size: int = 32):
    """(labels, probabilities, confidence) the way the backend should read a saved model folder."""
    import torch
    device = device or torch.device("cpu")
    logits = predict_logits(model, tokenizer, texts, meta["max_len"], batch_size, device, fp16=False)
    proba = softmax(logits / meta["temperature"])
    labels = np.array(meta["labels"])[proba.argmax(axis=1)]
    return labels, proba, proba.max(axis=1)


def train_model(model, tokenizer, train: pd.DataFrame, val: pd.DataFrame, labels: list[str], args, device,
                log=print):
    """Fine-tune; keep the weights of the epoch with the best val macro-F1. Returns (history, best_epoch,
    best val logits)."""
    import torch
    from transformers import get_linear_schedule_with_warmup

    fp16 = device.type == "cuda" and not args.no_fp16
    lab2id = {c: i for i, c in enumerate(labels)}
    y = train["label"].map(lab2id).to_numpy()
    enc = tokenizer(list(train["text"]), truncation=True, max_length=args.max_len)
    lengths = [len(x) for x in enc["input_ids"]]
    weights = class_weights(train["label"], labels, args.class_weight)
    loss_fn = torch.nn.CrossEntropyLoss(weight=torch.tensor(weights, dtype=torch.float, device=device))

    no_decay = ("bias", "LayerNorm.weight", "layer_norm.weight")
    groups = [
        {"params": [p for n, p in model.named_parameters() if not any(k in n for k in no_decay)],
         "weight_decay": args.weight_decay},
        {"params": [p for n, p in model.named_parameters() if any(k in n for k in no_decay)], "weight_decay": 0.0},
    ]
    optimizer = torch.optim.AdamW(groups, lr=args.lr)
    total = math.ceil(len(y) / args.batch_size) * args.epochs
    scheduler = get_linear_schedule_with_warmup(optimizer, int(total * args.warmup), total)
    scaler = make_scaler(torch, fp16)

    history, best_f1, best_epoch, best_state, best_val_logits = [], -1.0, 0, None, None
    for epoch in range(1, args.epochs + 1):
        model.train()
        t0, running, n = time.time(), 0.0, 0
        batches = bucket_batches(lengths, args.batch_size, args.seed + epoch)
        for step, idx in enumerate(batches, 1):
            target = torch.as_tensor(y[idx], device=device)
            with autocast(torch, device, fp16):
                logits = model(**pad_batch(tokenizer, enc, idx, device)).logits
            loss = loss_fn(logits.float(), target)
            optimizer.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            running, n = running + float(loss.detach()), n + 1
            if step % args.log_every == 0:
                log(f"  epoch {epoch} step {step}/{len(batches)}  loss {running / n:.4f}  "
                    f"({(time.time() - t0) / 60:.1f} min)")
        val_logits = predict_logits(model, tokenizer, val["text"], args.max_len, args.eval_batch_size, device, fp16)
        val_pred = np.array(labels)[val_logits.argmax(axis=1)]
        f1 = float(f1_score(val["label"], val_pred, labels=labels, average="macro", zero_division=0))
        history.append({"epoch": epoch, "train_loss": round(running / max(n, 1), 4), "val_macro_f1": round(f1, 4),
                        "minutes": round((time.time() - t0) / 60, 1)})
        log(f"  epoch {epoch}: train loss {running / max(n, 1):.4f}, val macro-F1 {f1:.4f}")
        if f1 > best_f1:
            best_f1, best_epoch, best_val_logits = f1, epoch, val_logits
            best_state = {k: v.detach().to("cpu", copy=True) for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    return history, best_epoch, best_val_logits


def cpu_latency(model, tokenizer, texts, max_len: int, threads: int = 2) -> dict:
    """Milliseconds per text, one text at a time, on CPU with `threads` threads (Oracle VM: 2 OCPUs)."""
    import platform
    import torch
    cpu_model = copy.deepcopy(model).to("cpu").float().eval()
    old = torch.get_num_threads()
    torch.set_num_threads(threads)
    times = []
    try:
        with torch.no_grad():
            for text in texts:
                enc = tokenizer(text, truncation=True, max_length=max_len, return_tensors="pt")
                t0 = time.perf_counter()
                cpu_model(**enc)
                times.append((time.perf_counter() - t0) * 1000)
    finally:
        torch.set_num_threads(old)
    times = times[1:] or times  # the first call includes warm-up
    return {"texts": len(texts), "threads": threads, "machine": platform.processor() or platform.machine(),
            "median_ms": round(statistics.median(times), 1),
            "p90_ms": round(float(np.percentile(times, 90)), 1)}


def run(model, tokenizer, data: dict, labels: list[str], args, device, info: dict, log=print):
    """Train, calibrate, evaluate. `data` has train/val/test DataFrames and optional hard_negatives."""
    train, val, test, hn = data["train"], data["val"], data["test"], data.get("hard_negatives")
    history, best_epoch, val_logits = train_model(model, tokenizer, train, val, labels, args, device, log)
    lab2id = {c: i for i, c in enumerate(labels)}
    temperature = fit_temperature(val_logits, val["label"].map(lab2id).to_numpy())
    log(f"  best epoch {best_epoch}, temperature {temperature}")

    fp16 = device.type == "cuda" and not args.no_fp16
    test_logits = predict_logits(model, tokenizer, test["text"], args.max_len, args.eval_batch_size, device, fp16)
    pred = np.array(labels)[test_logits.argmax(axis=1)]
    proba = softmax(test_logits / temperature)
    threshold = info["threshold"]

    result = {
        **{k: v for k, v in info.items() if k != "threshold"},
        "rows": {"train": len(train), "val": len(val), "test": len(test)},
        "labels": labels,
        "training": {"epochs": args.epochs, "lr": args.lr, "batch_size": args.batch_size, "max_len": args.max_len,
                     "class_weight": args.class_weight,
                     "weights": [round(float(w), 4) for w in class_weights(train["label"], labels, args.class_weight)],
                     "warmup": args.warmup, "weight_decay": args.weight_decay, "seed": args.seed, "fp16": fp16},
        "history": history,
        "best_epoch": best_epoch,
        "temperature": temperature,
        "test_macro_f1": round(float(f1_score(test["label"], pred, labels=labels, average="macro",
                                              zero_division=0)), 4),
        "test_report": classification_report(test["label"], pred, labels=labels, output_dict=True, zero_division=0),
        "confusion_matrix": {"labels": labels, "matrix": confusion_matrix(test["label"], pred, labels=labels).tolist()},
        "by_language": group_scores(test, pred, "language", labels),
        "by_source": group_scores(test, pred, "source", labels),
        "calibration_quality": calibration_report(test["label"], pred, proba, labels, threshold),
        "ece_before_temperature": calibration_report(test["label"], pred, softmax(test_logits), labels,
                                                     threshold)["ece"],
    }
    if hn is not None and len(hn):
        hn_logits = predict_logits(model, tokenizer, hn["text"], args.max_len, args.eval_batch_size, device, fp16)
        result["hard_negatives"] = false_alarm_summary(np.array(labels)[hn_logits.argmax(axis=1)])
    if args.latency_texts:
        sample = test["text"].sample(n=min(args.latency_texts, len(test)), random_state=args.seed).tolist()
        result["cpu_latency"] = cpu_latency(model, tokenizer, sample, args.max_len)
    return result, temperature


def set_seed(seed: int):
    import torch
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def load_split(data_dir: Path, split: str, exclude: list[str], limit: int | None, seed: int) -> pd.DataFrame:
    df = read(data_dir / f"{split}.csv")
    df = df[~df["source"].isin(exclude)]
    if limit and len(df) > limit:
        df = df.sample(n=limit, random_state=seed)
    return df.reset_index(drop=True)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="xlmr", help="xlmr, mdistilbert, or a Hugging Face model id")
    ap.add_argument("--config", default="all", choices=list(CONFIGS))
    ap.add_argument("--data-dir", type=Path, default=None, help="default data/processed/v<version>")
    ap.add_argument("--out-dir", type=Path, default=ROOT, help="where models/ and results/ are written")
    ap.add_argument("--svm-report", type=Path, default=None,
                    help="default results/svm_<version>_<config>.json under the project root")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--eval-batch-size", type=int, default=128)
    ap.add_argument("--max-len", type=int, default=128)
    ap.add_argument("--class-weight", default="sqrt", choices=["sqrt", "balanced", "none"])
    ap.add_argument("--warmup", type=float, default=0.06)
    ap.add_argument("--weight-decay", type=float, default=0.01)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--limit", type=int, default=None, help="use at most N rows per split (smoke run)")
    ap.add_argument("--latency-texts", type=int, default=100, help="texts for the CPU speed check (0 = skip)")
    ap.add_argument("--log-every", type=int, default=200)
    ap.add_argument("--no-fp16", action="store_true")
    return ap.parse_args(argv)


def main(argv=None):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    args = parse_args(argv)
    tax = load_taxonomy()
    version = f"v{tax['version']}"
    data_dir = args.data_dir or ROOT / "data" / "processed" / version
    exclude = CONFIGS[args.config]
    set_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type == "cpu" and not args.limit:
        print("WARNING: no GPU found; a full run on CPU takes days. Use --limit for a smoke run.")

    data = {s: load_split(data_dir, s, exclude, args.limit, args.seed) for s in ("train", "val", "test")}
    hn_path = data_dir / "hard_negatives.csv"
    if hn_path.exists():
        data["hard_negatives"] = read(hn_path)
    order = [str(item["id"]) for item in tax["labels"]]
    labels = [c for c in order if c in set(data["train"]["label"])]
    base = MODELS.get(args.model, args.model)
    name = args.model if args.model in MODELS else Path(base).name
    stem = f"{name}_{version}_{args.config}" + ("_smoke" if args.limit else "")
    print(f"=== {base} on {version} config '{args.config}' ({device}): train {len(data['train']):,} / "
          f"val {len(data['val']):,} / test {len(data['test']):,} ===")
    print("labels:", labels)

    tokenizer = AutoTokenizer.from_pretrained(base)
    model = AutoModelForSequenceClassification.from_pretrained(
        base, num_labels=len(labels), id2label=dict(enumerate(labels)), label2id={c: i for i, c in enumerate(labels)})
    model.to(device)

    import transformers
    info = {"model_name": name, "base_model": base, "config": args.config, "dataset": version,
            "excluded_sources": exclude, "limit": args.limit, "threshold":
            float(tax["baseline"].get("low_confidence_threshold", 0.5)),
            "versions": {"torch": torch.__version__, "transformers": transformers.__version__}}
    result, temperature = run(model, tokenizer, data, labels, args, device, info)

    svm_path = args.svm_report or ROOT / "results" / f"svm_{version}_{args.config}.json"
    svm = json.loads(svm_path.read_text(encoding="utf-8")) if svm_path.exists() else None
    result["svm_comparison"] = None if args.limit else svm_comparison(result, svm)
    if svm is None:
        print(f"  (no SVM comparison: {svm_path} not found)")

    model_dir = args.out_dir / "models" / stem
    results_dir = args.out_dir / "results"
    model_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(model_dir)
    tokenizer.save_pretrained(model_dir)
    meta = {"labels": labels, "temperature": temperature, "max_len": args.max_len, "base_model": base,
            "dataset": version, "config": args.config, "low_confidence_threshold": info["threshold"]}
    (model_dir / META_FILE).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (results_dir / f"{stem}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    (results_dir / f"{stem}.md").write_text(to_markdown(result), encoding="utf-8")
    print(f"\ntest macro-F1 = {result['test_macro_f1']}  ->  {results_dir / (stem + '.md')}")
    print(f"model -> {model_dir}")
    return result


if __name__ == "__main__":
    main()
