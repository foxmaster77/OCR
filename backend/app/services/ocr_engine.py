from dataclasses import dataclass, field
import os
from pathlib import Path
import threading
import time
from typing import Any

from PIL import Image

from app.core.config import settings
from app.services.pdf_extractor import extract_pdf_pages
from app.services.preprocessor import (
    PreprocessResult,
    map_box_to_original,
    preprocess_for_ocr,
    rotate_image_file_90,
)
from app.services.table_reconstructor import (
    parse_html_table,
    reconstruct_reading_order_text,
    reconstruct_tables_from_blocks,
)


def _configure_paddle_env() -> None:
    """Configure CPU-safe PaddlePaddle / HuggingFace runtime flags before import."""
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    os.environ.setdefault("FLAGS_use_mkldnn", "0")
    os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "0")


@dataclass
class OcrBlock:
    text: str
    bbox: list[float]  # [x0, y0, x1, y1] in preview PNG pixel coordinates
    confidence: float
    layout_bbox: list[float] | None = None  # Deskewed coordinates for horizontal row clustering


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
    preprocessing_profile: str = "none"
    skew_angle_deg: float = 0.0
    orientation_corrected_deg: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass
class DocumentOcrOutput:
    pages: list[PageOcrResult]
    processing_method: str
    duration_ms: int
    warnings: list[str] = field(default_factory=list)


