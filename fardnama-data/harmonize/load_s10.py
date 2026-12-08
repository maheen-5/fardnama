"""Source 10: Jigsaw Toxic Comment Classification (Kaggle / Hugging Face): threat=1 and identity_hate=1 rows.

train.csv                     id, comment_text, toxic, severe_toxic, obscene, threat, insult,
                              identity_hate
test.csv + test_labels.csv    joined on id; label -1 means "not scored" and is skipped
Only rows with threat=1 or identity_hate=1 are loaded: S3 already covers English Harassment and
Neutral. threat=1 rows -> "threat" (English Threat); identity_hate=1 rows -> "identity_hate"
(the first English Hate_speech data). A row with both flags is kept once, as "threat" (priority).
The published split is kept (split_policy: published).
"""
import pandas as pd

from common import RAW, build_interim, report, write_interim

SOURCE = "s10_jigsaw_threat"
TRAIN = RAW / SOURCE / "train.csv"
TEST = RAW / SOURCE / "test.csv"
TEST_LABELS = RAW / SOURCE / "test_labels.csv"


def main():
    train = pd.read_csv(TRAIN, dtype=str, keep_default_na=False, encoding="utf-8")
    test = pd.read_csv(TEST, dtype=str, keep_default_na=False, encoding="utf-8")
    labels = pd.read_csv(TEST_LABELS, dtype=str, keep_default_na=False, encoding="utf-8")
    test = test.merge(labels, on="id", how="inner")
    parts, log_counts = [], {}
    for name, frame, file in (("train", train, TRAIN), ("test", test, TEST)):
        is_threat = frame["threat"] == "1"
        is_hate = (frame["identity_hate"] == "1") & ~is_threat   # threat has priority
        log_counts[f"threat_rows_in_{name}_file"] = int(is_threat.sum())
        log_counts[f"identity_hate_rows_in_{name}_file"] = int(is_hate.sum())
        for label, mask in (("threat", is_threat), ("identity_hate", is_hate)):
            parts.append(pd.DataFrame({"original_text": frame.loc[mask, "comment_text"],
                                       "original_label": label, "raw_file": file.name}))
    df = pd.concat(parts, ignore_index=True)
    df, log = build_interim(df, SOURCE)
    log.update(log_counts)
    write_interim(df, log)
    report(log)


if __name__ == "__main__":
    main()
