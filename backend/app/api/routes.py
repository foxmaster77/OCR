from datetime import date, datetime
from decimal import Decimal
import json
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.database import get_db
from app.models.entities import (
    AuditLog,
    InventoryItem,
    InventoryTransaction,
    Invoice,
    InvoiceItem,
    InvoiceStatus,
    Supplier,
)
from app.schemas.invoice import (
    ApproveRequest,
    DashboardStats,
    HealthResponse,
    InventoryItemRead,
    InvoiceDetail,
    InvoiceDraftUpdate,
    InvoiceSummary,
    RejectRequest,
    SupplierRead,
)
from app.services.export_service import generate_csv_report, generate_excel_report
from app.services.ingestion import (
    IngestionError,
    compute_sha256,
    render_document_pages,
    save_uploaded_file,
    validate_upload,
)
from app.services.inventory_service import ApprovalError, approve_invoice, reject_invoice, save_invoice_draft
from app.services.invoice_parser import parse_pharmacy_invoice
from app.services.ocr_engine import DocumentOcrOutput, OcrBlock, PageOcrResult, ocr_engine
from app.services.validator import validate_invoice

router = APIRouter(prefix="/api")


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        database_connected=db_ok,
        ocr_backend="paddleocr+pdfplumber" if ocr_engine.is_available() else "pdfplumber_only",
        ocr_warmed=ocr_engine._ocr_model is not None,
    )


@router.get("/dashboard/stats", response_model=DashboardStats)
def get_dashboard_stats(db: Session = Depends(get_db)) -> DashboardStats:
    invoices_processed = db.scalar(select(func.count(Invoice.id))) or 0
    inventory_records = db.scalar(select(func.count(InventoryItem.id))) or 0
    pending_review = (
        db.scalar(
            select(func.count(Invoice.id)).where(
                Invoice.status.in_([InvoiceStatus.NEEDS_REVIEW.value, InvoiceStatus.DRAFT.value])
            )
        )
        or 0
    )

    # Count inventory rows with expiry string present that looks expired or within current year/next quarter
    inv_rows = db.scalars(select(InventoryItem)).all()
    today = date.today()
    expiry_alerts = 0
    for row in inv_rows:
        if not row.expiry_date:
            continue
        exp_str = row.expiry_date.strip()
        try:
            if len(exp_str) == 7 and "/" in exp_str:
                mm, yyyy = exp_str.split("/")
                exp_dt = date(int(yyyy), int(mm), 28)
            elif len(exp_str) == 10 and "-" in exp_str:
                exp_dt = datetime.strptime(exp_str, "%Y-%m-%d").date()
            else:
                continue
            if (exp_dt - today).days <= 90:
                expiry_alerts += 1
        except ValueError:
            continue

    recent_invoices = db.scalars(select(Invoice).order_by(Invoice.created_at.desc()).limit(6)).all()

    breakdown_rows = db.execute(select(Invoice.status, func.count(Invoice.id)).group_by(Invoice.status)).all()
    status_breakdown = {status: count for status, count in breakdown_rows}

    approved_invoices = db.scalars(
        select(Invoice).where(Invoice.status == InvoiceStatus.APPROVED.value).order_by(Invoice.created_at.asc())
    ).all()
    monthly_map: dict[str, Decimal] = {}
    for inv in approved_invoices:
        dt = inv.invoice_date or inv.created_at.date()
        key = dt.strftime("%Y-%m")
        monthly_map[key] = monthly_map.get(key, Decimal("0.00")) + Decimal(inv.grand_total or 0)
    monthly_spend = [{"month": k, "amount": float(v)} for k, v in sorted(monthly_map.items())]

    return DashboardStats(
        invoices_processed=invoices_processed,
        inventory_records=inventory_records,
        pending_review=pending_review,
        expiry_alerts=expiry_alerts,
        recent_invoices=[InvoiceSummary.model_validate(inv) for inv in recent_invoices],
        status_breakdown=status_breakdown,
        monthly_spend=monthly_spend,
    )


