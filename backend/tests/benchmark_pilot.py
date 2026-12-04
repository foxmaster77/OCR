"""Measure a single synthetic OCR mode and invoice type against a local checkout.

An isolated database prevents invoice caching between runs. Request more trials
for workload measurements and use separate processes to compare RSS by mode.
"""
import argparse
import json
from math import ceil
import os
from decimal import Decimal
from pathlib import Path
from statistics import median
import sys
import tempfile
from time import perf_counter

def main() -> None:
    parser = argparse.ArgumentParser(description="Measure synthetic invoice uploads in a disposable database.")
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--mode", choices=("stable", "adaptive", "rapid", "precision"), required=True)
    parser.add_argument("--kind", choices=("native", "raster", "scanned"), required=True)
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be at least 1")
    repo = args.repo.resolve()
    kind = args.kind
    sys.path.insert(0, str(repo / "backend" / "tests"))
    from benchmark_performance import _get_peak_rss_mb, _make_native_pdf, _make_raster_png, _make_scanned_pdf
    from fastapi.testclient import TestClient
    from app.core import config, database
    from app.main import app
    from app.services.ocr_engine import ocr_engine

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        options = config.settings
        options.database_url = f"sqlite:///{(root / 'qa.db').as_posix()}"
        for directory in ("upload", "processed", "backup"):
            setattr(options, directory + "_dir", root / directory)
        database.engine = database._create_engine(options.database_url)
        database.SessionLocal.configure(bind=database.engine)
        options.enable_ppstructure = False
        options.warmup_on_startup = False
        with TestClient(app) as client:
            client.post("/api/auth/setup", json=dict(username="pilot_qa", password="Password123", full_name="Pilot QA")).raise_for_status()
            if kind != "native":
                t0 = perf_counter()
                ocr_engine.get_ocr()
                print(json.dumps(dict(cold_ms=round((perf_counter()-t0)*1000), logical_cpus=os.cpu_count())), flush=True)
            mode = args.mode
            times, matches, complete_rows = [], 0, 0
            for trial in range(args.trials):
                if kind == "native":
                    filename, mime = "synthetic.pdf", "application/pdf"
                    payload = _make_native_pdf().replace(b"%%EOF", f"% {mode} {trial}\n%%EOF".encode())
                    truths = ("Metformin 500mg", "MET500", "11/2027", 10, 40, 400)
                else:
                    filename, mime = "synthetic.png", "image/png"
                    payload = _make_raster_png(f"PILOT-{trial:02d}")
                    if kind == "scanned":
                        filename, mime = "synthetic.pdf", "application/pdf"
                        payload = _make_scanned_pdf(payload)
                    truths = ("Cefixime 200mg Tab", "B0I8S5", "10/2027", 10, 110, 1100)
                query = "" if mode == "stable" else "?ocr_mode=" + mode
                start = perf_counter()
                response = client.post("/api/invoices/upload" + query, files={"file": (filename, payload, mime)})
                latency = round((perf_counter()-start)*1000)
                response.raise_for_status()
                data = response.json()
                assert "hash_cache" not in (data.get("processing_method") or "")
                item = data["items"][0] if len(data["items"]) == 1 else {}
                actual = (item.get("product_name"), item.get("batch_number"), item.get("expiry_date"),
                          *(Decimal(item[k]) if item.get(k) is not None else None
                            for k in ("quantity", "purchase_rate", "line_amount")))
                count = sum(a == b for a, b in zip(actual, truths))
                times.append(latency)
                matches += count
                complete_rows += count == len(truths)
                print(json.dumps(dict(mode=mode, kind=kind, trial=trial+1, ms=latency, matches=count,
                                      row=[str(x) for x in actual], method=data.get("processing_method"),
                                      peak_rss_mb=_get_peak_rss_mb())), flush=True)
            print(json.dumps(dict(mode=mode, kind=kind, median_ms=median(times),
                                  p95_ms=sorted(times)[ceil(0.95 * len(times)) - 1] if len(times) >= 20 else None,
                                  matches=matches,
                                  fields=6*len(times), complete_rows=complete_rows, rows=len(times))), flush=True)
        database.engine.dispose()


if __name__ == "__main__":
    main()
