import hashlib
import json
from pathlib import Path

from .score import HEADER, ROW

SPLITS = {"train", "validation", "test"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def local(root, relative):
    if not isinstance(relative, str) or Path(relative).is_absolute():
        raise ValueError("Expected a local relative path")
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("Dataset file missing or outside corpus")
    return path


def inspect(root, score_split=None):
    manifest = json.loads((root / "manifest.json").read_text("utf-8-sig"))
    real = manifest["kind"] == "real"
    if not real and manifest["kind"] != "synthetic":
        raise ValueError("Unknown corpus kind")
    docs = manifest["documents"]
    if not docs:
        raise ValueError("Empty manifest")
    ids, hashes, groups, splits = set(), set(), {}, set()
    fingerprints = []
    for d in docs:
        split = d["split"]
        if split not in SPLITS or not isinstance(d["id"], str) or not d["id"].strip() or d["id"] in ids:
            raise ValueError("Invalid split or duplicate/empty document ID")
        splits.add(split)
        ids.add(d["id"])
        for key in ("supplier", "layout"):
            group = d[key].strip().casefold() if isinstance(d.get(key), str) else ""
            if not group or groups.setdefault((key, group), split) != split:
                raise ValueError("Supplier or layout leaks across splits")
        if real:
            reviewers = [str(d.get(k) or "").strip().casefold() for k in ("annotator", "verifier")]
            if (d.get("authorized") is not True or d.get("anonymized") is not True
                    or d.get("verified") is not True or not all(reviewers) or len(set(reviewers)) != 2):
                raise ValueError("Missing real-data authorization or independent review")
        source = local(root, d["document"])
        if source.suffix.lower() not in {".png", ".jpg", ".jpeg", ".pdf"}:
            raise ValueError("Unsupported document format")
        image_hash = digest(source.read_bytes())
        if image_hash in hashes:
            raise ValueError("Duplicate document bytes")
        hashes.add(image_hash)
        label = local(root, d["label"]).read_bytes()
        if split == score_split:
            ref = json.loads(label)
            if not isinstance(ref["text"], str) or not ref["text"].strip() or not isinstance(ref["items"], list):
                raise ValueError("Missing transcript or invalid row list")
            for keys, record in [(HEADER, ref["header"])] + [(ROW, row) for row in ref["items"]]:
                for k in keys:
                    if k not in record or (record[k] is not None and not isinstance(record[k], str)):
                        raise ValueError("Each declared field needs a string or explicit null")
        fingerprints.append([d, image_hash, digest(label)])
    if real and splits != SPLITS:
        raise ValueError("Real release corpus requires all three nonempty group-disjoint splits")
    frozen = json.dumps([manifest["kind"], fingerprints], sort_keys=True, separators=(",", ":")).encode()
    return manifest, digest(frozen)
