"""Merge the per-source interim files into one dataset and make the train/val/test split.

Steps
  1. Read data/interim/<source>.csv for every source marked `used` in taxonomy.yaml.
  2. Cross-source dedupe on the cleaned text. If the copies carry different labels,
     the most severe one wins (taxonomy priority), as the taxonomy document says.
  3. Take out the hard-negative set(s) named in taxonomy.yaml (Source 5, label 4).
  4. Hold out the remaining AMBIGUOUS rows (not used for training).
  5. Stratified split on label + language with the ratios and seed from taxonomy.yaml.
  6. (v2) Split each hard-negative set with its own seeded shuffle: `train_fraction` of it is
     added to train with `train_label` (Neutral); the rest stays held out as the false-alarm
     test. This runs AFTER step 5 and uses a separate random generator, so the train/val/test
     split of every other row is exactly the same as in v1.
  6b.(v3) Split assignment for the pool: a text that was in the version named by
     split.freeze_from keeps that split; new rows follow their source's split_policy
     (train_only / test_only / published / stratified). Without freeze_from and with no
     policies this is exactly the v1/v2 stratified split.
  7. Write data/processed/v<version>/ : train.csv, val.csv, test.csv, ambiguous.csv,
     hard_negatives.csv (held-out part), hard_negatives_train.csv (part added to train),
     stats.md, manifest.json.

Usage (from the project root):  python harmonize/merge_split.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import INTERIM, ROOT, load_taxonomy, pick_label  # noqa: E402


def read_interim(source_id: str) -> pd.DataFrame:
    return pd.read_csv(INTERIM / f"{source_id}.csv", dtype=str, keep_default_na=False, encoding="utf-8")


def cross_source_dedupe(df: pd.DataFrame, tax: dict) -> tuple[pd.DataFrame, dict]:
    """One row per text. Agreeing copies keep the first; conflicting copies take the most severe label."""
    log = {"rows_in": int(len(df))}
    groups = df.groupby("text", sort=False)
    n_sources = groups["source"].transform("nunique")
    n_labels = groups["label"].transform("nunique")
    log["texts_in_more_than_one_source"] = int(df.loc[n_sources > 1, "text"].nunique())
    log["texts_with_conflicting_labels"] = int(df.loc[n_labels > 1, "text"].nunique())

    winner = groups["label"].agg(lambda s: pick_label(set(s), tax))
    df = df.assign(_winner=df["text"].map(winner))
    df = df[df["label"] == df["_winner"]].drop_duplicates(subset=["text"]).drop(columns="_winner")
    df = df.assign(n_sources=df["text"].map(groups["source"].nunique()))
    log["rows_out"] = int(len(df))
    log["rows_removed"] = log["rows_in"] - log["rows_out"]
    return df.reset_index(drop=True), log


def stratified_split(df: pd.DataFrame, keys: list[str], ratios: dict, seed: int) -> pd.Series:
    """Deterministic per-stratum split. Returns a Series of 'train' / 'val' / 'test'.
    Each stratum (e.g. Threat + urdu_script) is shuffled with the seed and cut by the ratios,
    so even small classes get rows in val and test whenever the stratum has 3 or more rows."""
    rng = random.Random(seed)
    split = pd.Series("train", index=df.index)
    for _, idx in sorted(df.groupby(keys).groups.items(), key=lambda kv: str(kv[0])):
        idx = sorted(idx)
        rng.shuffle(idx)
        n = len(idx)
        n_test = round(n * ratios["test"])
        n_val = round(n * ratios["val"])
        if n >= 3:
            n_test, n_val = max(n_test, 1), max(n_val, 1)
        split.loc[idx[:n_test]] = "test"
        split.loc[idx[n_test:n_test + n_val]] = "val"
    return split


def split_hard_negatives(hard: pd.DataFrame, fraction: float, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split one hard-negative set into (part added to train, held-out part).

    Deterministic: the rows are sorted, then shuffled with their own random.Random(seed),
    so this never touches the generator used by stratified_split(). fraction 0 (or missing)
    keeps the whole set held out, which is the v1 behaviour."""
    if hard.empty or not fraction:
        return hard.iloc[0:0], hard
    if not 0 < fraction < 1:
        raise ValueError(f"train_fraction must be between 0 and 1, got {fraction}")
    idx = sorted(hard.index)
    random.Random(seed).shuffle(idx)
    n_train = round(len(idx) * fraction)
    return hard.loc[sorted(idx[:n_train])], hard.loc[sorted(idx[n_train:])]


SPLITS = ("train", "val", "test")
POLICIES = {"stratified", "train_only", "test_only", "published"}
PUBLISHED_TRAIN_FILE = "train.csv"


