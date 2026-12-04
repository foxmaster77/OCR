import json
from pathlib import Path
import re
from typing import Any

import cv2
import numpy as np
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.entities import AuditLog, Invoice
from app.schemas.invoice import RecoveryCandidate, SelectiveRecoveryResponse, ValidationWarning
from app.services.ocr_engine import ocr_engine
from app.services.validator import validate_invoice


def _safe_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _norm_text(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).upper()


def _enhance_crop(crop_bgr: np.ndarray, profile: str) -> np.ndarray:
    """Upscale and enhance a cropped field region without mutating source files."""
    h, w = crop_bgr.shape[:2]
    scale = 2.5 if max(h, w) < 260 else 2.0
    upscaled = cv2.resize(crop_bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(upscaled, cv2.COLOR_BGR2GRAY)

    if profile == "contrast":
        denoised = cv2.fastNlMeansDenoising(gray, None, h=7, templateWindowSize=7, searchWindowSize=21)
        clahe = cv2.createCLAHE(clipLimit=2.4, tileGridSize=(4, 4))
        enhanced = clahe.apply(denoised)
        return cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)

    # sharpen profile
    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(4, 4))
    l_img = clahe.apply(gray)
    blur = cv2.GaussianBlur(l_img, (0, 0), sigmaX=1.2)
    sharp = cv2.addWeighted(l_img, 1.55, blur, -0.55, 0)
    return cv2.cvtColor(sharp, cv2.COLOR_GRAY2BGR)


def _extract_region_candidates(
    img_bgr: np.ndarray,
    bbox: list[float],
) -> tuple[str | None, float | None, str]:
    """Run contrast and sharpen OCR passes on a cropped bbox region, keeping the highest-confidence read."""
    img_h, img_w = img_bgr.shape[:2]
    x0 = max(0, int(round(bbox[0])) - 16)
    y0 = max(0, int(round(bbox[1])) - 10)
    x1 = min(img_w, int(round(bbox[2])) + 16)
    y1 = min(img_h, int(round(bbox[3])) + 10)
    if x1 - x0 < 8 or y1 - y0 < 6:
        return None, None, "none"

    crop = img_bgr[y0:y1, x0:x1]
    best_text: str | None = None
    best_conf: float | None = None
    best_profile = "contrast"

    for profile in ("contrast", "sharpen"):
        enhanced = _enhance_crop(crop, profile)
        preds = ocr_engine.predict_crop(enhanced)
        if not preds:
            continue
        joined = " ".join(txt for txt, _ in preds).strip()
        mean_conf = round(sum(c for _, c in preds) / len(preds), 4)
        if best_text is None or (mean_conf > (best_conf or 0.0)):
            best_text = joined
            best_conf = mean_conf
            best_profile = profile

    return best_text, best_conf, best_profile


