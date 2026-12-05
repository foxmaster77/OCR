"""Frozen v1 scoring. Only aggregate counts leave the local run."""
from collections import Counter
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
import unicodedata

HEADER = ("invoice_number", "grand_total")
ROW = ("product_name", "batch_number", "expiry_date", "quantity", "purchase_rate", "line_amount")
NUMERIC = {"grand_total", "quantity", "purchase_rate", "line_amount"}
CRITICAL = {"product_name", "batch_number", "expiry_date", "quantity", "purchase_rate", "grand_total"}


def norm(value):
    return " ".join(unicodedata.normalize("NFC", str(value)).split())


def value_key(field, value):
    if value is None:
        return None
    if field in NUMERIC:
        try:
            number = Decimal(str(value))
            if number.is_finite():
                return number
        except InvalidOperation:
            pass
    return norm(value)


def distance(a, b):
    # Trim exact boundaries before allocating the Levenshtein DP rows.
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    end_a, end_b = len(a), len(b)
    while end_a > start and end_b > start and a[end_a-1] == b[end_b-1]:
        end_a -= 1
        end_b -= 1
    a, b = a[start:end_a], b[start:end_b]
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    prev = list(range(len(b)+1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(row[-1]+1, prev[j]+1, prev[j-1]+(x != y)))
        prev = row
    return prev[-1]


def score(ref, pred):
    counts = Counter()
    a, b = norm(ref["text"]), norm(pred["text"])
    for unit, left, right in (("char", a, b), ("word", a.split(), b.split())):
        counts[unit+"_errors"] = distance(left, right)
        counts[unit+"_units"] = len(left)

    def field(name, expected, actual):
        if expected is None and actual is None:
            return True
        match = value_key(name, expected) == value_key(name, actual)
        counts[name+"_total"] += 1
        counts[name+"_exact"] += int(match)
        if not match:
            kind = "missing" if actual is None else "extra" if expected is None else "wrong"
            counts[name+"_"+kind] += 1
        return match

    for name in HEADER:
        field(name, ref["header"][name], pred["header"].get(name))
    left, right = ref["items"], pred["items"]
    def signatures(rows):
        return [tuple(value_key(k, row.get(k)) for k in ROW) for row in rows]
    matcher = SequenceMatcher(None, signatures(left), signatures(right), autojunk=False)
    for _, i, j, p, q in matcher.get_opcodes():
        for n in range(max(j-i, q-p)):
            expected = left[i+n] if i+n < j else {}
            actual = right[p+n] if p+n < q else {}
            matches = [field(k, expected.get(k), actual.get(k)) for k in ROW]
            counts["row_total"] += 1
            counts["row_exact"] += int(bool(expected and actual) and all(matches))
    return counts


def summarize(c):
    def ratio(a, b):
        return a / b if b else None
    by_field = {}
    for k in HEADER + ROW:
        by_field[k] = {m: c[k+"_"+m] for m in ("total", "exact", "missing", "wrong", "extra")}
        by_field[k]["accuracy"] = ratio(c[k+"_exact"], c[k+"_total"])
    total = sum(c[k+"_total"] for k in by_field)
    critical = sum(c[k+"_total"] for k in CRITICAL)
    return {"cer": ratio(c["char_errors"], c["char_units"]), "wer": ratio(c["word_errors"], c["word_units"]),
            "field_exact": ratio(sum(c[k+"_exact"] for k in by_field), total),
            "complete_row_accuracy": ratio(c["row_exact"], c["row_total"]),
            "critical_error_rate": ratio(sum(c[k+"_total"]-c[k+"_exact"] for k in CRITICAL), critical),
            "row_opportunities": c["row_total"], "critical_opportunities": critical,
            "character_units": c["char_units"], "word_units": c["word_units"], "fields": by_field}
