"""Source 4: Farah (2024) Cyberbullying Data, Zenodo. Two XLSX files, columns: Unnamed: 0, preprocessed_text, LABEL.
The authors' train/test split is ignored (we make our own); raw_file keeps where each row came from.
Texts that appear in both files are removed as duplicates by build_interim.
v5: overrides/s4_relabel.csv holds the team's hand relabels (taxonomy v1.1); see common.apply_overrides."""
import pandas as pd

from common import RAW, apply_overrides, build_interim, check_overrides, report, write_interim

SOURCE = "s4_farah_zenodo"
FILES = [RAW / SOURCE / "train_bullying.xlsx", RAW / SOURCE / "test_bullying.xlsx"]


def main():
    parts = []
    for f in FILES:
        raw = pd.read_excel(f)
        parts.append(pd.DataFrame({
            "original_text": raw["preprocessed_text"],
            "original_label": raw["LABEL"],
            "raw_file": f.name,
        }))
    df = pd.concat(parts, ignore_index=True)
    df, ov, ov_stats = apply_overrides(df, SOURCE, "s4_relabel.csv")   # v5: team's hand relabels
    df, log = build_interim(df, SOURCE)
    log.update(check_overrides(df, ov, SOURCE, ov_stats))
    log["warnings"] = ["Text is already preprocessed by the authors (stopwords removed, lemmatized)."]
    write_interim(df, log)
    report(log)


if __name__ == "__main__":
    main()