@router.post("/invoices/upload", response_model=InvoiceDetail)
async def upload_invoice(
    file: UploadFile = File(...),
    run_ocr: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> InvoiceDetail:
    content = await file.read()
    try:
        ext, mime_type = validate_upload(file.filename or "", content, file.content_type)
    except IngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    clean_name = Path(file.filename or "invoice").name
    file_hash = compute_sha256(content)
    stored_path = save_uploaded_file(clean_name, content, ext)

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
    except IngestionError as exc:
        db.rollback()
        stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    invoice.page_count = len(page_paths)

    if run_ocr:
        cached_prev = db.scalar(
            select(Invoice)
            .where(Invoice.file_hash == file_hash, Invoice.raw_ocr_json.is_not(None))
            .order_by(Invoice.id.desc())
        )
        if cached_prev is not None and cached_prev.raw_ocr_json:
            cached_payload = json.loads(cached_prev.raw_ocr_json)
            ocr_out = DocumentOcrOutput(
                processing_method=f"{cached_payload.get('processing_method', 'cached')}+hash_cache",
                duration_ms=1,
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
                        skew_angle_deg=p.get("skew_angle_deg", 0.0),
                        orientation_corrected_deg=p.get("orientation_corrected_deg", 0),
                        blocks=[
                            OcrBlock(text=b["text"], bbox=b["bbox"], confidence=b["confidence"])
                            for b in p.get("blocks", [])
                        ],
                        tables=p.get("tables", []),
                        warnings=p.get("warnings", []),
                    )
                    for p in cached_payload.get("pages", [])
                ],
            )
            # Sync orientation if cached OCR rotated preview pages
            from app.services.preprocessor import rotate_image_file_90

            for p in ocr_out.pages:
                if p.orientation_corrected_deg and p.page_number <= len(page_paths):
                    rotate_image_file_90(page_paths[p.page_number - 1], p.orientation_corrected_deg)
        else:
            ocr_out = ocr_engine.process_document(stored_path, ext, page_paths)

        invoice.processing_method = ocr_out.processing_method
        invoice.processing_duration_ms = ocr_out.duration_ms
        invoice.raw_ocr_json = json.dumps(
            {
                "processing_method": ocr_out.processing_method,
                "duration_ms": ocr_out.duration_ms,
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
                        "skew_angle_deg": p.skew_angle_deg,
                        "orientation_corrected_deg": p.orientation_corrected_deg,
                        "blocks": [
                            {"text": b.text, "bbox": b.bbox, "confidence": b.confidence}
                            for b in p.blocks
                        ],
                        "tables": p.tables,
                        "warnings": p.warnings,
                    }
                    for p in ocr_out.pages
                ],
            }
        )

        parsed = parse_pharmacy_invoice(ocr_out)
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
            action="UPLOAD_INVOICE",
            field_path="status",
            old_value=None,
            new_value=invoice.status,
            actor="department_staff",
        )
    )
    db.commit()
    return get_invoice_detail(invoice.id, db)


@router.get("/invoices", response_model=list[InvoiceSummary])
def list_invoices(
    status: str | None = None,
    search: str | None = None,
    supplier_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
) -> list[InvoiceSummary]:
    stmt = select(Invoice).order_by(Invoice.created_at.desc())
    if status:
        stmt = stmt.where(Invoice.status == status)
    if supplier_id is not None:
        stmt = stmt.where(Invoice.supplier_id == supplier_id)
    if date_from is not None:
        stmt = stmt.where(Invoice.invoice_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Invoice.invoice_date <= date_to)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Invoice.invoice_number.ilike(like),
                Invoice.supplier_name_raw.ilike(like),
                Invoice.original_filename.ilike(like),
            )
        )
    rows = db.scalars(stmt).all()
    return [InvoiceSummary.model_validate(r) for r in rows]


@router.get("/invoices/{invoice_id}", response_model=InvoiceDetail)
def get_invoice_detail(invoice_id: int, db: Session = Depends(get_db)) -> InvoiceDetail:
    invoice = db.scalar(
        select(Invoice)
        .options(selectinload(Invoice.items), selectinload(Invoice.audit_logs))
        .where(Invoice.id == invoice_id)
    )
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    tx_count = db.scalar(select(func.count(InventoryTransaction.id)).where(InventoryTransaction.invoice_id == invoice_id)) or 0
    detail = InvoiceDetail.model_validate(invoice)
    detail.transactions_count = tx_count
    return detail


@router.get("/invoices/{invoice_id}/pages/{page_num}")
def get_invoice_page_image(invoice_id: int, page_num: int, db: Session = Depends(get_db)):
    if page_num < 1:
        raise HTTPException(status_code=400, detail="Page number must be >= 1.")
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    page_path = Path(settings.processed_dir) / str(invoice_id) / f"page_{page_num}.png"
    if not page_path.exists():
        raise HTTPException(status_code=404, detail=f"Page {page_num} preview not found.")
    return FileResponse(page_path, media_type="image/png")


@router.put("/invoices/{invoice_id}/draft", response_model=InvoiceDetail)
def update_invoice_draft(
    invoice_id: int,
    payload: InvoiceDraftUpdate,
    db: Session = Depends(get_db),
) -> InvoiceDetail:
    invoice = db.scalar(select(Invoice).options(selectinload(Invoice.items)).where(Invoice.id == invoice_id))
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    try:
        save_invoice_draft(db, invoice, payload)
    except ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return get_invoice_detail(invoice_id, db)


