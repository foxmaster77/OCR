"""Allocate connected supplier/layout groups without opening invoices or labels."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path


def assign(documents, seed):
    parents = {}
    def root(key):
        parents.setdefault(key, key)
        while key != parents[key]:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    def group_keys(doc):
        values = []
        for field in ("supplier", "layout"):
            name = doc[field]
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Every supplier and layout needs a stable group ID")
            values.append((field, name.strip().casefold()))
        return values

    for doc in documents:
        supplier, layout = group_keys(doc)
        parents[root(layout)] = root(supplier)
    groups = defaultdict(list)
    for doc in documents:
        groups[root(group_keys(doc)[0])].append(doc)
    if len(groups) < 3:
        raise ValueError("Three disjoint supplier/layout components are needed for three splits")

    def order(group):
        ids = sorted(d["id"] for d in group)
        tie = hashlib.sha256(json.dumps([seed, ids]).encode()).hexdigest()
        return -len(group), tie

    targets = {"train":.70, "validation":.15, "test":.15}
    sizes = {split:0 for split in targets}
    result = []
    for i, group in enumerate(sorted(groups.values(), key=order)):
        remaining = len(groups) - i
        empty = [k for k in targets if sizes[k] == 0]
        eligible = empty if len(empty) == remaining else targets
        split = max(eligible, key=lambda k: targets[k] * len(documents) - sizes[k])
        sizes[split] += len(group)
        result.extend(dict(doc, split=split) for doc in group)
    return sorted(result, key=lambda d: d["id"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--seed", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    raw = json.loads(args.inventory.read_text("utf-8-sig"))
    raw["documents"] = assign(raw["documents"], args.seed)
    raw["split_seed"] = args.seed
    with args.out.open("x", encoding="utf-8") as fp:
        json.dump(raw, fp, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
