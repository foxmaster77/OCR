"""Time an actual local operator correcting structured fields, without showing the answer key."""
import argparse
import csv
import json
from pathlib import Path
import tempfile
import time

from .dataset import inspect, local
from .run import ENGINES, predict, prediction_key, unavailable
from .score import score


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--id", required=True)
    parser.add_argument("--engine", choices=ENGINES, required=True)
    parser.add_argument("--lock", required=True)
    args = parser.parse_args()
    manifest, fingerprint = inspect(args.corpus)
    if fingerprint != args.lock:
        parser.error("Frozen corpus mismatch")
    docs = [d for d in manifest["documents"] if d["id"] == args.id]
    if len(docs) != 1:
        parser.error("Unknown document")
    doc = docs[0]
    if unavailable(args.engine):
        parser.error(unavailable(args.engine))
    source = local(args.corpus, doc["document"])
    prediction, _, _, error = predict(args.engine, source, 300)
    if error:
        raise RuntimeError("Inference failed; no human observation recorded")
    observations = args.corpus / ("corrections-" + doc["split"] + ".csv")
    if observations.exists():
        with observations.open(encoding="utf-8", newline="") as fp:
            if any(r["document_id"] == args.id and r["engine"] == args.engine for r in csv.DictReader(fp)):
                parser.error("An observation already exists for this pair")
    with tempfile.TemporaryDirectory() as folder:
        draft = Path(folder) / "draft.json"
        draft.write_text(json.dumps({k: prediction[k] for k in ("header", "items")}, indent=2, ensure_ascii=False),
                         encoding="utf-8")
        input("Press Enter when the reviewer is ready to begin. ")
        start = time.perf_counter()
        print("Open the local invoice and edit the JSON draft in a local text editor.", source, draft, sep="\n")
        input("Save and close the corrected draft, then press Enter. ")
        seconds = time.perf_counter() - start
        submitted = json.loads(draft.read_text("utf-8-sig"))
        reference = json.loads(local(args.corpus, doc["label"]).read_bytes())
        counts = score(reference, {**submitted, "text":reference["text"]})
        if counts["row_exact"] != counts["row_total"] or any(counts[k] for k in counts if k.endswith(("_wrong","_missing","_extra"))):
            raise ValueError("Draft still disagrees with the verified fields. No completed observation recorded.")
    new = not observations.exists()
    with observations.open("a", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp)
        if new:
            writer.writerow(["corpus_sha256","engine","document_id","prediction_sha256","seconds"])
        writer.writerow([fingerprint, args.engine, args.id, prediction_key(prediction), round(seconds, 3)])
    print("Verified correction time recorded locally.")


if __name__ == "__main__":
    main()
