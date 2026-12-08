"""Source 9: Amjad et al. (2021), Urdu Threatening Tweets (FIRE 2022, GitHub MaazAmjad).

train.csv          columns Tweets, label (1 threatening / 0 not), S/G
test_labeled.csv   columns Tweet, Threat, G/S
The authors' own train/test split is kept: raw_file tells merge_split.py which file a row came
from (split_policy: published -> train.csv rows train, test rows val/test). This matters because
s11 contains Roman Urdu versions of the train.csv rows, which must stay on the train side.
v5: overrides/s9_relabel.csv holds the team's hand relabels (taxonomy v1.1); see common.apply_overrides.
"""
import pandas as pd

from common import RAW, apply_overrides, build_interim, check_overrides, report, write_interim

SOURCE = "s9_amjad_threat"
TRAIN = RAW / SOURCE / "train.csv"
TEST = RAW / SOURCE / "test_labeled.csv"


def main():
    train = pd.read_csv(TRAIN, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    test = pd.read_csv(TEST, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    df = pd.concat([
        pd.DataFrame({"original_text": train["Tweets"], "original_label": train["label"],
                      "raw_file": TRAIN.name}),
        pd.DataFrame({"original_text": test["Tweet"], "original_label": test["Threat"],
                      "raw_file": TEST.name}),
    ], ignore_index=True)
    df, ov, ov_stats = apply_overrides(df, SOURCE, "s9_relabel.csv")   # v5: team's hand relabels
    df, log = build_interim(df, SOURCE)
    log.update(check_overrides(df, ov, SOURCE, ov_stats))
    write_interim(df, log)
    report(log)


if __name__ == "__main__":
    main()