class OcrEngineManager:
    """Lazy-loading, thread-safe cached PaddleOCR & PP-StructureV3 engine."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._ocr_model: Any = None
        self._structure_model: Any = None
        self._structure_failed: bool = False

    def is_available(self) -> bool:
        try:
            _configure_paddle_env()
            import paddleocr  # noqa: F401
            return True
        except Exception:
            return False

    def get_ocr(self) -> Any:
        with self._lock:
            if self._ocr_model is None:
                _configure_paddle_env()
                from paddleocr import PaddleOCR

                self._ocr_model = PaddleOCR(
                    lang="en",
                    enable_mkldnn=False,
                    use_doc_orientation_classify=True,
                    use_doc_unwarping=False,
                    use_textline_orientation=True,
                )
            return self._ocr_model

    def get_structure(self) -> Any | None:
        if not settings.enable_ppstructure or self._structure_failed:
            return None
        with self._lock:
            if self._structure_model is None and not self._structure_failed:
                try:
                    _configure_paddle_env()
                    from paddleocr import PPStructureV3

                    self._structure_model = PPStructureV3(
                        lang="en",
                        enable_mkldnn=False,
                        use_doc_orientation_classify=False,
                        use_doc_unwarping=False,
                        use_textline_orientation=False,
                        use_seal_recognition=False,
                        use_formula_recognition=False,
                        use_chart_recognition=False,
                        use_table_recognition=True,
                    )
                except Exception:
                    self._structure_failed = True
                    return None
            return self._structure_model

    def process_document(
        self,
        original_path: Path,
        extension: str,
        page_image_paths: list[Path],
    ) -> DocumentOcrOutput:
        """
        Run hybrid extraction across all pages:
        1. Native selectable PDF pages -> pdfplumber (exact text, coords, tables).
        2. Scanned PDF pages or raster images -> OpenCV preprocessing + PaddleOCR (+ PP-StructureV3 tables).
        """
        started = time.perf_counter()
        warnings: list[str] = []
        pages_out: list[PageOcrResult] = []
        methods_used: set[str] = set()

        pdf_pages = []
        if extension == ".pdf":
            try:
                pdf_pages = extract_pdf_pages(original_path)
            except Exception as exc:
                warnings.append(f"pdfplumber extraction warning: {exc}")

        for idx, img_path in enumerate(page_image_paths, start=1):
            elapsed = time.perf_counter() - started
            if elapsed > settings.ocr_timeout_seconds:
                msg = f"OCR timeout budget ({settings.ocr_timeout_seconds}s) exceeded before page {idx}."
                warnings.append(msg)
                with Image.open(img_path) as im:
                    w, h = im.size
                pages_out.append(
                    PageOcrResult(
                        page_number=idx,
                        width=w,
                        height=h,
                        raw_text="",
                        processing_method="timeout",
                        warnings=[msg],
                    )
                )
                continue

            pdf_page = pdf_pages[idx - 1] if idx - 1 < len(pdf_pages) else None
            if pdf_page is not None and pdf_page.has_reliable_text:
                with Image.open(img_path) as im:
                    img_w, img_h = im.size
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
                reading_text = reconstruct_reading_order_text(blocks) or pdf_page.raw_text
                tables = pdf_page.tables or reconstruct_tables_from_blocks(blocks)
                methods_used.add("pdfplumber_native")
                pages_out.append(
                    PageOcrResult(
                        page_number=idx,
                        width=img_w,
                        height=img_h,
                        raw_text=reading_text,
                        blocks=blocks,
                        tables=tables,
                        mean_confidence=1.0,
                        processing_method="pdfplumber_native",
                        preprocessing_profile="native_pdf",
                    )
                )
                continue

            # Raster image or scanned PDF page
            try:
                page_res = self._process_raster_page(idx, img_path, started)
                methods_used.add(page_res.processing_method)
                warnings.extend(page_res.warnings)
                pages_out.append(page_res)
            except Exception as exc:
                err_msg = f"OCR failed on page {idx}: {exc}"
                warnings.append(err_msg)
                with Image.open(img_path) as im:
                    img_w, img_h = im.size
                pages_out.append(
                    PageOcrResult(
                        page_number=idx,
                        width=img_w,
                        height=img_h,
                        raw_text="",
                        processing_method="ocr_error",
                        warnings=[err_msg],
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

    def _process_raster_page(self, page_num: int, img_path: Path, doc_started: float) -> PageOcrResult:
        page_warnings: list[str] = []
        prep = preprocess_for_ocr(img_path, profile="standard")
        blocks, mean_conf, doc_angle, raw_warnings = self._run_paddle_on_prep(prep)
        page_warnings.extend(raw_warnings)

        corrected_deg = 0
        # 1. If Paddle doc orientation classifier rotated the image internally, sync preview PNG to upright
        if doc_angle in (90, 180, 270):
            # Paddle angle is clockwise rotation needed to make image upright or detected angle
            # Use Paddle's output dimensions vs original to confirm rotation direction
            rot_deg = (360 - doc_angle) % 360
            rotate_image_file_90(img_path, rot_deg)
            corrected_deg = rot_deg
            prep = preprocess_for_ocr(img_path, profile="standard")
            blocks, mean_conf, _, _ = self._run_paddle_on_prep(prep)
            page_warnings.append(f"Orientation corrected ({doc_angle}° detected -> rotated preview upright).")

        # 2. Check if boxes are still mostly vertical (sparse 90/270 rotated images where doc classifier abstained)
        if blocks and self._boxes_look_vertical(blocks):
            best_deg = 0
            best_blocks = blocks
            best_conf = mean_conf or 0.0
            best_prep = prep
            for candidate_deg in (90, 270):
                # Test rotation in memory via cv2 before committing to disk
                import cv2

                raw_img = cv2.imread(str(img_path))
                code = cv2.ROTATE_90_CLOCKWISE if candidate_deg == 90 else cv2.ROTATE_90_COUNTERCLOCKWISE
                cand_img = cv2.rotate(raw_img, code)
                temp_path = img_path.with_suffix(".rot_tmp.png")
                cv2.imwrite(str(temp_path), cand_img)
                try:
                    cand_prep = preprocess_for_ocr(temp_path, profile="standard")
                    cand_blocks, cand_conf, _, _ = self._run_paddle_on_prep(cand_prep)
                    if cand_blocks and not self._boxes_look_vertical(cand_blocks):
                        score = (cand_conf or 0.0) + 0.05 * min(len(cand_blocks), 20)
                        best_score = best_conf + (0.0 if best_blocks is blocks else 0.05 * min(len(best_blocks), 20))
                        if best_blocks is blocks or score > best_score:
                            best_deg = candidate_deg
                            best_blocks = cand_blocks
                            best_conf = cand_conf or 0.0
                            best_prep = cand_prep
                finally:
                    temp_path.unlink(missing_ok=True)

            if best_deg != 0:
                rotate_image_file_90(img_path, best_deg)
                corrected_deg = (corrected_deg + best_deg) % 360
                blocks = best_blocks
                mean_conf = round(best_conf, 4)
                prep = best_prep
                page_warnings.append(f"Vertical text layout detected; rotated page {best_deg}° clockwise to upright.")

        best_profile = prep.profile
        # 3. Retry with alternative preprocessing profiles if confidence is low or too few blocks detected
        if (mean_conf is not None and mean_conf < 0.78) or len(blocks) < 4:
            for alt_profile in ("contrast", "sharpen"):
                if (time.perf_counter() - doc_started) > (settings.ocr_timeout_seconds * 0.75):
                    break
                alt_prep = preprocess_for_ocr(img_path, profile=alt_profile)
                alt_blocks, alt_conf, _, _ = self._run_paddle_on_prep(alt_prep)
                if alt_blocks and (
                    (alt_conf or 0.0) > (mean_conf or 0.0) + 0.02
                    or (len(alt_blocks) > len(blocks) and (alt_conf or 0.0) >= (mean_conf or 0.0) - 0.03)
                ):
                    blocks = alt_blocks
                    mean_conf = alt_conf
                    prep = alt_prep
                    best_profile = alt_profile
                    page_warnings.append(f"Retried with '{alt_profile}' preprocessing profile for higher confidence.")

        reading_text = reconstruct_reading_order_text(blocks)
        tables = reconstruct_tables_from_blocks(blocks)
        method_used = "paddleocr"

        # 4. Try PP-StructureV3 for wired/wireless table recognition when enabled and within time budget
        if settings.enable_ppstructure and (time.perf_counter() - doc_started) < (settings.ocr_timeout_seconds * 0.7):
            struct_tables = self._run_ppstructure_tables(img_path)
            if struct_tables:
                tables = struct_tables
                method_used = "paddleocr+ppstructurev3"

        with Image.open(img_path) as im:
            final_w, final_h = im.size

        if not blocks:
            page_warnings.append("OCR detected no readable text on this page.")

        return PageOcrResult(
            page_number=page_num,
            width=final_w,
            height=final_h,
            raw_text=reading_text,
            blocks=blocks,
            tables=tables,
            mean_confidence=mean_conf,
            processing_method=method_used,
            preprocessing_profile=best_profile,
            skew_angle_deg=prep.skew_angle_deg,
            orientation_corrected_deg=corrected_deg,
            warnings=page_warnings,
        )

    @staticmethod
    def _boxes_look_vertical(blocks: list[OcrBlock]) -> bool:
        if len(blocks) < 2:
            return False
        vertical = sum(
            1
            for b in blocks
            if (b.bbox[3] - b.bbox[1]) > (b.bbox[2] - b.bbox[0]) * 1.45
        )
        return vertical >= max(2, int(len(blocks) * 0.6))

    def _run_paddle_on_prep(
        self, prep: PreprocessResult
    ) -> tuple[list[OcrBlock], float | None, int, list[str]]:
        ocr = self.get_ocr()
        with self._infer_lock:
            results = list(ocr.predict(prep.image) or [])
        blocks: list[OcrBlock] = []
        confidences: list[float] = []
        warnings: list[str] = []
        doc_angle = 0

        for res in results:
            preproc_res = res.get("doc_preprocessor_res") if isinstance(res, dict) else getattr(res, "doc_preprocessor_res", None)
            if isinstance(preproc_res, dict) and preproc_res.get("angle") is not None:
                doc_angle = int(preproc_res["angle"])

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

                raw_box = [0.0, 0.0, 0.0, 0.0]
                if rec_boxes is not None and idx < len(rec_boxes):
                    b = rec_boxes[idx]
                    raw_box = [float(b[0]), float(b[1]), float(b[2]), float(b[3])]
                elif dt_polys is not None and idx < len(dt_polys):
                    poly = dt_polys[idx]
                    xs = [float(pt[0]) for pt in poly]
                    ys = [float(pt[1]) for pt in poly]
                    raw_box = [min(xs), min(ys), max(xs), max(ys)]

                # Only apply coordinate inverse transform when doc classifier didn't internally rotate
                mapped_box = raw_box if doc_angle in (90, 180, 270) else map_box_to_original(raw_box, prep)
                layout_box = (
                    [
                        round(raw_box[0] * prep.scale_x, 2),
                        round(raw_box[1] * prep.scale_y, 2),
                        round(raw_box[2] * prep.scale_x, 2),
                        round(raw_box[3] * prep.scale_y, 2),
                    ]
                    if (prep.inv_affine is not None and doc_angle not in (90, 180, 270))
                    else None
                )
                blocks.append(OcrBlock(text=clean_text, bbox=mapped_box, confidence=round(conf, 4), layout_bbox=layout_box))
                confidences.append(conf)

        mean_conf = round(sum(confidences) / len(confidences), 4) if confidences else None
        return blocks, mean_conf, doc_angle, warnings

    def predict_crop(self, image_bgr: Any) -> list[tuple[str, float]]:
        """Run OCR recognition on a pre-cropped BGR region using the singleton model."""
        if not self.is_available():
            return []
        ocr = self.get_ocr()
        with self._infer_lock:
            try:
                results = list(ocr.predict(image_bgr, use_doc_orientation_classify=False) or [])
            except TypeError:
                results = list(ocr.predict(image_bgr) or [])
        out: list[tuple[str, float]] = []
        for res in results:
            rec_texts = res.get("rec_texts") if isinstance(res, dict) else getattr(res, "rec_texts", None)
            rec_scores = res.get("rec_scores") if isinstance(res, dict) else getattr(res, "rec_scores", None)
            if not rec_texts:
                continue
            for idx, text in enumerate(rec_texts):
                clean = str(text).strip()
                if not clean:
                    continue
                conf = float(rec_scores[idx]) if rec_scores is not None and idx < len(rec_scores) else 0.0
                out.append((clean, round(conf, 4)))
        return out

    def _run_ppstructure_tables(self, img_path: Path) -> list[list[list[str | None]]]:
        structure = self.get_structure()
        if structure is None:
            return []
        try:
            import cv2

            img = cv2.imread(str(img_path))
            if img is None:
                return []
            results = list(structure.predict(img) or [])
            tables: list[list[list[str | None]]] = []
            for res in results:
                table_list = res.get("table_res_list") if isinstance(res, dict) else getattr(res, "table_res_list", None)
                if not table_list:
                    continue
                for tbl in table_list:
                    html = tbl.get("pred_html") if isinstance(tbl, dict) else getattr(tbl, "pred_html", None)
                    if html:
                        parsed = parse_html_table(html)
                        if parsed:
                            tables.append(parsed)
            return tables
        except Exception:
            return []


ocr_engine = OcrEngineManager()
