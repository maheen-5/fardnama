"""Source 11: FardNama Roman Urdu set (AI-assisted transliteration and translation).

Made by the team from TRAIN rows only:
  s9 Amjad train.csv (Urdu script)      -> transliterated into Roman Urdu
  Jigsaw train.csv (English, src_row)   -> translated into Roman Urdu
Files (data/raw/s11_roman_translit/):
  input.csv                 id, source, label, text, meta   (what was given to the AI tool)
  fardnama_roman_urdu.csv   id, source, label, roman_urdu, note   (what came back)

Labels are NOT taken from the "label" column for Jigsaw rows: that column marked every toxic
comment as 1. They are rebuilt from Jigsaw's own flags kept in meta (flags=toxic|threat|...),
with the taxonomy's priority: threat > identity_hate > insult > other toxic > clean.

Rows removed before harmonising (counted in the log):
  broken       the tool wrote a list of row ids, or almost nothing, instead of text
  untranslated a Jigsaw row still mostly in English (4+ common English function words)
  unmatched    an output id that is not in input.csv, or whose label changed
Every kept row records its origin in raw_file (fardnama_roman_urdu.csv:<id>), so it can be traced
back to the original sentence. split_policy: train_only, so none of it is used for testing.
"""
import re

import pandas as pd

from common import RAW, build_interim, report, write_interim

SOURCE = "s11_roman_translit"
INPUT = RAW / SOURCE / "input.csv"
OUTPUT = RAW / SOURCE / "fardnama_roman_urdu.csv"

_ID_LIST = re.compile(r"(amjad|jigsaw)_\d{4}")
_ENGLISH = re.compile(r"\b(the|and|you|your|is|are|was|will|this|that|of|to|it|for|with|not)\b",
                      re.IGNORECASE)
UNTRANSLATED_MIN_ENGLISH_WORDS = 4


def jigsaw_label(meta: str) -> str:
    match = re.search(r"flags=([^;]*)", meta or "")
    flags = set(filter(None, (match.group(1) if match else "").split("|")))
    if "threat" in flags:
        return "jigsaw_threat"
    if "identity_hate" in flags:
        return "jigsaw_identity_hate"
    if "insult" in flags:
        return "jigsaw_insult"
    if flags:
        return "jigsaw_toxic_only"
    return "jigsaw_clean"


def is_broken(text: str) -> bool:
    """The tool wrote a list of row ids, or almost nothing, instead of a sentence."""
    return bool(_ID_LIST.search(text)) or len(text.strip()) < 3


def is_untranslated(text: str) -> bool:
    """A Jigsaw row the tool left mostly in English."""
    return len(_ENGLISH.findall(text)) >= UNTRANSLATED_MIN_ENGLISH_WORDS


def original_label(row) -> str:
    if row["source"] == "amjad":
        return f"amjad_{row['label_in']}"
    return jigsaw_label(row["meta"])


def main():
    inp = pd.read_csv(INPUT, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    out = pd.read_csv(OUTPUT, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    log_extra = {"input_rows": int(len(inp)), "output_rows": int(len(out))}

    merged = out.merge(inp[["id", "source", "label", "meta"]], on="id", how="left",
                       suffixes=("", "_in"))
    merged = merged.rename(columns={"label": "label_out", "label_in": "label_in"})
    unmatched = merged["label_in"].isna() | (merged["label_out"] != merged["label_in"])
    log_extra["dropped_unmatched"] = int(unmatched.sum())
    merged = merged[~unmatched]
    log_extra["missing_from_output"] = sorted(set(inp["id"]) - set(out["id"]))

    text = merged["roman_urdu"].fillna("")
    broken = text.map(is_broken)
    untranslated = (merged["source"] == "jigsaw") & text.map(is_untranslated)
    log_extra["dropped_broken"] = int(broken.sum())
    log_extra["dropped_untranslated"] = int((untranslated & ~broken).sum())
    merged = merged[~broken & ~untranslated]

    df = pd.DataFrame({
        "original_text": merged["roman_urdu"],
        "original_label": merged.apply(original_label, axis=1),
        "raw_file": OUTPUT.name + ":" + merged["id"],
    })
    df, log = build_interim(df, SOURCE)
    log.update(log_extra)
    write_interim(df, log)
    report(log)
    for key in ("dropped_unmatched", "dropped_broken", "dropped_untranslated"):
        print(f"  {key:28s} {log[key]}")
    print(f"  {'missing_from_output':28s} {log['missing_from_output']}")


if __name__ == "__main__":
    main()
