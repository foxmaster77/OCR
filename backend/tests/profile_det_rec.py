import json
import os
from pathlib import Path
from statistics import median
import sys
import tempfile
import time

import cv2
from PIL import Image, ImageDraw, ImageFont

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.ocr_engine import _configure_paddle_env


def _make_img(path: Path) -> None:
    img = Image.new("RGB", (1400, 1000), "white")
    d = ImageDraw.Draw(img)
    fp = r"C:\Windows\Fonts\arial.ttf"
    f_md = ImageFont.truetype(fp, 22) if Path(fp).exists() else ImageFont.load_default()
    f_sm = ImageFont.truetype(fp, 19) if Path(fp).exists() else ImageFont.load_default()
    d.text((60, 45), "MEDLIFE HEALTHCARE DISTRIBUTORS", fill="black", font=f_md)
    d.text((920, 45), "Invoice No: PROF-001", fill="black", font=f_md)
    cols = [(60, "Product"), (430, "HSN"), (540, "Batch"), (700, "Expiry"), (840, "Qty"), (960, "Rate"), (1140, "Amount")]
    for x, lbl in cols:
        d.text((x, 195), lbl, fill="black", font=f_sm)
    for idx, r in enumerate(
        [
            ["Amoxicillin 500mg Cap", "3004", "AMX884", "10/2027", "20", "135.00", "2700.00"],
            ["Azithromycin 250mg Tab", "3004", "AZT219", "08/2027", "10", "105.00", "1050.00"],
        ]
    ):
        for (x, _), val in zip(cols, r):
            d.text((x, 260 + idx * 60), val, fill="black", font=f_sm)
    img.save(path, format="PNG")


def measure_ms(predict, trials: int = 3) -> list[int]:
    predict()
    elapsed = []
    for _ in range(trials):
        start = time.perf_counter()
        predict()
        elapsed.append(round((time.perf_counter() - start) * 1000))
    return elapsed


def main() -> None:
    _configure_paddle_env()
    from paddleocr import TextDetection, TextRecognition

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        path = Path(directory) / "synthetic.png"
        _make_img(path)
        image = cv2.imread(str(path))
        if image is None:
            raise RuntimeError("Could not load the synthetic profiling invoice.")

        logical_cpus = os.cpu_count() or 1
        threads_to_test = [count for count in (4, 8, 12, 16) if count <= logical_cpus] or [logical_cpus]
        detector = TextDetection(
            model_name="PP-OCRv6_medium_det", enable_mkldnn=False, cpu_threads=min(logical_cpus, 8),
        )
        detected = list(detector.predict(image))
        boxes = detected[0]["dt_polys"][:25] if detected else []
        crops = []
        for polygon in boxes:
            x, y, width, height = cv2.boundingRect(polygon.astype("int32"))
            crop = image[max(y, 0): y + height, max(x, 0): x + width]
            if crop.size:
                crops.append(crop)
        if not crops:
            raise RuntimeError("Detection produced no crops for recognition profiling.")
        del detector

        detection = {}
        for threads in threads_to_test:
            model = TextDetection(
                model_name="PP-OCRv6_medium_det", enable_mkldnn=False, cpu_threads=threads,
            )
            results = measure_ms(lambda: list(model.predict(image)))
            detection[threads] = {"samples_ms": results, "median_ms": median(results)}
            del model

        recognizer = TextRecognition(
            model_name="PP-OCRv6_medium_rec", enable_mkldnn=False, cpu_threads=min(logical_cpus, 8),
        )
        recognition = {}
        for batch_size in (1, 4, 8, 16):
            results = measure_ms(lambda: list(recognizer.predict(crops, batch_size=batch_size)))
            recognition[batch_size] = {"samples_ms": results, "median_ms": median(results)}

        print(json.dumps({
            "fixture": "synthetic",
            "logical_cpu_count": logical_cpus,
            "recognition_crops": len(crops),
            "detection_by_threads": detection,
            "recognition_by_batch_size": recognition,
        }, indent=2))


if __name__ == "__main__":
    main()