def load_frozen_splits(version: str | None) -> dict:
    """text -> split for every row of data/processed/<version>/train|val|test.csv."""
    if not version:
        return {}
    folder = ROOT / "data" / "processed" / version
    if not all((folder / f"{name}.csv").exists() for name in SPLITS):
        raise FileNotFoundError(f"split.freeze_from is {version}, but {folder} has no train/val/test. "
                                f"Build {version} first or remove freeze_from.")
    frozen = {}
    for name in SPLITS:
        for text in pd.read_csv(folder / f"{name}.csv", dtype=str, keep_default_na=False,
                                usecols=["text"])["text"]:
            frozen[text] = name
    return frozen


def assign_splits(pool: pd.DataFrame, tax: dict, frozen: dict) -> pd.Series:
    """Split for every pool row: frozen text first, then the source's split_policy."""
    cfg = tax["baseline"]["split"]
    policy = {s["id"]: s.get("split_policy", "stratified") for s in tax["sources"]}
    bad = {p for p in policy.values() if p not in POLICIES}
    if bad:
        raise ValueError(f"unknown split_policy {sorted(bad)}; use one of {sorted(POLICIES)}")
    split = pool["text"].map(frozen).astype(object)  # object: an empty map gives float NaN
    todo = split.isna()
    pol = pool["source"].map(policy).fillna("stratified")
    split[todo & (pol == "train_only")] = "train"
    split[todo & (pol == "test_only")] = "test"
    published = todo & (pol == "published")
    split[published & pool["raw_file"].eq(PUBLISHED_TRAIN_FILE)] = "train"
    held = published & ~pool["raw_file"].eq(PUBLISHED_TRAIN_FILE)
    if held.any():
        # A published test row never goes to train: a stratum too small to cut (1 row) goes to test.
        cut = stratified_split(pool[held], cfg["stratify_on"],
                               {"train": 0.0, "val": 0.5, "test": 0.5}, cfg["seed"])
        split[held] = cut.replace("train", "test")
    rest = split.isna()
    if rest.any():
        split[rest] = stratified_split(pool[rest], cfg["stratify_on"], cfg["ratios"], cfg["seed"])
    return split


def crosstab_md(df: pd.DataFrame, rows: str, cols: str) -> str:
    t = pd.crosstab(df[rows], df[cols], margins=True, margins_name="Total")
    head = "| " + rows + " | " + " | ".join(map(str, t.columns)) + " |"
    sep = "|" + "---|" * (len(t.columns) + 1)
    body = ["| " + str(i) + " | " + " | ".join(f"{v:,}" for v in r) + " |" for i, r in t.iterrows()]
    return "\n".join([head, sep, *body])


