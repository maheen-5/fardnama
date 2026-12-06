"""Checks for the v3 additions: split policies, frozen splits and the Source 11 loader.
All on small made-up data (no real dataset needed). Run from the project root:  pytest"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harmonize"))

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

import merge_split  # noqa: E402
from common import load_mapping, load_taxonomy  # noqa: E402
from load_s11 import is_broken, is_untranslated, jigsaw_label  # noqa: E402
from merge_split import POLICIES, assign_splits, load_frozen_splits  # noqa: E402

TAX = load_taxonomy()


def tax_with(policies: dict) -> dict:
    """The real split config, with made-up sources that use the given split policies."""
    return {"baseline": TAX["baseline"],
            "sources": [{"id": sid, "split_policy": pol} for sid, pol in policies.items()]}


def pool(rows):
    return pd.DataFrame(rows, columns=["text", "label", "source", "language", "raw_file"])


def many(source, raw_file, n, label="Threat", language="urdu_script"):
    return [[f"{source}-{raw_file}-{i}", label, source, language, raw_file] for i in range(n)]


# ---- taxonomy ----------------------------------------------------------------------------

def test_every_source_has_a_known_split_policy():
    for source in TAX["sources"]:
        assert source.get("split_policy", "stratified") in POLICIES, source["id"]


def test_synthetic_source_is_never_tested_on():
    s11 = next(s for s in TAX["sources"] if s["id"] == "s11_roman_translit")
    assert s11.get("synthetic") is True
    assert s11["split_policy"] == "train_only"


def test_v6_freezes_the_v2_split():
    assert TAX["version"] == 6
    assert TAX["baseline"]["split"]["freeze_from"] == "v2"


def test_s10_mapping_has_threat_and_english_hate_speech():
    mapping = load_mapping("s10_jigsaw_threat", TAX)
    assert mapping["threat"] == "Threat"
    assert mapping["identity_hate"] == "Hate_speech"


def test_s10_threat_takes_priority_over_identity_hate(monkeypatch):
    import load_s10
    cols = ["id", "comment_text", "threat", "identity_hate"]
    train = pd.DataFrame([["1", "t only", "1", "0"], ["2", "both flags", "1", "1"],
                          ["3", "hate only", "0", "1"], ["4", "neither", "0", "0"]], columns=cols)
    test = pd.DataFrame([["5", "hate test", "0", "1"], ["6", "unscored", "-1", "-1"]], columns=cols)
    frames = iter([train, test.drop(columns=["threat", "identity_hate"]),
                   test[["id", "threat", "identity_hate"]]])
    monkeypatch.setattr(load_s10.pd, "read_csv", lambda *a, **k: next(frames))
    captured = {}
    monkeypatch.setattr(load_s10, "write_interim", lambda df, log: captured.update(df=df, log=log))
    monkeypatch.setattr(load_s10, "report", lambda log: None)
    load_s10.main()
    labels = dict(zip(captured["df"].original_text, captured["df"].original_label))
    assert labels == {"t only": "threat", "both flags": "threat", "hate only": "identity_hate",
                      "hate test": "identity_hate"}
    log = captured["log"]
    assert (log["threat_rows_in_train_file"], log["identity_hate_rows_in_train_file"]) == (2, 1)
    assert (log["threat_rows_in_test_file"], log["identity_hate_rows_in_test_file"]) == (0, 1)


def test_v6_has_english_hate_speech_in_train_and_test():
    folder = Path(__file__).resolve().parents[1] / "data" / "processed" / "v6"
    if not (folder / "test.csv").exists():
        pytest.skip("data/processed/v6 not built")
    for split in ("train", "test"):
        df = pd.read_csv(folder / f"{split}.csv", dtype=str, keep_default_na=False)
        support = ((df.label == "Hate_speech") & (df.language == "english")).sum()
        assert support > 0, split


def test_v6_has_urdu_script_hate_speech_in_train_and_test():
    folder = Path(__file__).resolve().parents[1] / "data" / "processed" / "v6"
    if not (folder / "test.csv").exists():
        pytest.skip("data/processed/v6 not built")
    for split in ("train", "test"):
        df = pd.read_csv(folder / f"{split}.csv", dtype=str, keep_default_na=False)
        support = ((df.label == "Hate_speech") & (df.language == "urdu_script")).sum()
        assert support > 0, split


def test_overrides_relabel_rows_and_trace_them(tmp_path, monkeypatch):
    import common
    (tmp_path / "s9_relabel.csv").write_text("text,old_label,new_label\nhate row,Threat,Hate_speech\n", encoding="utf-8")
    monkeypatch.setattr(common, "OVERRIDES", tmp_path)
    raw = pd.DataFrame({"original_text": ["hate row", "other"], "original_label": ["1", "1"], "raw_file": "t.csv"})
    df, ov, stats = common.apply_overrides(raw, "s9_amjad_threat", "s9_relabel.csv")
    assert df.original_label.tolist() == ["override_Hate_speech", "1"]
    out, log = common.build_interim(df, "s9_amjad_threat")
    assert dict(zip(out.original_text, out.label)) == {"hate row": "Hate_speech", "other": "Threat"}
    assert common.check_overrides(out, ov, "s9_amjad_threat", stats)["overrides_matched_once"] == 1


def test_an_unmatched_or_wrong_override_stops_the_build(tmp_path, monkeypatch):
    import common
    monkeypatch.setattr(common, "OVERRIDES", tmp_path)
    raw = pd.DataFrame({"original_text": ["a row"], "original_label": ["1"], "raw_file": "t.csv"})
    (tmp_path / "x.csv").write_text("text,old_label,new_label\nmissing row,Threat,Neutral\n", encoding="utf-8")
    with pytest.raises(ValueError, match="matched no row"):
        common.apply_overrides(raw, "s9_amjad_threat", "x.csv")
    (tmp_path / "x.csv").write_text("text,old_label,new_label\na row,Harassment,Neutral\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not old_label"):
        common.apply_overrides(raw, "s9_amjad_threat", "x.csv")


def test_all_real_overrides_matched_exactly_once():
    import json
    root = Path(__file__).resolve().parents[1]
    for src, name in (("s9_amjad_threat", "s9"), ("s4_farah_zenodo", "s4")):
        log_file = root / "data" / "interim" / f"{src}_log.json"
        if not log_file.exists():
            pytest.skip("interim data not built")
        log = json.loads(log_file.read_text(encoding="utf-8"))
        n = len(pd.read_csv(root / "overrides" / f"{name}_relabel.csv", dtype=str, encoding="utf-8"))
        assert log["overrides_total"] == n and log["overrides_matched_once"] == n, src
        assert log["overrides_unmatched"] == 0, src


def test_override_files_have_only_the_documented_columns():
    root = Path(__file__).resolve().parents[1]
    for name in ("s9", "s4"):
        ov = pd.read_csv(root / "overrides" / f"{name}_relabel.csv", dtype=str, encoding="utf-8")
        assert list(ov.columns) == ["text", "old_label", "new_label"]
        assert (ov.old_label != ov.new_label).all()


def test_s12_is_listed_and_mapped():
    src = next(s for s in TAX["sources"] if s["id"] == "s12_civil_comments")
    assert src["language"] == "english" and src["status"] == "used" and "CC0" in src["license"]
    assert src.get("split_policy", "stratified") == "stratified"
    mapping = load_mapping("s12_civil_comments", TAX)
    assert mapping == {"threat": "Threat", "ambiguous": "AMBIGUOUS", "neutral": "Neutral"}


def test_v6_has_s12_rows_in_the_dataset():
    root = Path(__file__).resolve().parents[1]
    folder = root / "data" / "processed" / "v6"
    if not (folder / "train.csv").exists():
        pytest.skip("data/processed/v6 not built")
    train = pd.read_csv(folder / "train.csv", dtype=str, keep_default_na=False)
    s12 = train[train.source == "s12_civil_comments"]
    assert set(s12.label) == {"Threat", "Neutral"} and set(s12.language) == {"english"}
    assert (s12.label == "Threat").sum() > 0
    amb = pd.read_csv(folder / "ambiguous.csv", dtype=str, keep_default_na=False)
    assert (amb.source == "s12_civil_comments").sum() > 0


def test_overrides_match_after_normalization(tmp_path, monkeypatch):
    import common
    (tmp_path / "s9_relabel.csv").write_text("text,old_label,new_label\nhate row,Threat,Neutral\n", encoding="utf-8")
    monkeypatch.setattr(common, "OVERRIDES", tmp_path)
    raw = pd.DataFrame({"original_text": ["hate   row  "], "original_label": ["1"], "raw_file": "t.csv"})  # extra spaces
    df, ov, stats = common.apply_overrides(raw, "s9_amjad_threat", "s9_relabel.csv")
    out, _ = common.build_interim(df, "s9_amjad_threat")
    assert common.check_overrides(out, ov, "s9_amjad_threat", stats)["overrides_matched_once"] == 1


def test_s11_mapping_turns_jigsaw_flags_into_fardnama_labels():
    mapping = load_mapping("s11_roman_translit", TAX)
    assert mapping["amjad_1"] == "Threat" and mapping["amjad_0"] == "Neutral"
    assert mapping["jigsaw_threat"] == "Threat"
    assert mapping["jigsaw_identity_hate"] == "Hate_speech"
    assert mapping["jigsaw_insult"] == "Harassment"
    assert mapping["jigsaw_toxic_only"] == "AMBIGUOUS"
    assert mapping["jigsaw_clean"] == "Neutral"


# ---- split policies ----------------------------------------------------------------------

def test_train_only_and_test_only_policies():
    df = pool(many("synth", "x.csv", 20) + many("real", "y.csv", 20))
    split = assign_splits(df, tax_with({"synth": "train_only", "real": "test_only"}), {})
    assert set(split[df.source == "synth"]) == {"train"}
    assert set(split[df.source == "real"]) == {"test"}


def test_published_train_file_stays_in_train_and_test_file_never_does():
    df = pool(many("pub", "train.csv", 30) + many("pub", "test.csv", 21)
              + many("pub", "test.csv", 1, label="Neutral"))  # a 1-row stratum
    split = assign_splits(df, tax_with({"pub": "published"}), {})
    assert set(split[df.raw_file == "train.csv"]) == {"train"}
    held = split[df.raw_file == "test.csv"]
    assert "train" not in set(held)
    assert set(held) == {"val", "test"}


def test_frozen_text_keeps_its_old_split_whatever_the_policy():
    df = pool(many("synth", "x.csv", 5))
    frozen = {df.text[0]: "test", df.text[1]: "val"}
    split = assign_splits(df, tax_with({"synth": "train_only"}), frozen)
    assert split[0] == "test" and split[1] == "val"
    assert set(split[2:]) == {"train"}


def test_without_a_frozen_split_the_default_policy_is_the_stratified_split():
    df = pool(many("old", "a.csv", 100) + many("old", "a.csv", 100, label="Neutral"))
    split = assign_splits(df, tax_with({"old": "stratified"}), {})
    assert set(split) == {"train", "val", "test"}
    assert (split == "train").sum() > (split == "test").sum()


def test_split_assignment_is_deterministic():
    df = pool(many("pub", "test.csv", 40) + many("s", "a.csv", 60, label="Neutral"))
    tax = tax_with({"pub": "published", "s": "stratified"})
    assert assign_splits(df, tax, {}).tolist() == assign_splits(df, tax, {}).tolist()


def test_unknown_policy_is_rejected():
    df = pool(many("s", "a.csv", 3))
    with pytest.raises(ValueError, match="split_policy"):
        assign_splits(df, tax_with({"s": "random"}), {})


def test_missing_frozen_version_is_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.setattr(merge_split, "ROOT", tmp_path)
    with pytest.raises(FileNotFoundError, match="freeze_from"):
        load_frozen_splits("v2")
    assert load_frozen_splits(None) == {}


def test_frozen_splits_are_read_from_the_processed_folder(tmp_path, monkeypatch):
    folder = tmp_path / "data" / "processed" / "v2"
    folder.mkdir(parents=True)
    for name in ("train", "val", "test"):
        rows = pd.DataFrame({"text": [f"{name} row"], "label": ["Neutral"]})
        rows.to_csv(folder / f"{name}.csv", index=False)
    monkeypatch.setattr(merge_split, "ROOT", tmp_path)
    assert load_frozen_splits("v2") == {"train row": "train", "val row": "val", "test row": "test"}


# ---- Source 11 loader --------------------------------------------------------------------

@pytest.mark.parametrize("meta, expected", [
    ("src_row=1;flags=toxic|threat|insult", "jigsaw_threat"),
    ("src_row=2;flags=toxic|identity_hate|insult", "jigsaw_identity_hate"),
    ("src_row=3;flags=toxic|insult", "jigsaw_insult"),
    ("src_row=4;flags=toxic|obscene", "jigsaw_toxic_only"),
    ("src_row=5;flags=", "jigsaw_clean"),
    ("", "jigsaw_clean"),
])
def test_jigsaw_label_uses_the_flag_priority(meta, expected):
    assert jigsaw_label(meta) == expected


def test_broken_rows_are_detected():
    assert is_broken("amjad_0012, amjad_0013, amjad_0014")
    assert is_broken("  ok ")
    assert not is_broken("main tujhe dekh lunga")


def test_untranslated_rows_are_detected():
    assert is_untranslated("you are the worst and this is not ok")
    assert not is_untranslated("tum sab se bure ho aur ye theek nahi")


# ---- report notes ------------------------------------------------------------------------

def test_report_notes_follow_the_test_set():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "baseline"))
    from train_svm import report_notes

    def lang(**support):
        return {"per_class": {c: {"support": n} for c, n in support.items()}}
    r = {"labels": ["Threat", "Hate_speech", "Neutral"],
         "test_report": {"Threat": {"support": 9}, "Hate_speech": {"support": 149}, "Neutral": {"support": 900}},
         "by_language": {"english": lang(Threat=4, Neutral=500),
                         "roman_urdu": lang(Hate_speech=149, Neutral=200),
                         "urdu_script": lang(Threat=5, Neutral=200)}}
    notes = "\n".join(report_notes(r))
    assert "Threat has only 9 test rows" in notes
    assert "Hate_speech test rows are all roman_urdu" in notes
    assert "No roman_urdu test rows for Threat" in notes
    assert "Neutral" not in notes
