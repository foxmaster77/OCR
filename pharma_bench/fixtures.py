"""Generate public development smoke fixtures from the project's synthetic templates."""
import argparse
import json
from pathlib import Path
import sys


def create(root):
    if root.exists() and any(root.iterdir()):
        raise ValueError("Use an empty fixture directory")
    root.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "tests"))
    from benchmark_performance import _make_native_pdf, _make_raster_png
    from reportlab import rl_config
    rl_config.invariant = 1
    docs = []
    for idx, (name, content, number, total, row, transcript) in enumerate([
        ("native.pdf", _make_native_pdf(), "PERF-NAT-01", "448.00",
         ["Metformin 500mg","MET500","11/2027","10","40.00","400.00"],
         "PERF NAT PHARMA Invoice No: PERF-NAT-01 Date: 04/12/2026 Product Batch Expiry Qty Rate Amount "
         "Metformin 500mg MET500 11/2027 10 40.00 400.00 Grand Total: 448.00"),
        ("raster.png", _make_raster_png("BENCH-01"), "BENCH-01", "1232.00",
         ["Cefixime 200mg Tab","B0I8S5","10/2027","10","110.00","1100.00"],
         "PERF SCAN PHARMA Invoice No: BENCH-01 GSTIN: 27AAACA8821K1Z4 Date: 04/12/2026 "
         "Product Batch Expiry Qty Rate Amount Cefixime 200mg Tab B0I8S5 10/2027 10 110.00 1100.00 Grand Total: 1232.00"),
    ]):
        from .score import ROW
        label = name + ".gt.json"
        (root/name).write_bytes(content)
        (root/label).write_text(json.dumps({"text": transcript, "header": {"invoice_number": number, "grand_total": total},
                                           "items": [dict(zip(ROW, row))]}, indent=2), encoding="utf-8")
        docs.append({"id": str(idx), "supplier": "demo-"+str(idx), "layout": "demo-"+str(idx),
                     "split": "validation", "document": name, "label": label})
    (root/"manifest.json").write_text(json.dumps({"kind":"synthetic","documents":docs}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    create(parser.parse_args().directory)
