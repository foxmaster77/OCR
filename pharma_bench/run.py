"""Run each engine in a fresh local process on the identical frozen split."""
import argparse
from collections import Counter
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

import psutil

from .dataset import inspect, local
from .score import score, summarize

ENGINES = ("pharma-adaptive", "pharma-rapid", "pharma-precision", "paddle", "tesseract", "embedded-pdf", "paddle-vl")
EMPTY = {"text": "", "header": {}, "items": []}


def unavailable(engine):
    if engine == "tesseract" and not shutil.which("tesseract"):
        return "Tesseract executable unavailable"
    if engine == "paddle-vl":
        if not all(os.environ.get(k) for k in ("BENCH_VL_MODEL", "BENCH_VL_LAYOUT", "BENCH_VL_VERSION")):
            return "Local native VL model, layout model or version unspecified"
        if not all(Path(os.environ[k]).is_dir() for k in ("BENCH_VL_MODEL", "BENCH_VL_LAYOUT")):
            return "Local VL model directory unavailable"
    return None


def predict(engine, source, timeout):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        root = Path(directory)
        start = time.perf_counter()
        command = [sys.executable, "-m", "pharma_bench.worker", engine, str(source), str(root)]
        proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        handle = psutil.Process(proc.pid)
        peak = 0
        timed_out = False
        try:
            while proc.poll() is None:
                if time.perf_counter() - start > timeout:
                    timed_out = True
                    break
                rss = 0
                try:
                    for child in [handle, *handle.children(recursive=True)]:
                        try:
                            rss += child.memory_info().rss
                        except psutil.NoSuchProcess:
                            pass
                except psutil.NoSuchProcess:
                    pass
                peak = max(peak, rss)
                time.sleep(.05)
        finally:
            if proc.poll() is None:
                try:
                    for child in handle.children(recursive=True):
                        try:
                            child.kill()
                        except psutil.NoSuchProcess:
                            pass
                finally:
                    proc.kill()
            proc.wait()
        ms = (time.perf_counter()-start)*1000
        if proc.returncode:
            error = root/"failure.txt"
            reason = "timeout" if timed_out else error.read_text("ascii") if error.exists() else "worker_exit"
            return EMPTY, ms, peak, reason
        pred = json.loads((root/"prediction.json").read_text("utf-8"))
        return pred, ms, max(peak, pred.pop("self_peak_bytes")), None


def prediction_key(pred):
    fields = {k: pred[k] for k in ("header", "items")}
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def human_times(path, fingerprint, manifest, split):
    times = {}
    if path:
        allowed = {d["id"] for d in manifest["documents"] if d["split"] == split}
        with path.open(encoding="utf-8-sig", newline="") as fp:
            for row in csv.DictReader(fp):
                key = (row["engine"], row["document_id"])
                seconds = float(row["seconds"])
                if (row["corpus_sha256"] != fingerprint or key[1] not in allowed or key[0] not in ENGINES
                        or key in times or not math.isfinite(seconds) or seconds <= 0):
                    raise ValueError("Invalid or duplicate correction observation")
                times[key] = (row["prediction_sha256"], seconds)
    return times