@router.post("/invoices/{invoice_id}/approve", response_model=InvoiceDetail)
def approve_invoice_endpoint(
    invoice_id: int,
    payload: ApproveRequest | None = None,
    db: Session = Depends(get_db),
) -> InvoiceDetail:
    invoice = db.scalar(select(Invoice).options(selectinload(Invoice.items)).where(Invoice.id == invoice_id))
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    try:
        approve_invoice(db, invoice, actor=payload.actor if payload else "department_staff")
    except ApprovalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_invoice_detail(invoice_id, db)


@router.post("/invoices/{invoice_id}/reject", response_model=InvoiceDetail)
def reject_invoice_endpoint(
    invoice_id: int,
    payload: RejectRequest,
    db: Session = Depends(get_db),
) -> InvoiceDetail:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    try:
        reject_invoice(db, invoice, reason=payload.reason, actor=payload.actor)
    except ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return get_invoice_detail(invoice_id, db)


@router.get("/inventory", response_model=list[InventoryItemRead])
def list_inventory(
    search: str | None = None,
    expiry_status: str | None = None,
    db: Session = Depends(get_db),
) -> list[InventoryItemRead]:
    stmt = select(InventoryItem).order_by(InventoryItem.product_name.asc())
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                InventoryItem.product_name.ilike(like),
                InventoryItem.batch_number.ilike(like),
                InventoryItem.manufacturer.ilike(like),
                InventoryItem.hsn_code.ilike(like),
            )
        )
    rows = db.scalars(stmt).all()
    if expiry_status in ("expired", "expiring_soon"):
        today = date.today()
        filtered: list[InventoryItem] = []
        for r in rows:
            if not r.expiry_date:
                continue
            exp_str = r.expiry_date.strip()
            try:
                if len(exp_str) == 7 and "/" in exp_str:
                    mm, yyyy = exp_str.split("/")
                    exp_dt = date(int(yyyy), int(mm), 28)
                elif len(exp_str) == 10 and "-" in exp_str:
                    exp_dt = datetime.strptime(exp_str, "%Y-%m-%d").date()
                else:
                    continue
                days_left = (exp_dt - today).days
                if expiry_status == "expired" and days_left < 0:
                    filtered.append(r)
                elif expiry_status == "expiring_soon" and days_left <= 90:
                    filtered.append(r)
            except ValueError:
                continue
        rows = filtered
    return [InventoryItemRead.model_validate(r) for r in rows]


@router.get("/suppliers", response_model=list[SupplierRead])
def list_suppliers(search: str | None = None, db: Session = Depends(get_db)) -> list[SupplierRead]:
    stmt = select(Supplier).order_by(Supplier.name.asc())
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(Supplier.name.ilike(like), Supplier.gstin.ilike(like)))
    suppliers = db.scalars(stmt).all()
    out: list[SupplierRead] = []
    for sup in suppliers:
        inv_count = (
            db.scalar(select(func.count(Invoice.id)).where(Invoice.supplier_id == sup.id)) or 0
        )
        total_spend = (
            db.scalar(
                select(func.coalesce(func.sum(Invoice.grand_total), 0)).where(
                    Invoice.supplier_id == sup.id,
                    Invoice.status == InvoiceStatus.APPROVED.value,
                )
            )
            or Decimal("0.00")
        )
        out.append(
            SupplierRead(
                id=sup.id,
                name=sup.name,
                gstin=sup.gstin,
                address=sup.address,
                phone=sup.phone,
                invoice_count=inv_count,
                total_spend=Decimal(total_spend),
            )
        )
    return out


@router.get("/reports/export/excel")
def export_excel(
    status: str | None = None,
    search: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
):
    data = generate_excel_report(db, status=status, search=search, date_from=date_from, date_to=date_to)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="pharma_ocr_report.xlsx"'},
    )


@router.get("/reports/export/csv")
def export_csv(
    status: str | None = None,
    search: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
):
    data = generate_csv_report(db, status=status, search=search, date_from=date_from, date_to=date_to)
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="pharma_ocr_report.csv"'},
    )


@router.get("/benchmark")
def get_benchmark_results():
    """Return actual measured parser/OCR benchmark metrics (never fabricated)."""
    bench_path = Path(__file__).resolve().parents[2] / "tests" / "artifacts" / "parser_benchmark.json"
    if not bench_path.exists():
        return {"status": "not_run", "message": "Run backend/tests/benchmark_parser.py to generate measured metrics."}
    return json.loads(bench_path.read_text(encoding="utf-8"))
