"""Re-check the pHash thresholds and ELA behaviour on realistic, consented screenshots.

Mid-1 tuned the thresholds on synthetic screenshots. This script measures them on real-style
ones and reports whether NEAR_DUPLICATE_MAX_FRACTION (0.10) and RELATED_MAX_FRACTION (0.25) in
app/services/phash.py still separate the cases, and how strongly ELA marks a known edit.

Consent and privacy
  Use only screenshots of the team's OWN chats, taken with everyone's consent, or chats
  created for the test. Keep the folder OUTSIDE the repository (for example
  C:\\Users\\ZT\\Documents\\FYP\\tests\\forensics_real) so no image is ever committed. Give files
  neutral names (s01.png, s01_q60.jpg ...). The report contains only file names and numbers.

Folder layout (create it with --init)
  pairs.csv   file_a,file_b,expected
              expected = same      : the same screenshot re-saved, forwarded, compressed,
                                     resized, brightened, or with one small edit. pHash is
                                     meant to find these; SHA-256 and ELA show the change.
                         related   : partly the same content: cropped, scrolled a little
                         different : another chat (even in the same app) or an unrelated image
  ela.csv     file,edited,x,y,w,h
              edited = yes/no for JPEG files; x,y,w,h = the edited area in pixels (if yes)

Usage (from backend/)
  python scripts/threshold_recheck.py --init  C:\\...\\FYP\\tests\\forensics_real
  python scripts/threshold_recheck.py --samples C:\\...\\FYP\\tests\\forensics_real
Writes forensics_results/threshold_recheck.md and .json.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path
from statistics import mean

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.ela import (  # noqa: E402
    DEFAULT_QUALITY, analyse, error_level, load_rgb, region_mean,
)
from app.services.phash import (  # noqa: E402
    DEFAULT_HASH_SIZE, NEAR_DUPLICATE_MAX_FRACTION, RELATED_MAX_FRACTION,
    compare_hashes, phash_bytes, verdict_for,
)

RESULTS = BACKEND / "forensics_results"
EXPECTED_VERDICT = {"same": "near_duplicate", "related": "possibly_related",
                    "different": "different"}

PAIRS_TEMPLATE = """file_a,file_b,expected
s01.png,s01_q60.jpg,same
s01.png,s01_resized50.png,same
s01.png,s01_edited.png,same
s01.png,s01_cropped.png,related
s01.png,s02.png,different
"""
ELA_TEMPLATE = """file,edited,x,y,w,h
s01_q90.jpg,no,,,,
s01_edited.jpg,yes,40,220,300,60
"""
README_TEMPLATE = """Forensics threshold re-check samples (NOT part of the repository)

Consent: only the team's own chats, with everyone's consent, or chats made for this test.
Name files neutrally (s01.png ...). Do not copy this folder into the repo.

Suggested set (about 20 to 30 images is enough):
  5 base screenshots          s01.png ... s05.png (from phones, WhatsApp/Instagram/etc.)
  per base: a WhatsApp-forwarded or JPEG q60 copy, a 50% resized copy,
            a copy with one message edited in an editor                    -> "same"
  per base: a cropped copy, the same chat scrolled a little              -> "related"
  pairs of different bases (also different chats in the same app)        -> "different"
  for ELA: JPEG copies saved once (edited = no) and JPEGs with one message edited and
  saved again (edited = yes, give the edited box x,y,w,h in pixels)