def recover_uncertain_fields(
    db: Session,
    invoice: Invoice,
    actor: str = "department_staff",
    conf_threshold: float = 0.85,
    max_regions: int = 12,
    page_numbers: set[int] | None = None,
) -> SelectiveRecoveryResponse:
    """
    Selectively re-run PaddleOCR on cropped, contrast/sharpen-upscaled regions for
    uncertain critical fields (< conf_threshold or flagged ambiguous batch characters).
    Original values are strictly preserved; disagreements are stored in evidence and flagged.
    """
    page_cache: dict[int, np.ndarray] = {}

    def load_page(page_num: int) -> np.ndarray | None:
        if page_numbers is not None and page_num not in page_numbers:
            return None
        if page_num not in page_cache:
            p = Path(settings.processed_dir) / str(invoice.id) / f"page_{page_num}.png"
            if not p.exists():
                return None
            img = cv2.imread(str(p))
            if img is None:
                return None
            page_cache[page_num] = img
        return page_cache[page_num]

    header_ev = _safe_dict(invoice.header_evidence_json)
    candidates: list[RecoveryCandidate] = []
    regions_inspected = 0
    disagreements = 0

    # 1. Inspect uncertain critical header fields
    critical_header_fields = ("invoice_number", "invoice_date", "supplier_gstin", "grand_total")
    for field_name in critical_header_fields:
        if regions_inspected >= max_regions:
            break
        ev = header_ev.get(field_name)
        if not isinstance(ev, dict):
            continue
        bbox = ev.get("bbox")
        page_num = int(ev.get("page_number") or 1)
        orig_conf = ev.get("ocr_confidence")
        if not (isinstance(bbox, list) and len(bbox) == 4):
            continue
        if orig_conf is not None and float(orig_conf) >= conf_threshold:
            continue

        img = load_page(page_num)
        if img is None:
            continue
        regions_inspected += 1
        rec_text, rec_conf, profile = _extract_region_candidates(img, [float(v) for v in bbox])
        if not rec_text:
            continue

        orig_val = str(ev.get("raw_value") or "")
        disagree = _norm_text(rec_text) != _norm_text(orig_val)
        if disagree:
            disagreements += 1

        ev.setdefault("recovery_candidates", []).append(
            {
                "profile": profile,
                "recovered_text": rec_text,
                "recovered_confidence": rec_conf,
                "disagreement": disagree,
            }
        )
        candidates.append(
            RecoveryCandidate(
                target="header",
                row_index=None,
                field=field_name,
                page_number=page_num,
                original_value=orig_val or None,
                original_confidence=float(orig_conf) if orig_conf is not None else None,
                profile=profile,
                recovered_text=rec_text,
                recovered_confidence=rec_conf,
                disagreement=disagree,
            )
        )

    invoice.header_evidence_json = json.dumps(header_ev)

    # 2. Inspect uncertain / ambiguous critical item cells
    critical_item_fields = ("batch_number", "expiry_date", "quantity", "purchase_rate", "mrp", "line_amount")
    for item in invoice.items:
        if regions_inspected >= max_regions:
            break
        ev = _safe_dict(item.evidence_json)
        conf_info = ev.get("confidence_breakdown") or {}
        ambig_chars = conf_info.get("ambiguous_batch_chars") or []

        for field_name in critical_item_fields:
            if regions_inspected >= max_regions:
                break
            cell_ev = ev.get(field_name)
            if not isinstance(cell_ev, dict):
                continue
            bbox = cell_ev.get("bbox")
            page_num = int(cell_ev.get("page_number") or 1)
            cell_conf = cell_ev.get("ocr_confidence")
            needs_check = (cell_conf is not None and float(cell_conf) < conf_threshold) or (
                field_name == "batch_number" and bool(ambig_chars)
            )
            if not needs_check or not (isinstance(bbox, list) and len(bbox) == 4):
                continue

            img = load_page(page_num)
            if img is None:
                continue
            regions_inspected += 1
            rec_text, rec_conf, profile = _extract_region_candidates(img, [float(v) for v in bbox])
            if not rec_text:
                continue

            orig_val = str(cell_ev.get("raw_value") or getattr(item, field_name, "") or "")
            disagree = _norm_text(rec_text) != _norm_text(orig_val)
            if disagree:
                disagreements += 1

            cell_ev.setdefault("recovery_candidates", []).append(
                {
                    "profile": profile,
                    "recovered_text": rec_text,
                    "recovered_confidence": rec_conf,
                    "disagreement": disagree,
                }
            )
            candidates.append(
                RecoveryCandidate(
                    target="item",
                    row_index=item.row_index,
                    field=field_name,
                    page_number=page_num,
                    original_value=orig_val or None,
                    original_confidence=float(cell_conf) if cell_conf is not None else None,
                    profile=profile,
                    recovered_text=rec_text,
                    recovered_confidence=rec_conf,
                    disagreement=disagree,
                )
            )

        item.evidence_json = json.dumps(ev)

    # Re-run validation and append recovery disagreement notices without mutating field values
    warnings = validate_invoice(db, invoice)
    for cand in candidates:
        if cand.disagreement:
            warnings.append(
                ValidationWarning(
                    code="OCR_RECOVERY_DISAGREEMENT",
                    severity="warning",
                    field=cand.field,
                    row_index=cand.row_index,
                    message=(
                        f"{'Row ' + str(cand.row_index) + ' ' if cand.row_index else ''}{cand.field}: "
                        f"selective recovery ({cand.profile}) read '{cand.recovered_text}' vs original "
                        f"'{cand.original_value or ''}'; original preserved for visual confirmation."
                    ),
                )
            )

    invoice.validation_warnings_json = json.dumps([w.model_dump() for w in warnings])
    db.add(
        AuditLog(
            invoice_id=invoice.id,
            action="SELECTIVE_OCR_RECOVERY",
            field_path="ocr_recovery",
            old_value=f"{regions_inspected} regions checked",
            new_value=f"{len(candidates)} candidate(s), {disagreements} disagreement(s)",
            actor=actor,
        )
    )
    db.commit()

    return SelectiveRecoveryResponse(
        invoice_id=invoice.id,
        regions_inspected=regions_inspected,
        disagreements_found=disagreements,
        candidates=candidates,
    )