def provenance():
    repo = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for folder in (repo / "pharma_bench", repo / "backend/app"):
        for path in sorted(folder.rglob("*.py")):
            digest.update(path.relative_to(repo).as_posix().encode() + b"\0")
            digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def model_files():
    cache = Path(os.getenv("PADDLE_PDX_CACHE_HOME", str(Path.home()/".paddlex"))) / "official_models"
    hashes = {}
    for name in ("PP-OCRv6_medium_det","PP-OCRv6_medium_rec","PP-LCNet_x1_0_doc_ori","PP-LCNet_x1_0_textline_ori"):
        for path in sorted((cache/name).glob("inference.*")):
            with path.open("rb") as fp:
                hashes[f"{name}/{path.name}"] = hashlib.file_digest(fp,"sha256").hexdigest()
    return hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--split", choices=("validation","test"), default="validation")
    parser.add_argument("--engines", nargs="+", choices=ENGINES, default=["pharma-adaptive","paddle","tesseract","embedded-pdf","paddle-vl"])
    parser.add_argument("--lock", help="Previously recorded corpus SHA-256; mandatory for held-out testing")
    parser.add_argument("--fingerprint", action="store_true")
    parser.add_argument("--correction-csv", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    manifest, fingerprint = inspect(args.corpus, None if args.fingerprint else args.split)
    if args.fingerprint:
        print(fingerprint)
        return
    if args.lock and args.lock != fingerprint or args.split == "test" and not args.lock:
        parser.error("Supply the matching frozen corpus fingerprint")
    if len(set(args.engines)) != len(args.engines) or args.timeout <= 0:
        parser.error("Choose distinct engines and a positive timeout")
    docs = sorted((d for d in manifest["documents"] if d["split"] == args.split), key=lambda d: d["id"])
    if not docs:
        parser.error("No documents in requested split")
    times = human_times(args.correction_csv, fingerprint, manifest, args.split)
    report = {"protocol": 1, "kind": manifest["kind"], "split": args.split, "corpus_sha256": fingerprint,
              "documents": len(docs), "suppliers": len({d["supplier"].strip().casefold() for d in docs}),
              "layouts": len({d["layout"].strip().casefold() for d in docs}), "timeout_s": args.timeout,
              "hardware": {"cpu": platform.processor(), "physical_cores": psutil.cpu_count(logical=False),
                           "logical_cpus": os.cpu_count(), "ram_bytes": psutil.virtual_memory().total,
                           "platform": platform.platform()},
              "python": platform.python_version(), "versions": {}, "engines": {}}
    report["source_sha256"] = provenance()
    report["cached_model_files"] = model_files()
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            report["hardware"]["cpu"] = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.core.config import settings
    report["settings"] = {k:getattr(settings,k) for k in ("ocr_cpu_threads","ocr_recognition_batch_size",
        "pdf_render_scale","max_preprocess_side","max_image_pixels","ocr_timeout_seconds")}
    for package in ("paddleocr", "paddlepaddle", "paddlex", "pdfplumber", "psutil", "opencv-python","reportlab","pillow"):
        try:
            report["versions"][package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            pass
    import cv2
    report["versions"]["opencv"] = cv2.__version__
    if shutil.which("tesseract") and "tesseract" in args.engines:
        version = subprocess.check_output(["tesseract", "--version"], text=True)
        report["versions"]["tesseract"] = version.splitlines()[0]
    for engine in args.engines:
        reason = unavailable(engine)
        if reason:
            report["engines"][engine] = {"status":"unavailable", "reason":reason, "evaluated":0}
            continue
        totals, failures = Counter(), Counter()
        durations, peaks, corrections = [], [], []
        by_format = {}
        for d in docs:
            prediction, ms, memory, failure = predict(engine, local(args.corpus,d["document"]), args.timeout)
            if failure:
                failures[failure] += 1
            reference = json.loads(local(args.corpus, d["label"]).read_bytes())
            metrics = score(reference, prediction)
            totals.update(metrics)
            fmt = Path(d["document"]).suffix.lower()
            group = by_format.setdefault(fmt, Counter())
            group.update(metrics)
            group["documents"] += 1
            durations.append(ms)
            peaks.append(memory)
            if (engine,d["id"]) in times:
                expected_prediction, seconds = times[(engine,d["id"])]
                if expected_prediction != prediction_key(prediction):
                    raise ValueError("Correction observation belongs to different model output")
                corrections.append(seconds)
        report["engines"][engine] = {"status":"completed" if not failures else "completed_with_failures",
            "evaluated":len(docs), "failures":dict(failures), **summarize(totals),
            "by_format":{k:{"documents":v["documents"], **summarize(v)} for k,v in by_format.items()},
            "median_ms":round(statistics.median(durations),2),
            "p95_ms":round(sorted(durations)[math.ceil(.95*len(durations))-1],2),
            "peak_mib":round(max(peaks)/2**20,2), "correction_samples":len(corrections),
            "median_human_correction_s":statistics.median(corrections) if corrections else None}
        print(engine, report["engines"][engine]["status"], flush=True, file=sys.stderr)
    if inspect(args.corpus)[1] != fingerprint:
        raise ValueError("Corpus changed during execution; discard run")
    content = json.dumps(report, indent=2, allow_nan=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content+"\n", encoding="utf-8")
    else:
        print(content)


if __name__ == "__main__":
    main()
