"""Profile synthetic image decode, preprocessing, orientation, and OCR inference."""

import json
import os
from pathlib import Path
import sys
import tempfile
import time

import cv2
from PIL import Image, ImageDraw, ImageFont

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.ocr_engine import _configure_paddle_env
from app.services.preprocessor import preprocess_for_ocr


def _make_sample_png(path: Path) -> None:
    img = Image.new("RGB", (1400, 1000), "white")
    d = ImageDraw.Draw(img)
    fp = r"C:\Windows\Fonts\arial.ttf"
    f_lg = ImageFont.truetype(fp, 28) if Path(fp).exists() else ImageFont.load_default()
    f_md = ImageFont.truetype(fp, 22) if Path(fp).exists() else ImageFont.load_default()
    f_sm = ImageFont.truetype(fp, 19) if Path(fp).exists() else ImageFont.load_default()
    d.text((60, 45), "MEDLIFE HEALTHCARE DISTRIBUTORS", fill="black", font=f_lg)
    d.text((60, 82), "GSTIN: 27AADCM4120F1Z5", fill="black", font=f_sm)
    d.text((920, 45), "Invoice No: PROF-001", fill="black", font=f_md)
    d.text((920, 80), "Date: 04/12/2026", fill="black", font=f_md)
    cols = [(60, "Product"), (430, "HSN"), (540, "Batch"), (700, "Expiry"), (840, "Qty"), (960, "Rate"), (1140, "Amount")]
    for x, lbl in cols:
        d.text((x, 195), lbl, fill="black", font=f_sm)
    rows = [
        ["Amoxicillin 500mg Cap", "3004", "AMX884", "10/2027", "20", "135.00", "2700.00"],
        ["Azithromycin 250mg Tab", "3004", "AZT219", "08/2027", "10", "105.00", "1050.00"],
        ["Pantoprazole 40mg Tab", "3004", "PAN331", "12/2027", "15", "80.00", "1200.00"],
    ]
    y = 260
    for r in rows:
        for (x, _), val in zip(cols, r):
            d.text((x, y), val, fill="black", font=f_sm)
        y += 60
    d.text((920, 490), "Grand Total: Rs 5544.00", fill="black", font=f_lg)
    img.save(path, format="PNG")


def main() -> None:
    _configure_paddle_env()
    from paddleocr import PaddleOCR

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        img_path = Path(td) / "prof.png"
        _make_sample_png(img_path)

        t0 = time.perf_counter()
        raw_img = cv2.imread(str(img_path))
        decode_ms = int((time.perf_counter() - t0) * 1000)

        t1 = time.perf_counter()
        prep_std = preprocess_for_ocr(img_path, profile="standard", max_side=2200)
        prep_std_ms = int((time.perf_counter() - t1) * 1000)

        t1b = time.perf_counter()
        prep_rapid = preprocess_for_ocr(img_path, profile="rapid", max_side=1400)
        prep_rapid_ms = int((time.perf_counter() - t1b) * 1000)

        cpu_threads = max(4, min(8, os.cpu_count() or 4))
        t_init = time.perf_counter()
        ocr = PaddleOCR(
            lang="en",
            enable_mkldnn=False,
            cpu_threads=cpu_threads,
            text_recognition_batch_size=16,
            use_doc_orientation_classify=True,
            use_doc_unwarping=False,
            use_textline_orientation=True,
        )
        init_ms = int((time.perf_counter() - t_init) * 1000)

        # Warmup once
        _ = list(ocr.predict(prep_std.image, use_doc_orientation_classify=False, use_textline_orientation=False) or [])

        # Baseline full pass (max_side=2200 + doc_ori + textline_ori)
        t_base = time.perf_counter()
        res_base = list(ocr.predict(prep_std.image, use_doc_orientation_classify=True, use_textline_orientation=True) or [])
        base_ms = int((time.perf_counter() - t_base) * 1000)

        # No ori (max_side=2200, doc_ori=False, textline_ori=False)
        t_noori = time.perf_counter()
        res_noori = list(ocr.predict(prep_std.image, use_doc_orientation_classify=False, use_textline_orientation=False) or [])
        noori_ms = int((time.perf_counter() - t_noori) * 1000)

        # Rapid pass (max_side=1400, det_limit=960, no ori)
        t_rap = time.perf_counter()
        res_rap = list(ocr.predict(prep_rapid.image, use_doc_orientation_classify=False, use_textline_orientation=False, text_det_limit_side_len=960, text_det_limit_type="max") or [])
        rap_ms = int((time.perf_counter() - t_rap) * 1000)

        def summarize(results):
            texts, scores = [], []
            for r in results:
                rt = r.get("rec_texts") if isinstance(r, dict) else getattr(r, "rec_texts", None)
                rs = r.get("rec_scores") if isinstance(r, dict) else getattr(r, "rec_scores", None)
                if rt is not None:
                    texts.extend(rt)
                if rs is not None:
                    scores.extend([float(x) for x in rs])
            return len(texts), round(sum(scores) / max(1, len(scores)), 4), [t for t in texts if any(k in t for k in ("AMX884", "AZT219", "PAN331", "PROF-001"))]

        print(
            json.dumps(
                {
                    "cpu_count": os.cpu_count(),
                    "cpu_threads_used": cpu_threads,
                    "init_ms": init_ms,
                    "decode_ms": decode_ms,
                    "prep_std_2200_ms": prep_std_ms,
                    "prep_rapid_1400_ms": prep_rapid_ms,
                    "baseline_full_2200_docori_textori_ms": base_ms,
                    "baseline_tokens_conf_hits": summarize(res_base),
                    "no_ori_2200_ms": noori_ms,
                    "no_ori_2200_hits": summarize(res_noori),
                    "rapid_1400_det960_no_ori_ms": rap_ms,
                    "rapid_hits": summarize(res_rap),
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
