"""Paired Rapid preprocessing ablation on a generated development image."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.preprocessor import preprocess_for_ocr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    args = parser.parse_args()
    timings = {True: [], False: []}
    hashes = set()
    for i in range(21):
        for report in ((False,True) if i % 2 else (True,False)):
            start = perf_counter()
            result = preprocess_for_ocr(args.image, profile="rapid", max_side=1500, report_quality=report)
            ms = (perf_counter()-start)*1000
            hashes.add(hashlib.sha256(result.image.tobytes()).hexdigest())
            if i:
                timings[report].append(ms)
    if len(hashes) != 1:
        raise AssertionError("Prepared pixels differ")
    print(json.dumps({"samples_per_arm":20, "with_quality_median_ms":median(timings[True]),
                      "without_quality_median_ms":median(timings[False]), "identical_pixels":True}, indent=2))


if __name__ == "__main__":
    main()
