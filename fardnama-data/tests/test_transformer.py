"""Checks for transformer/train_transformer.py. The numpy parts always run; the end-to-end check needs torch
and transformers (skipped if they are not installed) and uses a tiny random model, so no download or GPU."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "transformer"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from train_transformer import (bucket_batches, class_weights, false_alarm_summary, fit_temperature,  # noqa: E402
                               parse_args, softmax, svm_comparison, to_markdown)

LABELS = ["Threat", "Hate_speech", "Harassment", "Neutral"]


def test_class_weights():
    y = pd.Series(["Neutral"] * 80 + ["Harassment"] * 16 + ["Threat"] * 4)
    labels = ["Threat", "Harassment", "Neutral"]
    balanced = class_weights(y, labels, "balanced")
    assert np.allclose(balanced, [100 / (3 * 4), 100 / (3 * 16), 100 / (3 * 80)])
    assert np.allclose(class_weights(y, labels, "sqrt"), np.sqrt(balanced))
    assert np.allclose(class_weights(y, labels, "none"), 1)
    with pytest.raises(ValueError):
        class_weights(y, labels, "random")


def test_softmax_rows_sum_to_one():
    p = softmax(np.array([[1000.0, 0.0], [0.0, 0.0]]))
    assert np.allclose(p.sum(axis=1), 1) and np.allclose(p[1], 0.5)


def test_temperature_recovers_overconfident_logits():
    rng = np.random.default_rng(0)
    z = rng.normal(size=(4000, 4)) * 2
    y = np.array([rng.choice(4, p=row) for row in softmax(z)])  # labels drawn from softmax(z): T=1 is honest
    t = fit_temperature(z * 3, y)  # the same logits, three times too confident
    assert 2.6 < t < 3.4


def test_bucket_batches_cover_every_row_once_and_are_deterministic():
    lengths = list(np.random.default_rng(1).integers(3, 100, size=1003))
    a = bucket_batches(lengths, 32, seed=7)
    assert sorted(np.concatenate(a).tolist()) == list(range(1003))
    assert all(len(b) <= 32 for b in a)
    assert [b.tolist() for b in a] == [b.tolist() for b in bucket_batches(lengths, 32, seed=7)]
    assert [b.tolist() for b in a] != [b.tolist() for b in bucket_batches(lengths, 32, seed=8)]


def test_false_alarm_summary():
    s = false_alarm_summary(np.array(["Neutral", "Harassment", "Neutral", "Threat"]))
    assert s["false_alarm_rate"] == 0.5 and s["predicted"]["Neutral"] == 2


def fake_result():
    rep = {c: {"precision": 0.8, "recall": 0.7, "f1-score": 0.75, "support": 10} for c in LABELS}
    lang = {"rows": 40, "macro_f1": 0.75, "per_class": rep}
    q = {"brier": 0.1, "ece": 0.02, "mean_confidence": 0.9,
         "low_confidence": {"threshold": 0.5, "rows": 1, "share": 0.025, "accuracy_below": 0.0,
                            "accuracy_at_or_above": 0.8}}
    return {"model_name": "xlmr", "base_model": "xlm-roberta-base", "config": "all", "dataset": "v3",
            "excluded_sources": [], "limit": None, "rows": {"train": 100, "val": 20, "test": 40}, "labels": LABELS,
            "training": {"epochs": 3, "lr": 2e-5, "batch_size": 32, "max_len": 128, "class_weight": "sqrt",
                         "weights": [2.0, 3.0, 1.0, 0.5], "seed": 42},
            "history": [{"epoch": 1, "train_loss": 0.5, "val_macro_f1": 0.7, "minutes": 10.0}], "best_epoch": 1,
            "temperature": 1.3, "test_macro_f1": 0.75, "test_report": rep,
            "confusion_matrix": {"labels": LABELS, "matrix": [[10, 0, 0, 0]] * 4},
            "by_language": {"english": lang}, "by_source": {"s3": lang}, "calibration_quality": q,
            "ece_before_temperature": 0.05,
            "hard_negatives": {"rows": 4, "predicted": {"Neutral": 4}, "false_alarm_rate": 0.0}}


def test_svm_comparison_and_markdown():
    r = fake_result()
    svm = {"dataset": "v3", "config": "all", "rows": {"test": 40}, "test_macro_f1": 0.7,
           "test_report": {c: {"f1-score": 0.6} for c in LABELS},
           "by_language": {"english": {"macro_f1": 0.65}},
           "hard_negatives": {"false_alarm_rate": 0.6}, "calibration_quality": {"ece": 0.01}}
    r["svm_comparison"] = svm_comparison(r, svm)
    assert r["svm_comparison"]["same_test_rows"]
    measures = {x["measure"]: (x["svm"], x["this_model"]) for x in r["svm_comparison"]["rows"]}
    assert measures["Test macro-F1"] == (0.7, 0.75) and measures["english macro-F1"] == (0.65, 0.75)
    md = to_markdown(r)
    for part in ("## Test macro-F1: **0.75**", "## Comparison with the SVM (`svm_v3_all`)", "## Training history",
                 "## Notes for the report", "Temperature (fitted on val): **1.3**"):
        assert part in md
    assert svm_comparison(r, None) is None


def test_comparison_warns_when_the_test_rows_differ():
    r = fake_result()
    r["svm_comparison"] = svm_comparison(r, {"dataset": "v3", "config": "all", "rows": {"test": 41},
                                             "test_macro_f1": 0.7, "test_report": {}})
    assert "not comparable" in to_markdown(r)


# ---- end to end with a tiny random model (no download, no GPU) ------------------------------------

def tiny_model_and_tokenizer(words, n_labels):
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    tokenizers = pytest.importorskip("tokenizers")
    vocab = {"<pad>": 0, "<s>": 1, "</s>": 2, "<unk>": 3, **{w: i + 4 for i, w in enumerate(sorted(words))}}
    tok = tokenizers.Tokenizer(tokenizers.models.WordLevel(vocab, unk_token="<unk>"))
    tok.pre_tokenizer = tokenizers.pre_tokenizers.Whitespace()
    tokenizer = transformers.PreTrainedTokenizerFast(tokenizer_object=tok, pad_token="<pad>", unk_token="<unk>",
                                                     cls_token="<s>", sep_token="</s>")
    config = transformers.XLMRobertaConfig(vocab_size=len(vocab), hidden_size=16, num_hidden_layers=1,
                                           num_attention_heads=2, intermediate_size=32, max_position_embeddings=40,
                                           pad_token_id=0, num_labels=n_labels)
    torch.manual_seed(0)
    return transformers.XLMRobertaForSequenceClassification(config), tokenizer, torch


def tiny_data():
    words = {"Threat": "kill maar dunga", "Hate_speech": "kaafir yahoodi", "Harassment": "idiot ullu",
             "Neutral": "shukriya thanks"}
    rows = [[f"{words[c]} {i}", c, "english" if i % 2 else "roman_urdu", "s_test"]
            for c in LABELS for i in range(12)]
    df = pd.DataFrame(rows, columns=["text", "label", "language", "source"])
    vocab = {w for t in df["text"] for w in t.split()}
    return df, vocab


def test_training_end_to_end_on_a_tiny_model(tmp_path):
    df, vocab = tiny_data()
    model, tokenizer, torch = tiny_model_and_tokenizer(vocab, len(LABELS))
    from train_transformer import predict_with_confidence, run
    args = parse_args(["--epochs", "2", "--batch-size", "8", "--max-len", "16", "--latency-texts", "3",
                       "--log-every", "1000", "--lr", "5e-3"])
    data = {"train": df, "val": df, "test": df, "hard_negatives": df[df.label == "Neutral"].head(4)}
    info = {"model_name": "tiny", "base_model": "tiny", "config": "all", "dataset": "v3", "excluded_sources": [],
            "limit": 48, "threshold": 0.5}
    result, temperature = run(model, tokenizer, data, LABELS, args, torch.device("cpu"), info, log=lambda *_: None)
    assert result["best_epoch"] in (1, 2) and len(result["history"]) == 2
    assert result["rows"]["test"] == 48 and result["hard_negatives"]["rows"] == 4
    assert result["cpu_latency"]["threads"] == 2 and temperature > 0
    assert sum(map(sum, result["confusion_matrix"]["matrix"])) == 48
    assert "## Training history" in to_markdown(result)

    meta = {"labels": LABELS, "temperature": temperature, "max_len": 16}
    labels, proba, conf = predict_with_confidence(model, tokenizer, meta, ["kill maar dunga 3", "shukriya 1"])
    assert set(labels) <= set(LABELS) and proba.shape == (2, 4)
    assert np.allclose(proba.sum(axis=1), 1) and np.allclose(conf, proba.max(axis=1))


def test_main_trains_saves_and_reloads(tmp_path):
    df, vocab = tiny_data()
    model, tokenizer, torch = tiny_model_and_tokenizer(vocab, len(LABELS))
    base = tmp_path / "tiny-base"
    model.save_pretrained(base)
    tokenizer.save_pretrained(base)
    data_dir = tmp_path / "v6"
    data_dir.mkdir()
    for split in ("train", "val", "test"):
        df.to_csv(data_dir / f"{split}.csv", index=False)
    df[df.label == "Neutral"].to_csv(data_dir / "hard_negatives.csv", index=False)

    from train_transformer import META_FILE, main, predict_with_confidence
    out = tmp_path / "out"
    result = main(["--model", str(base), "--data-dir", str(data_dir), "--out-dir", str(out),
                   "--svm-report", str(tmp_path / "missing.json"), "--epochs", "1", "--batch-size", "8",
                   "--max-len", "16", "--latency-texts", "0", "--log-every", "1000"])
    assert result["svm_comparison"] is None and "cpu_latency" not in result
    model_dir = out / "models" / "tiny-base_v6_all"
    assert (out / "results" / "tiny-base_v6_all.md").exists()

    import json
    import transformers
    meta = json.loads((model_dir / META_FILE).read_text())
    assert meta["labels"] == LABELS and meta["dataset"] == "v6"
    loaded = transformers.AutoModelForSequenceClassification.from_pretrained(model_dir)
    tok = transformers.AutoTokenizer.from_pretrained(model_dir)
    labels, _, _ = predict_with_confidence(loaded, tok, meta, ["kill maar dunga 1"])
    assert labels[0] in LABELS


def test_kaggle_bundle_has_code_data_and_svm_report(tmp_path):
    import zipfile
    from make_kaggle_bundle import CODE, SPLITS, make_bundle
    for f in CODE + ["results/svm_v3_all.json", "results/svm_v2_all.json"]:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x")
    data = tmp_path / "data" / "processed" / "v3"
    data.mkdir(parents=True)
    for f in SPLITS[:-1]:
        (data / f).write_text("text,label\n")
    with pytest.raises(FileNotFoundError, match="hard_negatives"):
        make_bundle(tmp_path, "v3", tmp_path / "out.zip")
    (data / "hard_negatives.csv").write_text("text,label\n")
    names = zipfile.ZipFile(make_bundle(tmp_path, "v3", tmp_path / "out.zip")).namelist()
    assert "fardnama-data/transformer/train_transformer.py" in names
    assert "fardnama-data/results/svm_v3_all.json" in names
    assert "fardnama-data/results/svm_v2_all.json" not in names
    assert "fardnama-data/data/processed/v3/hard_negatives.csv" in names


# ---- compare_models.py ---------------------------------------------------------------------------

def test_code_mixed_needs_both_languages():
    from compare_models import is_code_mixed
    assert is_code_mixed("bhai you are the best yaar")
    assert not is_code_mixed("tum bohat bure ho")
    assert not is_code_mixed("you are the worst")
    assert not is_code_mixed("see the main page, some ho said ye")  # words common in both languages don't count


def test_agreement_counts_and_mcnemar():
    from compare_models import agreement
    y = ["T", "T", "N", "N", "H"]
    a = agreement(y, ["T", "N", "N", "T", "H"], ["T", "T", "N", "N", "N"])
    assert (a["both_right"], a["only_svm_right"], a["only_xlmr_right"], a["both_wrong"]) == (2, 1, 2, 0)
    assert 0 < a["mcnemar_p"] <= 1
    lopsided = agreement(["T"] * 30, ["N"] * 30, ["T"] * 30)
    assert lopsided["only_xlmr_right"] == 30 and lopsided["mcnemar_p"] < 0.001


def test_compare_report_has_every_part():
    from compare_models import compare, to_markdown
    test = pd.DataFrame({"text": ["bhai you are the best yaar", "i will kill you", "tum pagal ho", "nice day",
                                  "kafir log", "you idiot bhai"],
                         "label": ["Neutral", "Threat", "Harassment", "Neutral", "Hate_speech", "Harassment"],
                         "language": ["roman_urdu", "english", "roman_urdu", "english", "roman_urdu", "roman_urdu"],
                         "source": ["s"] * 6})
    svm = ["Harassment", "Threat", "Harassment", "Neutral", "Neutral", "Harassment"]
    xlmr = ["Neutral", "Harassment", "Harassment", "Neutral", "Hate_speech", "Harassment"]
    r = compare(test, svm, xlmr, LABELS, n_examples=3)
    assert r["overall"]["agreement"]["only_xlmr_right"] == 2 and r["overall"]["agreement"]["only_svm_right"] == 1
    assert r["code_mixed"]["rows"] == 2
    assert r["by_label"]["Threat"]["only_svm_right"] == 1
    assert r["examples"]["xlmr_breaks"][0]["text"] == "i will kill you"
    r.update({"dataset": "v3", "config": "all", "svm_model": "svm.joblib", "xlmr_model": "xlmr", "limit": None})
    md = to_markdown(r)
    for part in ("## Overall", "McNemar", "## Code-mixed Roman Urdu / English", "## Most common mistakes",
                 "### XLM-R right, SVM wrong"):
        assert part in md


def test_compare_main_end_to_end_with_tiny_models(tmp_path):
    df, vocab = tiny_data()
    model, tokenizer, torch = tiny_model_and_tokenizer(vocab, len(LABELS))
    import json
    import joblib
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "baseline"))
    from train_svm import build_pipeline
    from compare_models import main
    from train_transformer import META_FILE
    xlmr_dir = tmp_path / "xlmr_v3_all"
    model.save_pretrained(xlmr_dir)
    tokenizer.save_pretrained(xlmr_dir)
    (xlmr_dir / META_FILE).write_text(json.dumps({"labels": LABELS, "temperature": 1.0, "max_len": 16,
                                                  "dataset": "v3", "config": "all"}))
    svm_path = tmp_path / "svm.joblib"
    joblib.dump(build_pipeline(C=1.0, small=True).fit(df["text"], df["label"]), svm_path)
    data_dir = tmp_path / "v3"
    data_dir.mkdir()
    df.to_csv(data_dir / "test.csv", index=False)
    out = tmp_path / "results" / "cmp"
    preds = tmp_path / "pred" / "p.csv"
    common = ["--svm", str(svm_path), "--xlmr", str(xlmr_dir), "--data-dir", str(data_dir), "--out", str(out),
              "--predictions", str(preds)]
    main(common)
    r = json.loads((tmp_path / "results" / "cmp.json").read_text())
    assert r["rows"] == 48 and sum(r["overall"]["agreement"][k] for k in
                                   ("both_right", "only_svm_right", "only_xlmr_right", "both_wrong")) == 48
    assert (tmp_path / "results" / "cmp.md").exists() and preds.exists()
    (tmp_path / "results" / "cmp.json").unlink()
    main(common + ["--reuse"])  # the analysis again from the saved predictions, without the models
    assert json.loads((tmp_path / "results" / "cmp.json").read_text())["overall"] == r["overall"]
