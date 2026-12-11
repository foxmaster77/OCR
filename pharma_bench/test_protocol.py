import json
from pathlib import Path
import pytest

from .dataset import inspect, local
from .run import EMPTY
from .score import ROW, distance, score, summarize


def ref():
    return {"text":"ABC", "header":{"invoice_number":"I01","grand_total":"100.00"},
            "items":[dict(zip(ROW, ("Rx","B01","10/27","2","50","100")))]}


def test_scoring():
    a = ref()
    b = ref()
    b["header"]["grand_total"] = "100"
    assert summarize(score(a,b))["field_exact"] == 1
    b["items"].insert(0,{**a["items"][0],"batch_number":"B0I"})
    result = summarize(score(a,b))
    assert result["complete_row_accuracy"] == .5
    assert result["fields"]["batch_number"]["extra"] == 1
    assert summarize(score(a, EMPTY))["cer"] == 1
    assert distance("abCz","abDz") == 1
    assert distance("a", "abc") == 2


def make_corpus(root):
    docs = []
    for i, split in enumerate(("train","validation","test")):
        d = dict(id=str(i),document=f"{i}.png",label=f"{i}.json",supplier=f"S{i}",layout=f"L{i}",split=split,
                 authorized=True,anonymized=True,verified=True,annotator="one",verifier="two")
        (root/d["document"]).write_bytes(str(i).encode())
        (root/d["label"]).write_text(json.dumps(ref()))
        docs.append(d)
    return {"kind":"real","documents":docs}


@pytest.mark.parametrize("change", ["supplier","layout","identity","authorization","duplicate","outside"])
def test_data_gates(tmp_path, change):
    m = make_corpus(tmp_path)
    docs = m["documents"]
    if change in {"supplier","layout"}:
        docs[1][change] = docs[0][change]
    elif change == "identity":
        docs[0]["verifier"] = " ONE "
    elif change == "authorization":
        docs[0]["authorized"] = False
    elif change == "duplicate":
        docs[1]["document"] = docs[0]["document"]
    else:
        docs[1]["label"] = "../outside.json"
    (tmp_path/"manifest.json").write_text(json.dumps(m))
    with pytest.raises(ValueError):
        inspect(tmp_path)


def test_fingerprint_changes_with_labels(tmp_path):
    m = make_corpus(tmp_path)
    (tmp_path/"manifest.json").write_text(json.dumps(m))
    before = inspect(tmp_path)[1]
    label = ref()
    label["text"] += " corrected"
    (tmp_path/"1.json").write_text(json.dumps(label))
    assert before != inspect(tmp_path)[1]


def test_transitive_groups_stay_together():
    from .split import assign
    docs = [dict(id=str(i), supplier=s, layout=l) for i,(s,l) in enumerate(
        [("A","X"),("A","Y"),("B","Y"),("C","Z"),("D","W")])]
    first = assign(docs, "release-1")
    assert first == assign(list(reversed(docs)), "release-1")
    assert len({d["split"] for d in first[:3]}) == 1
    assert {d["split"] for d in first} == {"train","validation","test"}
    with pytest.raises(ValueError):
        assign(docs[:3], "release-1")
