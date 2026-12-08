"""Row-by-row comparison of the SVM and the transformer (XLM-R) on the same test set (Section 7).

The two training reports give each model's scores. This script answers what they cannot:
  1. Agreement: on how many test rows are both right, only one right, or both wrong (overall, per language, per
     label). An exact McNemar test on the rows where only one model is right says whether the difference between
     the two models is larger than chance.
  2. Code-mixed text: rows that mix Roman Urdu and English words (a simple word-list check, see is_code_mixed()),
     with both models' scores on them. This is the error analysis the plan asks for.
  3. The most common mistakes of each model (true label -> predicted label).
  4. Examples: rows the transformer fixes, rows it breaks, and false Threat alarms made by both models.

Usage (from fardnama-data/, on a laptop CPU; needs torch + transformers, about 20-40 minutes for 14,556 rows):
  python transformer/compare_models.py
  python transformer/compare_models.py --limit 500          # quick check
Defaults: models/svm_v6_all.joblib, models/xlmr_v6_all/, data/processed/v6/test.csv, --config all.
Writes results/compare_svm_xlmr_v6_all.md and .json.

Taxonomy v1.2 note (section 7): no_s1 is the benchmark config, not all. --config must match
whatever --svm/--xlmr were actually trained on, since it decides which test rows are excluded
before comparing (same source list as train_svm.py's CONFIGS). Pass --config no_s1 --svm
models/svm_v6_no_s1.joblib --xlmr models/xlmr_v6_no_s1 once an xlmr_v6_no_s1 model exists. Either
config: Roman Urdu has 0 Threat test rows and Urdu-script has only 16 Hate_speech test rows, so
those by_language/by_label cells are unmeasured or high-variance, not stable metrics. The model
has 4 labels; Doxxing is not a classifier label.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest
from sklearn.metrics import f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harmonize"))
sys.path.insert(0, str(ROOT / "baseline"))
sys.path.insert(0, str(ROOT / "transformer"))
from train_svm import CONFIGS, read  # noqa: E402

# Common words of each language, enough to tell a code-mixed line from a plain one. Words that are common in BOTH
# languages ("to", "me", "is", "main", "ho", "ye", "wo") are left out of both lists on purpose.
ROMAN_URDU_WORDS = {
    "hai", "hain", "hoon", "ka", "ki", "ke", "ko", "se", "ne", "mein", "tum", "tujhe", "tumhe", "aap", "yeh",
    "woh", "nahi", "nahin", "kya", "kyun", "aur", "bhi", "hum", "mera", "meri", "tera", "teri", "tumhara", "phir",
    "wala", "wali", "raha", "rahe", "rahi", "dunga", "denge", "karo", "kar", "kr", "bhai", "yar", "yaar", "abhi",
    "sab", "kuch", "bohat", "bahut",
}
ENGLISH_WORDS = {
    "the", "and", "you", "your", "are", "was", "will", "this", "that", "with", "not", "what", "why", "for",
    "have", "they", "them", "just", "but", "all", "from", "would", "should", "please", "sorry", "thanks",
}
_WORD = re.compile(r"[a-z]+")


def is_code_mixed(text: str) -> bool:
    """True when a Latin-script line has at least one common Roman Urdu word AND one common English word."""
    words = set(_WORD.findall(text.lower()))
    return bool(words & ROMAN_URDU_WORDS) and bool(words & ENGLISH_WORDS)


def agreement(y, a, b) -> dict:
    """Counts of rows where both models are right, only A, only B, or neither; plus an exact McNemar test."""
    y, a, b = np.asarray(y), np.asarray(a), np.asarray(b)
    ra, rb = a == y, b == y
    only_a, only_b = int(np.sum(ra & ~rb)), int(np.sum(~ra & rb))
    p = binomtest(only_a, only_a + only_b, 0.5).pvalue if only_a + only_b else 1.0
    return {"rows": int(len(y)), "both_right": int(np.sum(ra & rb)), "only_svm_right": only_a,
            "only_xlmr_right": only_b, "both_wrong": int(np.sum(~ra & ~rb)), "mcnemar_p": round(float(p), 6)}


def scores(y, pred, labels) -> dict:
    present = [c for c in labels if c in set(y)]
    return {"rows": int(len(y)), "accuracy": round(float(np.mean(np.asarray(y) == np.asarray(pred))), 4),
            "macro_f1": round(float(f1_score(y, pred, labels=present, average="macro", zero_division=0)), 4)}


def top_errors(y, pred, n: int = 5) -> list[dict]:
    wrong = pd.DataFrame({"true": y, "pred": pred})
    wrong = wrong[wrong["true"] != wrong["pred"]]
    counts = wrong.value_counts().head(n)
    return [{"true": t, "pred": p, "rows": int(c)} for (t, p), c in counts.items()]


def examples(df: pd.DataFrame, mask, n: int, seed: int) -> list[dict]:
    pick = df[mask]
    pick = pick.sample(n=min(n, len(pick)), random_state=seed) if len(pick) else pick
    return [{"text": t[:160], "label": lab, "svm": s, "xlmr": x, "language": lang, "source": src}
            for t, lab, s, x, lang, src in zip(pick["text"], pick["label"], pick["svm"], pick["xlmr"],
                                               pick["language"], pick["source"])]


def compare(test: pd.DataFrame, svm_pred, xlmr_pred, labels: list[str], n_examples: int = 8, seed: int = 42) -> dict:
    df = test.assign(svm=np.asarray(svm_pred), xlmr=np.asarray(xlmr_pred)).reset_index(drop=True)
    y = df["label"].to_numpy()
    df["code_mixed"] = [lang != "urdu_script" and is_code_mixed(t) for t, lang in zip(df["text"], df["language"])]
    out = {"rows": int(len(df)), "labels": labels,
           "overall": {"svm": scores(y, df["svm"], labels), "xlmr": scores(y, df["xlmr"], labels),
                       "agreement": agreement(y, df["svm"], df["xlmr"])},
           "by_language": {}, "by_label": {}}
    for lang, g in df.groupby("language"):
        out["by_language"][str(lang)] = {"svm": scores(g["label"], g["svm"], labels),
                                         "xlmr": scores(g["label"], g["xlmr"], labels),
                                         "agreement": agreement(g["label"], g["svm"], g["xlmr"])}
    for lab in labels:
        g = df[df["label"] == lab]
        if len(g):
            out["by_label"][lab] = agreement(g["label"], g["svm"], g["xlmr"])
    cm = df[df["code_mixed"]]
    out["code_mixed"] = {"definition": "Latin-script row with at least one common Roman Urdu word and one common "
                                       "English word (word lists in compare_models.py)",
                         "rows": int(len(cm)),
                         "by_language": cm["language"].value_counts().to_dict(),
                         "svm": scores(cm["label"], cm["svm"], labels) if len(cm) else None,
                         "xlmr": scores(cm["label"], cm["xlmr"], labels) if len(cm) else None,
                         "agreement": agreement(cm["label"], cm["svm"], cm["xlmr"]) if len(cm) else None}
    out["top_errors"] = {"svm": top_errors(y, df["svm"]), "xlmr": top_errors(y, df["xlmr"])}
    right_s, right_x = df["svm"] == df["label"], df["xlmr"] == df["label"]
    out["examples"] = {
        "xlmr_fixes": examples(df, right_x & ~right_s, n_examples, seed),
        "xlmr_breaks": examples(df, right_s & ~right_x, n_examples, seed),
        "code_mixed_both_wrong": examples(df, df["code_mixed"] & ~right_s & ~right_x, n_examples, seed),
        "threat_false_alarm_both": examples(df, (df["label"] != "Threat") & (df["svm"] == "Threat")
                                            & (df["xlmr"] == "Threat"), n_examples, seed),
    }
    return out


def verdict(p: float) -> str:
    return "larger than chance (p < 0.05)" if p < 0.05 else "not clearly larger than chance (p ≥ 0.05)"


def to_markdown(r: dict) -> str:
    o, a = r["overall"], r["overall"]["agreement"]
    md = [f"# SVM vs XLM-R, row by row — dataset {r['dataset']}, config `{r['config']}`", "",
          f"Same {r['rows']:,} test rows for both models. SVM: `{r['svm_model']}`. XLM-R: `{r['xlmr_model']}`"
          + (f" (quick check: --limit {r['limit']})" if r.get("limit") else "") + ".", "",
          "## Overall", "",
          "| Model | Accuracy | Macro-F1 |", "|---|---|---|",
          f"| SVM | {o['svm']['accuracy']} | {o['svm']['macro_f1']} |",
          f"| XLM-R | {o['xlmr']['accuracy']} | {o['xlmr']['macro_f1']} |", "",
          "| Both right | Only SVM right | Only XLM-R right | Both wrong |", "|---|---|---|---|",
          f"| {a['both_right']:,} | {a['only_svm_right']:,} | {a['only_xlmr_right']:,} | {a['both_wrong']:,} |", "",
          f"Exact McNemar test on the rows where only one model is right: p = {a['mcnemar_p']}, so the difference "
          f"is {verdict(a['mcnemar_p'])}. The test counts right and wrong rows, so it is dominated by Neutral "
          f"(about 80% of the rows); the per-label table below shows where the models really differ.", "",
          "## By language", "",
          "| Language | Rows | SVM macro-F1 | XLM-R macro-F1 | Only SVM right | Only XLM-R right | McNemar p |",
          "|---|---|---|---|---|---|---|"]
    for lang, g in r["by_language"].items():
        ag = g["agreement"]
        md.append(f"| {lang} | {ag['rows']:,} | {g['svm']['macro_f1']} | {g['xlmr']['macro_f1']} | "
                  f"{ag['only_svm_right']:,} | {ag['only_xlmr_right']:,} | {ag['mcnemar_p']} |")
    md += ["", "## By true label", "",
           "Rows of one true label: \"only XLM-R right\" above \"only SVM right\" means XLM-R finds more of that "
           "label; for Neutral it means fewer false alarms.", "",
           "| Label | Rows | Only SVM right | Only XLM-R right | Both wrong | McNemar p |", "|---|---|---|---|---|---|"]
    md += [f"| {lab} | {g['rows']:,} | {g['only_svm_right']:,} | {g['only_xlmr_right']:,} | {g['both_wrong']:,} | "
           f"{g['mcnemar_p']} |" for lab, g in r["by_label"].items()]
    c = r["code_mixed"]
    md += ["", "## Code-mixed Roman Urdu / English", "", f"Definition: {c['definition']}.", ""]
    if c["rows"]:
        ag = c["agreement"]
        md += [f"{c['rows']:,} rows ({', '.join(f'{k} {v:,}' for k, v in c['by_language'].items())}).", "",
               "| Model | Accuracy | Macro-F1 |", "|---|---|---|",
               f"| SVM | {c['svm']['accuracy']} | {c['svm']['macro_f1']} |",
               f"| XLM-R | {c['xlmr']['accuracy']} | {c['xlmr']['macro_f1']} |", "",
               f"Only SVM right: {ag['only_svm_right']:,} · only XLM-R right: {ag['only_xlmr_right']:,} · "
               f"both wrong: {ag['both_wrong']:,} · McNemar p = {ag['mcnemar_p']}."]
    else:
        md.append("No code-mixed rows found.")
    md += ["", "## Most common mistakes", "", "| Model | True → predicted | Rows |", "|---|---|---|"]
    for m, name in (("svm", "SVM"), ("xlmr", "XLM-R")):
        md += [f"| {name} | {e['true']} → {e['pred']} | {e['rows']:,} |" for e in r["top_errors"][m]]
    titles = {"xlmr_fixes": "XLM-R right, SVM wrong", "xlmr_breaks": "SVM right, XLM-R wrong",
              "code_mixed_both_wrong": "Code-mixed rows both models get wrong",
              "threat_false_alarm_both": "False Threat alarms made by both models"}
    md += ["", "## Examples (random sample, text cut at 160 characters)"]
    for key, name in titles.items():
        md += ["", f"### {name}", "", "| Text | True | SVM | XLM-R | Language |", "|---|---|---|---|---|"]
        rows = r["examples"][key]
        md += [f"| {e['text'].replace('|', '/')} | {e['label']} | {e['svm']} | {e['xlmr']} | {e['language']} |"
               for e in rows] or ["| (none) | | | | |"]
    md += ["", "Examples come from public datasets and may contain abusive language.", ""]
    return "\n".join(md)


def run_models(args, test: pd.DataFrame):
    """SVM and XLM-R labels for every test row (XLM-R on CPU, in blocks so progress is visible)."""
    import joblib
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    from train_svm import predict_with_confidence as svm_predict
    from train_transformer import META_FILE
    from train_transformer import predict_with_confidence as xlmr_predict

    t0 = time.time()
    svm_pred = svm_predict(joblib.load(args.svm), test["text"])[0]
    print(f"SVM done in {time.time() - t0:.0f} s")

    meta = json.loads((args.xlmr / META_FILE).read_text(encoding="utf-8"))
    tokenizer = AutoTokenizer.from_pretrained(args.xlmr)
    model = AutoModelForSequenceClassification.from_pretrained(args.xlmr).eval()
    t0 = time.time()
    texts, parts, block = test["text"].tolist(), [], 1000
    for start in range(0, len(texts), block):
        parts.append(xlmr_predict(model, tokenizer, meta, texts[start:start + block],
                                  device=torch.device("cpu"), batch_size=32)[0])
        done = min(start + block, len(texts))
        minutes = (time.time() - t0) / 60
        print(f"  XLM-R {done:,}/{len(texts):,} rows, {minutes:.1f} min"
              + (f", about {minutes / done * (len(texts) - done):.0f} min left" if done < len(texts) else ""),
              flush=True)
    print(f"XLM-R done in {(time.time() - t0) / 60:.1f} min")
    return svm_pred, np.concatenate(parts), meta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--svm", type=Path, default=ROOT / "models" / "svm_v6_all.joblib")
    ap.add_argument("--xlmr", type=Path, default=ROOT / "models" / "xlmr_v6_all")
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data" / "processed" / "v6")
    ap.add_argument("--config", default="all", choices=list(CONFIGS),
                    help="source-exclusion config the test rows are filtered to, matching whatever "
                         "--svm/--xlmr were trained on (taxonomy v1.2 section 7.1: no_s1 is the "
                         "benchmark config, not all)")
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "compare_svm_xlmr_v6_all")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--examples", type=int, default=8)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--predictions", type=Path, default=ROOT / "data" / "predictions" / "svm_xlmr_v6_all_test.csv",
                    help="per-row predictions are saved here (data/ is gitignored)")
    ap.add_argument("--reuse", action="store_true", help="read --predictions instead of running the models again")
    args = ap.parse_args(argv)

    test = read(args.data_dir / "test.csv")
    test = test[~test["source"].isin(CONFIGS[args.config])].reset_index(drop=True)
    if args.limit and len(test) > args.limit:
        test = test.sample(n=args.limit, random_state=args.seed).reset_index(drop=True)
    print(f"{len(test):,} test rows")
    pred_file = args.predictions.with_name(args.predictions.stem + ("_limit" if args.limit else "") + ".csv")

    if args.reuse:
        saved = read(pred_file)
        if saved["text"].tolist() != test["text"].tolist():
            raise SystemExit(f"{pred_file} does not match the test rows; run once without --reuse")
        svm_pred, xlmr_pred = saved["svm"].to_numpy(), saved["xlmr"].to_numpy()
        meta = json.loads((args.xlmr / "fardnama_meta.json").read_text(encoding="utf-8"))
        print(f"reusing predictions from {pred_file}")
    else:
        svm_pred, xlmr_pred, meta = run_models(args, test)
        pred_file.parent.mkdir(parents=True, exist_ok=True)
        test.assign(svm=svm_pred, xlmr=xlmr_pred).to_csv(pred_file, index=False, encoding="utf-8")
        print(f"predictions saved to {pred_file} (rerun the analysis with --reuse)")

    result = compare(test, svm_pred, xlmr_pred, meta["labels"], args.examples, args.seed)
    result.update({"dataset": meta.get("dataset", "v6"), "config": args.config,
                   "svm_model": args.svm.name, "xlmr_model": args.xlmr.name, "limit": args.limit})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    stem = args.out.with_name(args.out.name + ("_limit" if args.limit else ""))
    stem.with_suffix(".json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    stem.with_suffix(".md").write_text(to_markdown(result), encoding="utf-8")
    a = result["overall"]["agreement"]
    print(f"only SVM right {a['only_svm_right']:,}, only XLM-R right {a['only_xlmr_right']:,}, "
          f"McNemar p = {a['mcnemar_p']}  ->  {stem.with_suffix('.md')}")


if __name__ == "__main__":
    main()
