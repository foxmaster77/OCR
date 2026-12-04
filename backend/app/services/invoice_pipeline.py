import json
from pathlib import Path
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import AuditLog, Invoice, InvoiceItem, InvoiceStatus
from app.services.ingestion import IngestionError, render_document_pages
from app.services.invoice_parser import parse_pharmacy_invoice
from app.services.ocr_engine import (
    DocumentOcrOutput,
    OcrBlock,
    PageOcrResult,
    normalize_ocr_mode,
    ocr_engine,
)
from app.services.ocr_recovery import recover_uncertain_fields
from app.services.preprocessor import rotate_image_file_90
from app.services.supplier_memory import get_active_supplier_templates
from app.services.validator import validate_invoice


def process_stored_document_into_invoice(
    db: Session,
    *,
    stored_path: Path,
    clean_name: str,
    file_hash: str,
    ext: str,
    mime_type: str,
    run_ocr: bool = True,
    recover_uncertain: bool = False,
    ocr_mode: str = "adaptive",
    actor: str = "department_staff",
    audit_action: str = "UPLOAD_INVOICE",
) -> Invoice:
    """
    Shared pipeline for single upload and sequential bulk queue:
    - Creates Invoice row strictly in NEEDS_REVIEW status
    - Renders page PNG previews
    - Reuses hash-cached OCR (only when compatible with requested ocr_mode or exact pdfplumber)
    - Applies active learned supplier templates before defaults
    - Validates financial totals, dates, expiry & duplicates
    """
    eff_mode = normalize_ocr_mode(ocr_mode)
    invoice = Invoice(
        file_hash=file_hash,
        original_filename=clean_name or stored_path.name,
        file_path=str(stored_path),
        mime_type=mime_type,
        status=InvoiceStatus.NEEDS_REVIEW.value,
    )
    db.add(invoice)
    db.flush()

    try:
        page_paths = render_document_pages(stored_path, ext, invoice.id)
    except IngestionError:
        db.rollback()
        stored_path.unlink(missing_ok=True)
        raise

    invoice.page_count = len(page_paths)

    if run_ocr:
        cache_started = perf_counter()
        cached_candidates = db.scalars(
            select(Invoice)
            .where(Invoice.file_hash == file_hash, Invoice.raw_ocr_json.is_not(None), Invoice.id != invoice.id)
            .order_by(Invoice.id.desc())
        )

        ocr_out: DocumentOcrOutput | None = None
        for cached_prev in cached_candidates:
            if not cached_prev.raw_ocr_json:
                continue
            cached_payload = json.loads(cached_prev.raw_ocr_json)
            cached_mode = cached_payload.get("ocr_mode", "adaptive")
            cached_method = cached_payload.get("processing_method", "")
            cached_pages = cached_payload.get("pages", [])
            if len(cached_pages) != len(page_paths) or not cached_pages:
                continue
            if any(page.get("processing_method") in {"ocr_error", "timeout"} for page in cached_pages):
                continue
            all_native = all(page.get("processing_method") == "pdfplumber_native" for page in cached_pages)
            if all_native or cached_mode == eff_mode:
                ocr_out = DocumentOcrOutput(
                    processing_method=f"{cached_method or 'cached'}+hash_cache",
                    duration_ms=0,
                    ocr_mode=eff_mode,
                    stage_timings_ms={},
                    warnings=list(cached_payload.get("warnings", [])) + ["Reused cached OCR result for identical file hash."],
                    pages=[
                        PageOcrResult(
                            page_number=p["page_number"],
                            width=p["width"],
                            height=p["height"],
                            raw_text=p["raw_text"],
                            mean_confidence=p.get("mean_confidence"),
                            processing_method=p.get("processing_method", "cached"),
                            preprocessing_profile=p.get("preprocessing_profile", "cached"),
                            ocr_mode=p.get("ocr_mode", cached_mode),
                            skew_angle_deg=p.get("skew_angle_deg", 0.0),
                            orientation_corrected_deg=p.get("orientation_corrected_deg", 0),
                            stage_timings_ms={},
                            blocks=[
                                OcrBlock(
                                    text=b["text"], bbox=b["bbox"], confidence=b["confidence"],
                                    layout_bbox=b.get("layout_bbox"),
                                )
                                for b in p.get("blocks", [])
                            ],
                            tables=p.get("tables", []),
                            warnings=p.get("warnings", []),
                        )
                        for p in cached_pages
                    ],
                )
                for p in ocr_out.pages:
                    if p.orientation_corrected_deg and p.page_number <= len(page_paths):
                        rotate_image_file_90(page_paths[p.page_number - 1], p.orientation_corrected_deg)
                ocr_out.duration_ms = round((perf_counter() - cache_started) * 1000)
                ocr_out.stage_timings_ms["hash_cache_ms"] = ocr_out.duration_ms
                break

        if ocr_out is None:
            ocr_out = ocr_engine.process_document(stored_path, ext, page_paths, mode=eff_mode)

        invoice.processing_method = ocr_out.processing_method
        invoice.processing_duration_ms = ocr_out.duration_ms
        invoice.raw_ocr_json = json.dumps(
            {
                "processing_method": ocr_out.processing_method,
                "duration_ms": ocr_out.duration_ms,
                "ocr_mode": ocr_out.ocr_mode,
                "stage_timings_ms": ocr_out.stage_timings_ms,
                "warnings": ocr_out.warnings,
                "pages": [
                    {
                        "page_number": p.page_number,
                        "width": p.width,
                        "height": p.height,
                        "raw_text": p.raw_text,
                        "mean_confidence": p.mean_confidence,
                        "processing_method": p.processing_method,
                        "preprocessing_profile": p.preprocessing_profile,
                        "ocr_mode": p.ocr_mode,
                        "skew_angle_deg": p.skew_angle_deg,
                        "orientation_corrected_deg": p.orientation_corrected_deg,
                        "stage_timings_ms": p.stage_timings_ms,
                        "blocks": [
                            {
                                "text": b.text, "bbox": b.bbox, "confidence": b.confidence,
                                "layout_bbox": b.layout_bbox,
                            }
                            for b in p.blocks
                        ],
                        "tables": p.tables,
                        "warnings": p.warnings,
                    }
                    for p in ocr_out.pages
                ],
            }
        )

        learned_templates = get_active_supplier_templates(db)
        parsed = parse_pharmacy_invoice(ocr_out, extra_templates=learned_templates)
        invoice.invoice_number = parsed.invoice_number
        invoice.invoice_date = parsed.invoice_date
        invoice.po_number = parsed.po_number
        invoice.supplier_name_raw = parsed.supplier_name
        invoice.supplier_gstin_raw = parsed.supplier_gstin
        invoice.supplier_address_raw = parsed.supplier_address
        invoice.payment_details = parsed.payment_details
        invoice.taxable_amount = parsed.taxable_amount
        invoice.cgst_amount = parsed.cgst_amount
        invoice.sgst_amount = parsed.sgst_amount
        invoice.igst_amount = parsed.igst_amount
        invoice.discount_amount = parsed.discount_amount
        invoice.round_off = parsed.round_off
        invoice.grand_total = parsed.grand_total
        invoice.header_evidence_json = json.dumps(parsed.header_evidence)

        for item in parsed.items:
            invoice.items.append(
                InvoiceItem(
                    row_index=item.row_index,
                    product_name=item.product_name,
                    manufacturer=item.manufacturer,
                    hsn_code=item.hsn_code,
                    batch_number=item.batch_number,
                    mfg_date=item.mfg_date,
                    expiry_date=item.expiry_date,
                    expiry_precision=item.expiry_precision,
                    pack_size=item.pack_size,
                    quantity=item.quantity,
                    free_quantity=item.free_quantity,
                    mrp=item.mrp,
                    purchase_rate=item.purchase_rate,
                    discount_percent=item.discount_percent,
                    tax_percent=item.tax_percent,
                    line_amount=item.line_amount,
                    confidence=item.confidence,
                    needs_review=True,
                    raw_row_text=item.raw_row_text,
                    evidence_json=json.dumps(item.evidence),
                )
            )
    else:
        invoice.processing_method = "ingested_pending_ocr"

    db.flush()
    warnings = validate_invoice(db, invoice)
    invoice.validation_warnings_json = json.dumps([w.model_dump() for w in warnings])
    db.add(
        AuditLog(
            invoice_id=invoice.id,
            action=audit_action,
            field_path="status",
            old_value=None,
            new_value=invoice.status,
            actor=actor,
        )
    )
    db.commit()
    db.refresh(invoice)

    if run_ocr and ocr_out is not None:
        raster_pages = {
            page.page_number for page in ocr_out.pages
            if page.processing_method.startswith("paddleocr")
        }
        if recover_uncertain or (eff_mode == "precision" and raster_pages):
            recover_uncertain_fields(
                db, invoice, actor=actor,
                page_numbers=None if recover_uncertain else raster_pages,
            )
            db.refresh(invoice)

    return invoice
