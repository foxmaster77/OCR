from dataclasses import dataclass, field
from pathlib import Path
import time
from typing import Any

from app.services.pdf_extractor import extract_pdf_pages
from app.services.preprocessor import preprocess_for_ocr


@dataclass
class OcrBlock:
    text: str
    bbox: list[float]  # [x0, y0, x1, y1] in preview image pixel coordinates
    confidence: float


@dataclass
class PageOcrResult:
    page_number: int
    width: int
    height: int
    raw_text: str
    blocks: list[OcrBlock] = field(default_factory=list)
    tables: list[list[list[str | None]]] = field(default_factory=list)
    mean_confidence: float | None = None
    processing_method: str = "unprocessed"
    warnings: list[str] = field(default_factory=list)


@dataclass
class DocumentOcrOutput:
    pages: list[PageOcrResult]
    processing_method: str
    duration_ms: int
    warnings: list[str] = field(default_factory=list)


class OcrEngineManager:
    """Lazy-loading, cached PaddleOCR & PP-StructureV3 manager."""

    def __init__(self) -> None:
        self._ocr_model: Any = None
        self._structure_model: Any = None
        self._load_error: str | None = None

    def is_available(self) -> bool:
        try:
            import paddleocr  # noqa: F401
            return True
        except Exception:
            return False

    def get_ocr(self) -> Any:
        if self._ocr_model is None:
            from paddleocr import PaddleOCR

            self._ocr_model = PaddleOCR(
                lang="en",
                use_doc_orientation_classify=True,
                use_doc_unwarping=False,
                use_textline_orientation=True,
            )
        return self._ocr_model

    def process_document(
        self,
        original_path: Path,
        extension: str,
        page_image_paths: list[Path],
    ) -> DocumentOcrOutput:
        """
        Run hybrid extraction:
        - Use pdfplumber on PDF pages that contain reliable selectable text.
        - Use PaddleOCR on image uploads and scanned PDF pages.
        """
        started = time.perf_counter()
        warnings: list[str] = []
        pages_out: list[PageOcrResult] = []

        pdf_pages = extract_pdf_pages(original_path) if extension == ".pdf" else []
        methods_used: set[str] = set()

        for idx, img_path in enumerate(page_image_paths, start=1):
            from PIL import Image

            with Image.open(img_path) as im:
                img_w, img_h = im.size

            pdf_page = pdf_pages[idx - 1] if idx - 1 < len(pdf_pages) else None
            if pdf_page is not None and pdf_page.has_reliable_text:
                scale_x = img_w / max(pdf_page.width, 1.0)
                scale_y = img_h / max(pdf_page.height, 1.0)
                blocks = [
                    OcrBlock(
                        text=w.text,
                        bbox=[
                            round(w.bbox[0] * scale_x, 2),
                            round(w.bbox[1] * scale_y, 2),
                            round(w.bbox[2] * scale_x, 2),
                            round(w.bbox[3] * scale_y, 2),
                        ],
                        confidence=1.0,
                    )
                    for w in pdf_page.words
                ]
                methods_used.add("pdfplumber_native")
                pages_out.append(
                    PageOcrResult(
                        page_number=idx,
                        width=img_w,
                        height=img_h,
                        raw_text=pdf_page.raw_text,
                        blocks=blocks,
                        tables=pdf_page.tables,
                        mean_confidence=1.0,
                        processing_method="pdfplumber_native",
                    )
                )
                continue

            # Scanned PDF page or raster image -> run real PaddleOCR inference
            prep = preprocess_for_ocr(img_path, profile="standard")
            blocks, raw_text, mean_conf, page_warnings = self._run_paddle_on_image(prep)
            if mean_conf is not None and mean_conf < 0.65:
                alt_prep = preprocess_for_ocr(img_path, profile="contrast")
                alt_blocks, alt_text, alt_conf, alt_warnings = self._run_paddle_on_image(alt_prep)
                if alt_conf is not None and alt_conf > (mean_conf or 0.0):
                    blocks, raw_text, mean_conf = alt_blocks, alt_text, alt_conf
                    page_warnings = alt_warnings + ["Retried with contrast preprocessing profile."]

            methods_used.add("paddleocr")
            warnings.extend(page_warnings)
            pages_out.append(
                PageOcrResult(
                    page_number=idx,
                    width=img_w,
                    height=img_h,
                    raw_text=raw_text,
                    blocks=blocks,
                    tables=[],
                    mean_confidence=mean_conf,
                    processing_method="paddleocr",
                    warnings=page_warnings,
                )
            )

        duration_ms = int((time.perf_counter() - started) * 1000)
        method_label = "+".join(sorted(methods_used)) if methods_used else "none"
        return DocumentOcrOutput(
            pages=pages_out,
            processing_method=method_label,
            duration_ms=duration_ms,
            warnings=warnings,
        )

    def _run_paddle_on_image(self, prep: Any) -> tuple[list[OcrBlock], str, float | None, list[str]]:
        ocr = self.get_ocr()
        results = ocr.predict(prep.image)
        blocks: list[OcrBlock] = []
        lines: list[str] = []
        confidences: list[float] = []
        warnings: list[str] = []

        for res in results or []:
            rec_texts = res.get("rec_texts") if isinstance(res, dict) else getattr(res, "rec_texts", None)
            rec_scores = res.get("rec_scores") if isinstance(res, dict) else getattr(res, "rec_scores", None)
            rec_boxes = res.get("rec_boxes") if isinstance(res, dict) else getattr(res, "rec_boxes", None)
            dt_polys = res.get("dt_polys") if isinstance(res, dict) else getattr(res, "dt_polys", None)

            if rec_texts is None:
                continue

            for idx, text in enumerate(rec_texts):
                clean_text = str(text).strip()
                if not clean_text:
                    continue
                conf = float(rec_scores[idx]) if rec_scores is not None and idx < len(rec_scores) else 0.0
                bbox = [0.0, 0.0, 0.0, 0.0]
                if rec_boxes is not None and idx < len(rec_boxes):
                    b = rec_boxes[idx]
                    bbox = [
                        round(float(b[0]) * prep.scale_x, 2),
                        round(float(b[1]) * prep.scale_y, 2),
                        round(float(b[2]) * prep.scale_x, 2),
                        round(float(b[3]) * prep.scale_y, 2),
                    ]
                elif dt_polys is not None and idx < len(dt_polys):
                    poly = dt_polys[idx]
                    xs = [float(pt[0]) * prep.scale_x for pt in poly]
                    ys = [float(pt[1]) * prep.scale_y for pt in poly]
                    bbox = [round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)]

                blocks.append(OcrBlock(text=clean_text, bbox=bbox, confidence=round(conf, 4)))
                lines.append(clean_text)
                confidences.append(conf)

        if not blocks:
            warnings.append("OCR detected no text blocks on this page.")

        mean_conf = round(sum(confidences) / len(confidences), 4) if confidences else None
        return blocks, "\n".join(lines), mean_conf, warnings


ocr_engine = OcrEngineManager()