Then list them in pairs.csv and ela.csv.
"""


def init_folder(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in (("pairs.csv", PAIRS_TEMPLATE), ("ela.csv", ELA_TEMPLATE),
                       ("README.txt", README_TEMPLATE)):
        target = folder / name
        if target.exists():
            print(f"kept existing {target}")
        else:
            target.write_text(text, encoding="utf-8")
            print(f"wrote {target}")


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [{k.strip(): (v or "").strip() for k, v in row.items()}
                for row in csv.DictReader(fh)]


def check_phash(folder: Path, rows: list[dict]) -> dict:
    cache: dict = {}

    def h(name: str) -> str:
        if name not in cache:
            cache[name] = phash_bytes((folder / name).read_bytes(), DEFAULT_HASH_SIZE)
        return cache[name]

    results = []
    for row in rows:
        expected = row["expected"].lower()
        if expected not in EXPECTED_VERDICT:
            sys.exit(f"pairs.csv: expected must be same/related/different, got {row['expected']!r}")
        cmp = compare_hashes(h(row["file_a"]), h(row["file_b"]))
        frac = cmp.distance_fraction
        results.append({"file_a": row["file_a"], "file_b": row["file_b"], "expected": expected,
                        "distance_fraction": round(frac, 4), "verdict": verdict_for(frac),
                        "correct": verdict_for(frac) == EXPECTED_VERDICT[expected]})

    by_class = {}
    for cls in ("same", "related", "different"):
        values = [r["distance_fraction"] for r in results if r["expected"] == cls]
        if values:
            by_class[cls] = {"n": len(values), "min": min(values), "mean": round(mean(values), 4),
                             "max": max(values)}

    def boundary(low: str, high: str):
        """Midpoint between two classes if they do not overlap, else None."""
        if low in by_class and high in by_class and by_class[low]["max"] < by_class[high]["min"]:
            return round((by_class[low]["max"] + by_class[high]["min"]) / 2, 3)
        return None

    return {
        "pairs": results,
        "by_class": by_class,
        "accuracy": round(mean(r["correct"] for r in results), 4) if results else None,
        "current": {"near_duplicate_max": NEAR_DUPLICATE_MAX_FRACTION,
                    "related_max": RELATED_MAX_FRACTION},
        "suggested": {"near_duplicate_max": boundary("same", "related"),
                      "related_max": boundary("related", "different")},
    }


def check_ela(folder: Path, rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        data = (folder / row["file"]).read_bytes()
        result, *_ = analyse(data, quality=DEFAULT_QUALITY)
        item = {"file": row["file"], "format": result.input_format,
                "edited": row["edited"].lower() == "yes", "mean_error": result.mean_error,
                "p99_error": result.p99_error, "max_error": result.max_error,
                "edit_to_image_ratio": None, "brightest_block_in_edit": None}
        if result.input_format != "JPEG":
            item["note"] = "not JPEG: ELA not applicable"
        elif item["edited"] and all(row.get(k) for k in ("x", "y", "w", "h")):
            x, y, w, hgt = (int(row[k]) for k in ("x", "y", "w", "h"))
            image, _ = load_rgb(data)
            diff = error_level(image, DEFAULT_QUALITY)
            inside = region_mean(diff, (x, y, x + w, y + hgt))
            item["edit_to_image_ratio"] = round(inside / result.mean_error, 2) \
                if result.mean_error else None
            item["brightest_block_in_edit"] = any(
                b["x"] < x + w and b["x"] + b["w"] > x and b["y"] < y + hgt and b["y"] + b["h"] > y
                for b in result.brightest_blocks)
        out.append(item)
    return out


def write_report(folder: Path, phash: dict, ela: list[dict]) -> None:
    md = ["# Forensics threshold re-check (realistic consented screenshots)", "",
          f"Run: {datetime.now().isoformat(timespec='seconds')}. Samples: {len(phash['pairs'])} "
          f"pHash pairs, {len(ela)} ELA images. pHash {DEFAULT_HASH_SIZE * DEFAULT_HASH_SIZE}-bit.",
          "", "## pHash", "",
          "| File A | File B | Expected | Distance | Verdict | Correct |",
          "|---|---|---|---|---|---|"]
    md += [f"| {r['file_a']} | {r['file_b']} | {r['expected']} | {r['distance_fraction']:.3f} | "
           f"{r['verdict']} | {'yes' if r['correct'] else '**no**'} |" for r in phash["pairs"]]
    md += ["", "| Expected | n | Min | Mean | Max |", "|---|---|---|---|---|"]
    md += [f"| {c} | {v['n']} | {v['min']:.3f} | {v['mean']:.3f} | {v['max']:.3f} |"
           for c, v in phash["by_class"].items()]
    cur, sug = phash["current"], phash["suggested"]

    def show(value):
        return "classes overlap, no clean boundary" if value is None else f"{value:.3f}"

    md += ["", f"Verdict accuracy with current thresholds: **{phash['accuracy']}**", "",
           "| Threshold | Current | Midpoint suggested by this data |", "|---|---|---|",
           f"| near-duplicate max | {cur['near_duplicate_max']} | "
           f"{show(sug['near_duplicate_max'])} |",
           f"| related max | {cur['related_max']} | {show(sug['related_max'])} |", "",
           "Change a threshold only if the data separates the classes and the samples are "
           "representative; record the decision and its evidence either way.", ""]
    if ela:
        md += ["## ELA (JPEG only)", "",
               "| File | Edited | Mean | P99 | Max | Edit / image ratio "
               "| Brightest block in edit |",
               "|---|---|---|---|---|---|---|"]
        for e in ela:
            ratio = "-" if e["edit_to_image_ratio"] is None else e["edit_to_image_ratio"]
            inside = "-" if e["brightest_block_in_edit"] is None else e["brightest_block_in_edit"]
            md.append(f"| {e['file']} | {e['edited']} | {e['mean_error']} | {e['p99_error']} | "
                      f"{e['max_error']} | {ratio} | {inside} |")
        md += ["", "A ratio well above 1 means the edited area stands out from the rest of the "
               "image. ELA is an indicator for a reviewer, not proof.", ""]
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "threshold_recheck.md").write_text("\n".join(md), encoding="utf-8")
    (RESULTS / "threshold_recheck.json").write_text(
        json.dumps({"phash": phash, "ela": ela}, indent=2), encoding="utf-8")
    print("\n".join(md))
    print(f"Wrote {RESULTS / 'threshold_recheck.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--init", type=Path, help="create the folder with template CSVs")
    group.add_argument("--samples", type=Path, help="folder with images, pairs.csv and ela.csv")
    args = ap.parse_args()
    if args.init:
        init_folder(args.init)
        return
    folder = args.samples
    if (folder.resolve() / ".git").exists() or BACKEND.parent in folder.resolve().parents:
        sys.exit("Keep the real screenshots OUTSIDE the repository (see the docstring).")
    pairs, ela_rows = read_csv(folder / "pairs.csv"), read_csv(folder / "ela.csv")
    if not pairs and not ela_rows:
        sys.exit(f"No pairs.csv or ela.csv in {folder}. Run with --init first.")
    write_report(folder, check_phash(folder, pairs), check_ela(folder, ela_rows))


if __name__ == "__main__":
    main()
