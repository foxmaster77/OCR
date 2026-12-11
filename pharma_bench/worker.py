"""Single-document subprocess; predictions and previews are local temporary files."""
import csv
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from .score import ROW, HEADER


def extract(engine, doc, work):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.core.config import settings
    from app.services.ingestion import render_document_pages, validate_upload
    from app.services.invoice_parser import parse_pharmacy_invoice
    from app.services.ocr_engine import DocumentOcrOutput, OcrBlock, PageOcrResult, ocr_engine
    from app.services.table_reconstructor import reconstruct_reading_order_text, reconstruct_tables_from_blocks
    from PIL import Image

    settings.processed_dir = work
    settings.enable_ppstructure = False
    ext, _ = validate_upload(doc.name, doc.read_bytes(), None)
    images = render_document_pages(doc, ext, 1)
    if engine.startswith("pharma-"):
        output = ocr_engine.process_document(doc, ext, images, mode=engine.split("-", 1)[1])
        if any(page.processing_method in {"ocr_error", "timeout"} for page in output.pages):
            raise RuntimeError("Incomplete OCR")
    else:
        pages = []
        if engine == "paddle":
            model = ocr_engine.get_ocr()
        if engine == "paddle-vl":
            from paddleocr import PaddleOCRVL
            model = PaddleOCRVL(pipeline_version=os.environ["BENCH_VL_VERSION"],
                                vl_rec_backend="native", vl_rec_model_dir=os.environ["BENCH_VL_MODEL"],
                                layout_detection_model_dir=os.environ["BENCH_VL_LAYOUT"], device="gpu:0",
                                use_doc_unwarping=False, use_doc_orientation_classify=False)
        if engine == "embedded-pdf" and ext == ".pdf":
            from app.services.pdf_extractor import extract_pdf_pages
            native = extract_pdf_pages(doc)
        for idx, image in enumerate(images):
            with Image.open(image) as im:
                width, height = im.size
            blocks = []
            tables = []
            if engine == "paddle":
                result = next(iter(model.predict(str(image))))
                for word, box, confidence in zip(result["rec_texts"], result["rec_boxes"], result["rec_scores"], strict=True):
                    blocks.append(OcrBlock(str(word), list(map(float, box)), float(confidence)))
            elif engine == "tesseract":
                data = subprocess.check_output([shutil.which("tesseract"), str(image), "stdout", "-l", "eng",
                                                "--psm", "6", "tsv"], stderr=subprocess.DEVNULL)
                for token in csv.DictReader(io.StringIO(data.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE):
                    if token["level"] == "5" and token["text"].strip():
                        x, y, w, h = [int(token[k]) for k in ("left", "top", "width", "height")]
                        blocks.append(OcrBlock(token["text"], [x,y,x+w,y+h], float(token["conf"])/100))
            elif engine == "paddle-vl":
                result = next(iter(model.predict(str(image))))
                for block in result["parsing_res_list"]:
                    blocks.append(OcrBlock(block.content, list(block.bbox), 0.0))
            elif engine == "embedded-pdf" and ext == ".pdf":
                page = native[idx]
                for word in page.words:
                    x, y, r, b = word.bbox
                    blocks.append(OcrBlock(word.text, [x*width/page.width, y*height/page.height,
                                                       r*width/page.width, b*height/page.height], 1.0))
                tables = page.tables
            pages.append(PageOcrResult(idx+1, width, height, reconstruct_reading_order_text(blocks),
                                        blocks=blocks, tables=tables or reconstruct_tables_from_blocks(blocks)))
        output = DocumentOcrOutput(pages, engine, 0)
    parsed = parse_pharmacy_invoice(output, extra_templates=[])
    return {"text": "\n".join(p.raw_text for p in output.pages),
            "header": {k: getattr(parsed, k) for k in HEADER},
            "items": [{k: getattr(item, k) for k in ROW} for item in parsed.items]}


if __name__ == "__main__":
    import socket
    import psutil
    # Block network connections from Python model clients even on an online host.
    def offline(*args, **kwargs):
        raise PermissionError("PHARMA-Bench uses local inference")
    socket.socket.connect = offline
    socket.socket.connect_ex = offline
    os.environ.update(HF_HUB_OFFLINE="1", PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True")
    engine, document, temp = sys.argv[1:]
    private = Path(temp)
    try:
        result = extract(engine, Path(document), private)
        result["self_peak_bytes"] = getattr(psutil.Process().memory_info(), "peak_wset", 0)
        (private / "prediction.json").write_text(json.dumps(result, default=str), encoding="utf-8")
    except Exception as error:
        (private / "failure.txt").write_text(type(error).__name__, encoding="ascii")
        raise SystemExit(1)
