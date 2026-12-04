"""Pack what the Kaggle notebook needs into one zip, to upload as a PRIVATE Kaggle dataset.

Contents (inside the zip, under fardnama-data/):
  config/taxonomy.yaml, harmonize/common.py, baseline/train_svm.py, transformer/train_transformer.py
  results/svm_<version>_*.json                 (for the side-by-side comparison with the SVM)
  data/processed/<version>/train|val|test|hard_negatives.csv

Usage (from the project root):  python transformer/make_kaggle_bundle.py
Writes data/kaggle/fardnama-<version>.zip (data/ is gitignored, so it never ends up in Git).
Keep the Kaggle dataset private: it holds abusive text, and the source licences do not allow republishing it.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harmonize"))
from common import load_taxonomy  # noqa: E402

CODE = ["config/taxonomy.yaml", "harmonize/common.py", "baseline/train_svm.py", "transformer/train_transformer.py"]
SPLITS = ["train.csv", "val.csv", "test.csv", "hard_negatives.csv"]


def bundle_files(root: Path, version: str) -> list[Path]:
    data = root / "data" / "processed" / version
    missing = [str(data / f) for f in SPLITS if not (data / f).exists()]
    if missing:
        raise FileNotFoundError(f"build {version} first (python harmonize/merge_split.py); missing: {missing}")
    files = [root / f for f in CODE] + sorted((root / "results").glob(f"svm_{version}_*.json"))
    return files + [data / f for f in SPLITS]


def make_bundle(root: Path, version: str, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for f in bundle_files(root, version):
            z.write(f, Path("fardnama-data") / f.relative_to(root))
    return out


def main():
    version = f"v{load_taxonomy()['version']}"
    out = make_bundle(ROOT, version, ROOT / "data" / "kaggle" / f"fardnama-{version}.zip")
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
    print(f"Wrote {out} ({out.stat().st_size / 1e6:.1f} MB, {len(names)} files):")
    for n in names:
        print("  ", n)


if __name__ == "__main__":
    main()