def main():
    tax = load_taxonomy()
    out_dir = ROOT / "data" / "processed" / f"v{tax['version']}"
    out_dir.mkdir(parents=True, exist_ok=True)
    used = [s["id"] for s in tax["sources"] if s["status"] == "used"]

    df = pd.concat([read_interim(s) for s in used], ignore_index=True)
    df, dedupe_log = cross_source_dedupe(df, tax)

    cfg = tax["baseline"]["split"]
    amb_tag = tax["ambiguous"]["tag"]
    trainable = {str(lab["id"]) for lab in tax["labels"]}

    # Hard negatives first (they are also AMBIGUOUS), then the remaining AMBIGUOUS rows.
    # Each set is split into a part added to train and a held-out part (step 6).
    is_hard = pd.Series(False, index=df.index)
    hard_to_train, hard_held_out, hard_log = [], [], {}
    for hn in tax.get("hard_negative_sets", []):
        mask = (df["source"] == hn["source"]) & df["original_label"].isin([str(x) for x in hn["original_labels"]])
        mask &= ~is_hard
        is_hard |= mask
        fraction = hn.get("train_fraction", 0)
        to_train, held_out = split_hard_negatives(df[mask], fraction, cfg["seed"])
        if len(to_train):
            if hn.get("train_label") not in trainable:
                raise ValueError(f"hard_negative_sets '{hn['name']}': train_label must be one of {sorted(trainable)}")
            to_train = to_train.assign(label=hn["train_label"])
        hard_to_train.append(to_train)
        hard_held_out.append(held_out)
        hard_log[hn["name"]] = {"rows": int(mask.sum()), "train_fraction": fraction,
                                "train_label": hn.get("train_label"),
                                "added_to_train": int(len(to_train)), "held_out": int(len(held_out))}
    hard_train = pd.concat(hard_to_train) if hard_to_train else df.iloc[0:0]
    hard_test = pd.concat(hard_held_out) if hard_held_out else df.iloc[0:0]

    rest = df[~is_hard]
    ambiguous = rest[rest["label"] == amb_tag]
    pool = rest[rest["label"] != amb_tag].copy()
    frozen = load_frozen_splits(cfg.get("freeze_from"))
    pool["split"] = assign_splits(pool, tax, frozen)
    freeze_log = {}
    if frozen:
        kept = pool["text"].isin(frozen.keys())
        frozen_test = {t for t, sp in frozen.items() if sp == "test"}
        freeze_log = {
            "freeze_from": cfg["freeze_from"],
            "rows_keeping_their_split": int(kept.sum()),
            "earlier_test_rows_still_in_test": int(pool["text"].isin(frozen_test).sum()),
            "earlier_test_rows_total": len(frozen_test),
            "new_rows": int((~kept).sum()),
        }

    # Leakage checks: no text may sit in two splits, and no hard-negative text may be both
    # trained on and used to measure false alarms.
    assert pool.groupby("text")["split"].nunique().max() == 1, "a text appears in more than one split"
    assert not set(hard_train["text"]) & set(hard_test["text"]), "a hard negative is in both train and held-out"
    assert not (set(hard_train["text"]) | set(hard_test["text"])) & set(pool["text"]), \
        "a hard-negative text also appears in train/val/test"

    files = {}
    for name in ["train", "val", "test"]:
        part = pool[pool["split"] == name].drop(columns="split")
        if name == "train":
            part = pd.concat([part, hard_train], ignore_index=True)
        part.to_csv(out_dir / f"{name}.csv", index=False, encoding="utf-8")
        files[name] = int(len(part))
    ambiguous.to_csv(out_dir / "ambiguous.csv", index=False, encoding="utf-8")
    hard_test.to_csv(out_dir / "hard_negatives.csv", index=False, encoding="utf-8")
    hard_train.to_csv(out_dir / "hard_negatives_train.csv", index=False, encoding="utf-8")
    files["ambiguous"] = int(len(ambiguous))
    files["hard_negatives"] = int(len(hard_test))
    files["hard_negatives_train"] = int(len(hard_train))

    manifest = {
        "dataset_version": f"v{tax['version']}",
        "sources": used,
        "seed": cfg["seed"],
        "ratios": cfg["ratios"],
        "stratify_on": cfg["stratify_on"],
        "cross_source_dedupe": dedupe_log,
        "hard_negative_split": hard_log,
        "split_freeze": freeze_log,
        "files": files,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    hn_labels = ", ".join(sorted({str(v["train_label"]) for v in hard_log.values() if v["added_to_train"]})) or "-"
    # Tables count the hard negatives that were added to train, so they match train.csv.
    split_order = pd.CategoricalDtype(["train", "val", "test"], ordered=True)
    pool = pd.concat([pool, hard_train.assign(split="train")], ignore_index=True)
    pool["split"] = pool["split"].astype(split_order)
    md = [
        f"# FardNama dataset {manifest['dataset_version']} — stats",
        "",
        f"Made by `harmonize/merge_split.py` from {', '.join(used)}. "
        f"Split {cfg['ratios']['train']:.0%} / {cfg['ratios']['val']:.0%} / {cfg['ratios']['test']:.0%}, "
        f"stratified on {' + '.join(cfg['stratify_on'])}, seed {cfg['seed']}.",
        "",
        "## Row flow",
        "",
        "| Step | Rows |",
        "|---|---|",
        f"| Interim rows (after within-source cleaning) | {dedupe_log['rows_in']:,} |",
        f"| Removed as cross-source duplicates | {dedupe_log['rows_removed']:,} |",
        f"| Texts found in more than one source | {dedupe_log['texts_in_more_than_one_source']:,} |",
        f"| ...of which had conflicting labels (most severe kept) | {dedupe_log['texts_with_conflicting_labels']:,} |",
        f"| Hard negatives added to train (as {hn_labels}) | {files['hard_negatives_train']:,} |",
        f"| Held out: hard negatives (false-alarm test) | {files['hard_negatives']:,} |",
        f"| Held out: AMBIGUOUS | {files['ambiguous']:,} |",
        f"| Train | {files['train']:,} |",
        f"| Val | {files['val']:,} |",
        f"| Test | {files['test']:,} |",
        "",
        "## Label × split", "", crosstab_md(pool, "label", "split"), "",
        "## Label × language (all splits)", "", crosstab_md(pool, "label", "language"), "",
        "## Language × split", "", crosstab_md(pool, "language", "split"), "",
        "## Source × split", "", crosstab_md(pool, "source", "split"), "",
        "## Notes", "",
        "- Doxxing is not a classifier label (taxonomy v1.2); the backend pattern detector reports it.",
        "- Hard negatives added to train keep original_label 4 and source s5_rizwan, so they can be traced "
        "(see hard_negatives_train.csv). The held-out half is hard_negatives.csv.",
        "- English (Source 3) dominates; report baseline results per language and per source.",
        "- Report results with and without s1_roman_urdu_abuse (suspected synthetic).",
        "- Read these CSVs with dtype=str and keep_default_na=False to be safe.",
        "",
    ]
    (out_dir / "stats.md").write_text("\n".join(md), encoding="utf-8")

    print(f"Wrote {out_dir}")
    for k, v in files.items():
        print(f"  {k:15s} {v:>8,}")
    print("  cross-source:", dedupe_log)


if __name__ == "__main__":
    main()
