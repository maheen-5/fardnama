"""Source 12: Civil Comments (Kaggle jigsaw-unintended-bias-in-toxicity-classification), English, CC0.

train.csv (~800 MB) columns used: id, target (overall toxicity), comment_text, threat (0-1 share of
annotators), toxicity_annotator_count.
  Threat    : threat >= 0.5 and toxicity_annotator_count >= 4; seed-42 sample of at most 3,000
  AMBIGUOUS : 0.3 <= threat < 0.5 (held out of training; kept for review)
  Neutral   : target < 0.1 and threat < 0.1; seed-42 sample of 3,000
Read in chunks with usecols, in two passes, so the big Neutral pool is never held in memory with its
text: pass 1 reads only the numeric columns and picks the ids, pass 2 reads the text of those ids.
split_policy: stratified (the default ratios); all rows are English.
"""
import pandas as pd

from common import RAW, build_interim, report, write_interim

SOURCE = "s12_civil_comments"
TRAIN = RAW / SOURCE / "train.csv"
SEED = 42
THREAT_MIN, AMBIG_MIN, NEUTRAL_MAX, MIN_ANNOTATORS = 0.5, 0.3, 0.1, 4
MAX_THREAT, N_NEUTRAL = 3000, 3000
CHUNK = 200_000


def pick_ids() -> tuple[pd.DataFrame, dict]:
    parts = []
    for chunk in pd.read_csv(TRAIN, usecols=["id", "target", "threat", "toxicity_annotator_count"],
                             chunksize=CHUNK, encoding="utf-8"):
        chunk = chunk.dropna(subset=["target", "threat", "toxicity_annotator_count"])
        keep = (chunk.threat >= AMBIG_MIN) | ((chunk.target < NEUTRAL_MAX) & (chunk.threat < NEUTRAL_MAX))
        parts.append(chunk[keep])
    meta = pd.concat(parts, ignore_index=True)
    is_threat = (meta.threat >= THREAT_MIN) & (meta.toxicity_annotator_count >= MIN_ANNOTATORS)
    is_ambig = (meta.threat >= AMBIG_MIN) & (meta.threat < THREAT_MIN)
    is_neutral = (meta.target < NEUTRAL_MAX) & (meta.threat < NEUTRAL_MAX)
    counts = {"threat_qualifying": int(is_threat.sum()),
              "threat_ge_0.5_but_under_4_annotators": int(((meta.threat >= THREAT_MIN) & ~is_threat).sum()),
              "ambiguous_qualifying": int(is_ambig.sum()),
              "neutral_pool": int(is_neutral.sum())}
    threat = meta[is_threat].sample(n=min(MAX_THREAT, len(meta[is_threat])), random_state=SEED).assign(original_label="threat")
    ambiguous = meta[is_ambig].assign(original_label="ambiguous")
    neutral = meta[is_neutral].sample(n=N_NEUTRAL, random_state=SEED).assign(original_label="neutral")
    counts.update({"threat_sampled": len(threat), "ambiguous_loaded": len(ambiguous), "neutral_sampled": len(neutral)})
    return pd.concat([threat, ambiguous, neutral], ignore_index=True)[["id", "original_label"]], counts


def main():
    picked, counts = pick_ids()
    label_of = dict(zip(picked["id"], picked["original_label"]))
    parts = []
    for chunk in pd.read_csv(TRAIN, usecols=["id", "comment_text"], chunksize=CHUNK, encoding="utf-8"):
        chunk = chunk[chunk["id"].isin(label_of)]
        if len(chunk):
            parts.append(chunk)
    text = pd.concat(parts, ignore_index=True)
    df = pd.DataFrame({"original_text": text["comment_text"], "original_label": text["id"].map(label_of),
                       "raw_file": TRAIN.name})
    df, log = build_interim(df, SOURCE)
    log.update(counts)
    log["license"] = "CC0 (Civil Comments)"
    write_interim(df, log)
    report(log)
    print("  selection:", counts)


if __name__ == "__main__":
    main()
