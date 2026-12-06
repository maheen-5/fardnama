"""Source 10: Jigsaw Toxic Comment Classification (Kaggle / Hugging Face), threat=1 rows only.

train.csv                     id, comment_text, toxic, severe_toxic, obscene, threat, insult,
                              identity_hate
test.csv + test_labels.csv    joined on id; label -1 means "not scored" and is skipped
Only rows with threat=1 are loaded: S3 already covers English Harassment and Neutral, and the
point of this source is English threats. The published split is kept (split_policy: published).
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
    tr = train[train["threat"] == "1"]
    te = test[test["threat"] == "1"]
    df = pd.concat([
        pd.DataFrame({"original_text": tr["comment_text"], "original_label": "threat",
                      "raw_file": TRAIN.name}),
        pd.DataFrame({"original_text": te["comment_text"], "original_label": "threat",
                      "raw_file": TEST.name}),
    ], ignore_index=True)
    df, log = build_interim(df, SOURCE)
    log["threat_rows_in_train_file"] = int(len(tr))
    log["threat_rows_in_test_file"] = int(len(te))
    write_interim(df, log)
    report(log)


if __name__ == "__main__":
    main()
