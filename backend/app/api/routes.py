from datetime import date, datetime
from decimal import Decimal
import json
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.database import get_db
from app.models.entities import (
    AuditLog,
    BulkJob,
    InventoryItem,
    InventoryTransaction,
    Invoice,
    InvoiceStatus,
    ProductMaster,
    SecurityEvent,
    Supplier,
    SupplierTemplateModel,
    User,
    UserRole,
)
from app.schemas.invoice import (
    ApproveRequest,
    AuthStatusResponse,
    AuthTokenResponse,
    BulkJobRead,
    DashboardStats,
    HealthResponse,
    InventoryItemRead,
    InvoiceDetail,
    InvoiceDraftUpdate,
    InvoiceSummary,
    LearnTemplateRequest,
    LoginRequest,
    ProductMasterCreate,
    ProductMasterRead,
    ProductMasterUpdate,
    ProductSuggestion,
    RejectRequest,
    RestoreResponse,
    SecurityEventRead,
    SelectiveRecoveryResponse,
    SetupAdminRequest,
    SupplierRead,
    SupplierTemplateRead,
    SupplierTemplateUpdate,
    SystemSafetyStatus,
    UserCreateRequest,
    UserRead,
    UserUpdateRequest,
)
from app.services.auth_service import (
    SESSION_COOKIE_NAME,
    authenticate_and_issue_session,
    bootstrap_admin_account,
    create_session_for_user,
    create_user_account,
    extract_token_from_request,
    get_current_user,
    hash_password,
    needs_initial_setup,
    record_security_event,
    require_roles,
    resolve_user_from_token,
    revoke_session_token,
    validate_password_strength,
)
from app.services.backup_service import (
    BackupError,
    create_sqlite_backup,
    get_active_sqlite_path,
    list_backups,
    restore_sqlite_backup,
)
from app.services.bulk_queue import bulk_queue_manager
from app.services.evaluation import evaluate_ground_truth_dataset
from app.services.export_service import generate_csv_report, generate_excel_report
from app.services.ingestion import (
    IngestionError,
    compute_sha256,
    save_uploaded_file,
    validate_upload,
)
from app.services.inventory_service import ApprovalError, approve_invoice, reject_invoice, save_invoice_draft
from app.services.invoice_pipeline import process_stored_document_into_invoice
from app.services.ocr_engine import ocr_engine
from app.services.ocr_recovery import recover_uncertain_fields
from app.services.product_master_service import suggest_products
from app.services.supplier_memory import (
    SupplierMemoryError,
    learn_template_from_invoice,
    reset_supplier_template,
)
from app.services.validator import classify_expiry

router = APIRouter(prefix="/api")

require_operator_or_admin = require_roles(UserRole.ADMIN, UserRole.OPERATOR)
require_admin_only = require_roles(UserRole.ADMIN)


def _client_ip(request: Request) -> str:
    if settings.trust_proxy_headers:
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            first_ip = forwarded_for.split(",")[0].strip()
            if first_ip:
                return first_ip
        real_ip = request.headers.get("x-real-ip")
        if real_ip and real_ip.strip():
            return real_ip.strip()
    return request.client.host if request.client else "unknown"


def _is_https_request(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    if settings.trust_proxy_headers:
        proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        if proto == "https":
            return True
    return False


def _cookie_security_params(request: Request) -> tuple[str, bool]:
    samesite = settings.cookie_samesite
    secure = settings.cookie_secure
    if secure is None:
        secure = _is_https_request(request) or samesite == "none"
    elif samesite == "none":
        secure = True
    return samesite, secure


def _set_session_cookie(response: Response, request: Request, token: str) -> None:
    samesite, secure = _cookie_security_params(request)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite=samesite,
        secure=secure,
        max_age=settings.session_ttl_minutes * 60,
        path="/",
    )


def _serialize_template(row: SupplierTemplateModel) -> SupplierTemplateRead:
    try:
        overrides = json.loads(row.column_overrides_json or "{}")
        if not isinstance(overrides, dict):
            overrides = {}
    except Exception:
        overrides = {}
    return SupplierTemplateRead(
        id=row.id,
        supplier_id=row.supplier_id,
        supplier_name=row.supplier_name,
        gstin=row.gstin,
        version=row.version,
        is_active=row.is_active,
        date_order=row.date_order,
        default_rate_type=row.default_rate_type,
        tax_inclusive_line_amount=row.tax_inclusive_line_amount,
        column_overrides=overrides,
        notes=row.notes,
        learned_from_invoice_id=row.learned_from_invoice_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)):
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    storage_ok = False
    try:
        settings.ensure_directories()
        probe = settings.upload_dir / ".healthcheck"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        storage_ok = True
    except Exception:
        storage_ok = False

    payload = HealthResponse(
        status="ok" if (db_ok and storage_ok) else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        database_connected=db_ok,
        storage_writable=storage_ok,
        ocr_backend="paddleocr+pdfplumber" if ocr_engine.is_available() else "pdfplumber_only",
        ocr_warmed=ocr_engine._ocr_model is not None,
    )
    if not db_ok or not storage_ok:
        return JSONResponse(status_code=503, content=payload.model_dump())
    return payload


# ------------------------------------------------------------------
# Authentication, Sessions & User Administration (Phase 1)
# ------------------------------------------------------------------


@router.get("/auth/status", response_model=AuthStatusResponse)
def auth_status(request: Request, db: Session = Depends(get_db)) -> AuthStatusResponse:
    setup_req = needs_initial_setup(db)
    token = extract_token_from_request(request)
    user = resolve_user_from_token(db, token)
    return AuthStatusResponse(
        setup_required=setup_req,
        authenticated=user is not None,
        user=UserRead.model_validate(user) if user else None,
    )


@router.post("/auth/setup", response_model=AuthTokenResponse)
def setup_initial_admin(
    payload: SetupAdminRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    try:
        user = bootstrap_admin_account(
            db,
            username=payload.username,
            full_name=payload.full_name,
            password=payload.password,
            client_ip=_client_ip(request),
        )
    except ValueError as exc:
        code = 403 if "already been completed" in str(exc) else 400
        raise HTTPException(status_code=code, detail=str(exc)) from exc

    raw_token, sess = create_session_for_user(db, user, client_ip=_client_ip(request))
    _set_session_cookie(response, request, raw_token)
    return AuthTokenResponse(
        user=UserRead.model_validate(user),
        access_token=raw_token,
        expires_at=sess.expires_at,
    )


@router.post("/auth/login", response_model=AuthTokenResponse)
def login_endpoint(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    user, raw_token, sess = authenticate_and_issue_session(
        db,
        username=payload.username,
        password=payload.password,
        client_ip=_client_ip(request),
    )
    _set_session_cookie(response, request, raw_token)
    return AuthTokenResponse(
        user=UserRead.model_validate(user),
        access_token=raw_token,
        expires_at=sess.expires_at,
    )


@router.post("/auth/logout")
def logout_endpoint(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    token = extract_token_from_request(request)
    revoke_session_token(db, token, client_ip=_client_ip(request))
    samesite, secure = _cookie_security_params(request)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/", samesite=samesite, secure=secure)
    return {"status": "logged_out"}


@router.get("/auth/me", response_model=UserRead)
def get_me(current_user: User = Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(current_user)


@router.get("/users", response_model=list[UserRead])
def list_users(
    _admin: User = Depends(require_admin_only),
    db: Session = Depends(get_db),
) -> list[UserRead]:
    rows = db.scalars(select(User).order_by(User.id.asc())).all()
    return [UserRead.model_validate(r) for r in rows]


@router.post("/users", response_model=UserRead)
def create_user_endpoint(
    payload: UserCreateRequest,
    request: Request,
    admin: User = Depends(require_admin_only),
    db: Session = Depends(get_db),
) -> UserRead:
    try:
        user = create_user_account(
            db,
            username=payload.username,
            full_name=payload.full_name,
            role=payload.role,
            password=payload.password,
            actor=admin,
            client_ip=_client_ip(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return UserRead.model_validate(user)


@router.put("/users/{user_id}", response_model=UserRead)
def update_user_endpoint(
    user_id: int,
    payload: UserUpdateRequest,
    request: Request,
    admin: User = Depends(require_admin_only),
    db: Session = Depends(get_db),
) -> UserRead:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if payload.full_name is not None:
        target.full_name = payload.full_name.strip() or target.full_name
    if payload.role is not None:
        if payload.role not in (UserRole.ADMIN.value, UserRole.OPERATOR.value, UserRole.AUDITOR.value):
            raise HTTPException(status_code=400, detail="Unsupported role.")
        if target.id == admin.id and payload.role != UserRole.ADMIN.value:
            raise HTTPException(status_code=400, detail="Administrators cannot demote their own account.")
        target.role = payload.role
    if payload.is_active is not None:
        if target.id == admin.id and not payload.is_active:
            raise HTTPException(status_code=400, detail="Administrators cannot deactivate their own account.")
        target.is_active = payload.is_active
    if payload.password is not None:
        try:
            validate_password_strength(payload.password)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        target.password_hash = hash_password(payload.password)

    record_security_event(
        db,
        "UPDATE_USER",
        username=admin.username,
        role=admin.role,
        client_ip=_client_ip(request),
        detail=f"Updated account '{target.username}' (role={target.role}, active={target.is_active})",
    )
    db.commit()
    db.refresh(target)
    return UserRead.model_validate(target)


@router.get("/security/events", response_model=list[SecurityEventRead])
def list_security_events(
    limit: int = Query(default=100, ge=1, le=500),
    _admin: User = Depends(require_admin_only),
    db: Session = Depends(get_db),
) -> list[SecurityEventRead]:
    rows = db.scalars(select(SecurityEvent).order_by(SecurityEvent.id.desc()).limit(limit)).all()
    return [SecurityEventRead.model_validate(r) for r in rows]


# ------------------------------------------------------------------
# Core Pharmacy Dashboard & Invoice Operations (Protected by RBAC)
# ------------------------------------------------------------------


@router.get("/dashboard/stats", response_model=DashboardStats)
def get_dashboard_stats(
    expiry_days: int = Query(default=90, ge=1, le=365),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardStats:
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

    inv_rows = db.scalars(select(InventoryItem)).all()
    today = date.today()
    expiry_alerts = 0
    breakdown = {"expired": 0, "within_30": 0, "within_60": 0, "within_90": 0}
    for row in inv_rows:
        _, days_left, tier = classify_expiry(row.expiry_date, row.expiry_precision, today=today)
        if days_left is None:
            continue
        if days_left <= expiry_days:
            expiry_alerts += 1
        if tier == "EXPIRED":
            breakdown["expired"] += 1
        elif days_left <= 30:
            breakdown["within_30"] += 1
        elif days_left <= 60:
            breakdown["within_60"] += 1
        elif days_left <= 90:
            breakdown["within_90"] += 1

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
        expiry_days=expiry_days,
        expiry_breakdown=breakdown,
        recent_invoices=[InvoiceSummary.model_validate(inv) for inv in recent_invoices],
        status_breakdown=status_breakdown,
        monthly_spend=monthly_spend,
    )


@router.post("/invoices/upload", response_model=InvoiceDetail)
async def upload_invoice(
    file: UploadFile = File(...),
    run_ocr: bool = Query(default=True),
    recover_uncertain: bool = Query(default=False),
    ocr_mode: str = Query(default="adaptive", pattern="^(rapid|adaptive|precision)$"),
    current_user: User = Depends(require_operator_or_admin),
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

    try:
        invoice = process_stored_document_into_invoice(
            db,
            stored_path=stored_path,
            clean_name=clean_name,
            file_hash=file_hash,
            ext=ext,
            mime_type=mime_type,
            run_ocr=run_ocr,
            recover_uncertain=recover_uncertain,
            ocr_mode=ocr_mode,
            actor=current_user.username,
            audit_action="UPLOAD_INVOICE",
        )
    except IngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return get_invoice_detail(invoice.id, current_user, db)


@router.post("/invoices/bulk-upload", response_model=BulkJobRead)
async def bulk_upload_invoices(
    files: list[UploadFile] = File(...),
    ocr_mode: str = Query(default="adaptive", pattern="^(rapid|adaptive|precision)$"),
    current_user: User = Depends(require_operator_or_admin),
    db: Session = Depends(get_db),
) -> BulkJobRead:
    if not files:
        raise HTTPException(status_code=400, detail="At least one invoice file must be provided.")
    payload: list[tuple[str, bytes, str | None]] = []
    for f in files:
        content = await f.read()
        payload.append((f.filename or "invoice", content, f.content_type))

    job = bulk_queue_manager.enqueue_files(db, payload, actor=current_user.username, ocr_mode=ocr_mode)
    return BulkJobRead.model_validate(job)


@router.get("/bulk-jobs", response_model=list[BulkJobRead])
def list_bulk_jobs(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BulkJobRead]:
    jobs = db.scalars(
        select(BulkJob).options(selectinload(BulkJob.items)).order_by(BulkJob.created_at.desc()).limit(25)
    ).all()
    return [BulkJobRead.model_validate(j) for j in jobs]


@router.get("/bulk-jobs/{job_id}", response_model=BulkJobRead)
def get_bulk_job(
    job_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BulkJobRead:
    job = db.scalar(select(BulkJob).options(selectinload(BulkJob.items)).where(BulkJob.id == job_id))
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk processing job not found.")
    return BulkJobRead.model_validate(job)


@router.post("/bulk-jobs/{job_id}/cancel", response_model=BulkJobRead)
def cancel_bulk_job(
    job_id: int,
    _user: User = Depends(require_operator_or_admin),
    db: Session = Depends(get_db),
) -> BulkJobRead:
    job = bulk_queue_manager.cancel_job(db, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk processing job not found.")
    return BulkJobRead.model_validate(job)


@router.post("/bulk-jobs/{job_id}/retry-failed", response_model=BulkJobRead)
def retry_bulk_job(
    job_id: int,
    _user: User = Depends(require_operator_or_admin),
    db: Session = Depends(get_db),
) -> BulkJobRead:
    job = bulk_queue_manager.retry_failed_items(db, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk processing job not found.")
    return BulkJobRead.model_validate(job)


@router.get("/invoices", response_model=list[InvoiceSummary])
def list_invoices(
    status: str | None = None,
    search: str | None = None,
    supplier_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    _user: User = Depends(get_current_user),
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
def get_invoice_detail(
    invoice_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceDetail:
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
def get_invoice_page_image(
    invoice_id: int,
    page_num: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if page_num < 1:
        raise HTTPException(status_code=400, detail="Page number must be >= 1.")
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    page_path = Path(settings.processed_dir) / str(invoice_id) / f"page_{page_num}.png"
    if not page_path.exists():
        raise HTTPException(status_code=404, detail=f"Page {page_num} preview not found.")
    return FileResponse(page_path, media_type="image/png")


@router.post("/invoices/{invoice_id}/recover", response_model=SelectiveRecoveryResponse)
def recover_invoice_fields_endpoint(
    invoice_id: int,
    conf_threshold: float = Query(default=0.85, ge=0.1, le=0.99),
    current_user: User = Depends(require_operator_or_admin),
    db: Session = Depends(get_db),
) -> SelectiveRecoveryResponse:
    invoice = db.scalar(select(Invoice).options(selectinload(Invoice.items)).where(Invoice.id == invoice_id))
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return recover_uncertain_fields(db, invoice, actor=current_user.username, conf_threshold=conf_threshold)


@router.put("/invoices/{invoice_id}/draft", response_model=InvoiceDetail)
def update_invoice_draft(
    invoice_id: int,
    payload: InvoiceDraftUpdate,
    current_user: User = Depends(require_operator_or_admin),
    db: Session = Depends(get_db),
) -> InvoiceDetail:
    invoice = db.scalar(select(Invoice).options(selectinload(Invoice.items)).where(Invoice.id == invoice_id))
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    payload.actor = current_user.username
    try:
        save_invoice_draft(db, invoice, payload)
    except ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return get_invoice_detail(invoice_id, current_user, db)


@router.post("/invoices/{invoice_id}/approve", response_model=InvoiceDetail)
def approve_invoice_endpoint(
    invoice_id: int,
    payload: ApproveRequest | None = None,
    current_user: User = Depends(require_operator_or_admin),
    db: Session = Depends(get_db),
) -> InvoiceDetail:
    invoice = db.scalar(select(Invoice).options(selectinload(Invoice.items)).where(Invoice.id == invoice_id))
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    try:
        approve_invoice(
            db,
            invoice,
            actor=current_user.username,
            learn_template=payload.learn_template if payload else False,
            column_overrides=payload.column_overrides if payload else None,
        )
    except (ApprovalError, SupplierMemoryError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_invoice_detail(invoice_id, current_user, db)


@router.post("/invoices/{invoice_id}/reject", response_model=InvoiceDetail)
def reject_invoice_endpoint(
    invoice_id: int,
    payload: RejectRequest,
    current_user: User = Depends(require_operator_or_admin),
    db: Session = Depends(get_db),
) -> InvoiceDetail:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    try:
        reject_invoice(db, invoice, reason=payload.reason, actor=current_user.username)
    except ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return get_invoice_detail(invoice_id, current_user, db)


@router.post("/invoices/{invoice_id}/learn-template", response_model=SupplierTemplateRead)
def learn_supplier_template_endpoint(
    invoice_id: int,
    payload: LearnTemplateRequest | None = None,
    current_user: User = Depends(require_operator_or_admin),
    db: Session = Depends(get_db),
) -> SupplierTemplateRead:
    invoice = db.scalar(select(Invoice).options(selectinload(Invoice.items)).where(Invoice.id == invoice_id))
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    req = payload or LearnTemplateRequest()
    try:
        tpl = learn_template_from_invoice(
            db,
            invoice,
            actor=current_user.username,
            explicit_overrides=req.column_overrides,
            date_order=req.date_order,
            default_rate_type=req.default_rate_type,
            tax_inclusive_line_amount=req.tax_inclusive_line_amount,
            notes=req.notes,
        )
    except SupplierMemoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _serialize_template(tpl)


@router.get("/supplier-templates", response_model=list[SupplierTemplateRead])
def list_supplier_templates(
    active_only: bool = Query(default=False),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SupplierTemplateRead]:
    stmt = select(SupplierTemplateModel).order_by(
        SupplierTemplateModel.supplier_name.asc(), SupplierTemplateModel.version.desc()
    )
    if active_only:
        stmt = stmt.where(SupplierTemplateModel.is_active.is_(True))
    rows = db.scalars(stmt).all()
    return [_serialize_template(r) for r in rows]


@router.put("/supplier-templates/{template_id}", response_model=SupplierTemplateRead)
def update_supplier_template(
    template_id: int,
    payload: SupplierTemplateUpdate,
    _admin: User = Depends(require_admin_only),
    db: Session = Depends(get_db),
) -> SupplierTemplateRead:
    tpl = db.get(SupplierTemplateModel, template_id)
    if tpl is None:
        raise HTTPException(status_code=404, detail="Supplier template not found.")
    if payload.date_order is not None:
        tpl.date_order = payload.date_order.upper()
    if payload.default_rate_type is not None:
        tpl.default_rate_type = payload.default_rate_type.upper()
    if payload.tax_inclusive_line_amount is not None:
        tpl.tax_inclusive_line_amount = payload.tax_inclusive_line_amount
    if payload.column_overrides is not None:
        cleaned = {str(k).strip().lower(): str(v).strip() for k, v in payload.column_overrides.items() if str(k).strip() and str(v).strip()}
        tpl.column_overrides_json = json.dumps(cleaned, sort_keys=True)
    if payload.notes is not None:
        tpl.notes = payload.notes
    if payload.is_active is not None:
        tpl.is_active = payload.is_active
    db.commit()
    db.refresh(tpl)
    return _serialize_template(tpl)


@router.post("/supplier-templates/{template_id}/reset", response_model=SupplierTemplateRead)
def reset_supplier_template_endpoint(
    template_id: int,
    _admin: User = Depends(require_admin_only),
    db: Session = Depends(get_db),
) -> SupplierTemplateRead:
    try:
        tpl = reset_supplier_template(db, template_id)
    except SupplierMemoryError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _serialize_template(tpl)


@router.delete("/supplier-templates/{template_id}")
def delete_supplier_template(
    template_id: int,
    _admin: User = Depends(require_admin_only),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    tpl = db.get(SupplierTemplateModel, template_id)
    if tpl is None:
        raise HTTPException(status_code=404, detail="Supplier template not found.")
    db.delete(tpl)
    db.commit()
    return {"status": "deleted"}


@router.get("/inventory", response_model=list[InventoryItemRead])
def list_inventory(
    search: str | None = None,
    expiry_status: str | None = None,
    expiry_days: int = Query(default=90, ge=1, le=365),
    _user: User = Depends(get_current_user),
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
    today = date.today()

    limit_days: int | None = None
    if expiry_status == "expiring_30":
        limit_days = 30
    elif expiry_status == "expiring_60":
        limit_days = 60
    elif expiry_status == "expiring_90":
        limit_days = 90
    elif expiry_status == "expiring_soon":
        limit_days = expiry_days

    out: list[InventoryItemRead] = []
    for r in rows:
        _, days_left, tier = classify_expiry(r.expiry_date, r.expiry_precision, today=today)
        if expiry_status == "expired":
            if days_left is None or days_left >= 0:
                continue
        elif limit_days is not None:
            if days_left is None or days_left > limit_days:
                continue

        item_read = InventoryItemRead.model_validate(r)
        item_read.days_until_expiry = days_left
        item_read.expiry_alert_tier = tier
        out.append(item_read)
    return out


@router.get("/products/suggest", response_model=list[ProductSuggestion])
def suggest_product_master_endpoint(
    q: str = Query(default="", min_length=1),
    pack_size: str | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=20),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProductSuggestion]:
    return suggest_products(db, query=q, pack_size=pack_size, limit=limit)


@router.get("/products", response_model=list[ProductMasterRead])
def list_products(
    search: str | None = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProductMasterRead]:
    stmt = select(ProductMaster).order_by(ProductMaster.canonical_name.asc())
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                ProductMaster.canonical_name.ilike(like),
                ProductMaster.manufacturer.ilike(like),
                ProductMaster.hsn_code.ilike(like),
                ProductMaster.strength.ilike(like),
            )
        )
    rows = db.scalars(stmt).all()
    return [ProductMasterRead.model_validate(r) for r in rows]


@router.post("/products", response_model=ProductMasterRead)
def create_product(
    payload: ProductMasterCreate,
    _user: User = Depends(require_operator_or_admin),
    db: Session = Depends(get_db),
) -> ProductMasterRead:
    prod = ProductMaster(
        canonical_name=payload.canonical_name.strip(),
        manufacturer=payload.manufacturer.strip() if payload.manufacturer else None,
        hsn_code=payload.hsn_code.strip() if payload.hsn_code else None,
        default_pack_size=(payload.default_pack_size or "").strip(),
        strength=payload.strength.strip() if payload.strength else None,
        dosage_form=payload.dosage_form.strip() if payload.dosage_form else None,
        default_gst_percent=payload.default_gst_percent,
        notes=payload.notes,
    )
    db.add(prod)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Product with this exact name and pack size already exists.") from exc
    db.refresh(prod)
    return ProductMasterRead.model_validate(prod)


@router.put("/products/{product_id}", response_model=ProductMasterRead)
def update_product(
    product_id: int,
    payload: ProductMasterUpdate,
    _user: User = Depends(require_operator_or_admin),
    db: Session = Depends(get_db),
) -> ProductMasterRead:
    prod = db.get(ProductMaster, product_id)
    if prod is None:
        raise HTTPException(status_code=404, detail="Product master entry not found.")
    for field in (
        "canonical_name",
        "manufacturer",
        "hsn_code",
        "default_pack_size",
        "strength",
        "dosage_form",
        "default_gst_percent",
        "notes",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(prod, field, val.strip() if isinstance(val, str) else val)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Duplicate product name + pack size.") from exc
    db.refresh(prod)
    return ProductMasterRead.model_validate(prod)


@router.delete("/products/{product_id}")
def delete_product(
    product_id: int,
    _admin: User = Depends(require_admin_only),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    prod = db.get(ProductMaster, product_id)
    if prod is None:
        raise HTTPException(status_code=404, detail="Product master entry not found.")
    db.delete(prod)
    db.commit()
    return {"status": "deleted"}


@router.get("/suppliers", response_model=list[SupplierRead])
def list_suppliers(
    search: str | None = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SupplierRead]:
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
    _user: User = Depends(get_current_user),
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
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = generate_csv_report(db, status=status, search=search, date_from=date_from, date_to=date_to)
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="pharma_ocr_report.csv"'},
    )


@router.get("/system/safety-status", response_model=SystemSafetyStatus)
def get_safety_status(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SystemSafetyStatus:
    try:
        db_path = get_active_sqlite_path()
        db_size = db_path.stat().st_size if db_path.exists() else 0
        db_path_str = str(db_path)
    except BackupError:
        db_size = 0
        db_path_str = settings.database_url

    wal_mode = False
    if db.bind is not None and db.bind.dialect.name == "sqlite":
        wal_row = db.execute(text("PRAGMA journal_mode;")).fetchone()
        wal_mode = bool(wal_row and str(wal_row[0]).lower() == "wal")
    audit_count = db.scalar(select(func.count(AuditLog.id))) or 0
    backups = list_backups()

    return SystemSafetyStatus(
        database_path=db_path_str,
        database_size_bytes=db_size,
        wal_mode=wal_mode,
        backup_count=len(backups),
        latest_backup_filename=backups[0].name if backups else None,
        audit_log_count=int(audit_count),
        local_only_enforced=True,
        cors_origins=list(settings.cors_origins),
        security_checklist=[
            "Role-Based Access Control enforced server-side (ADMIN, OPERATOR, AUDITOR)",
            "PBKDF2-HMAC-SHA256 password hashing, login rate limiting & expiring HttpOnly sessions",
            "100% local CPU PaddleOCR & pdfplumber inference (zero external uploads)",
            "Mandatory human verification: serialized transactional approvals & Decimal reconciliation",
            "SQLite WAL persistence with ADMIN-only integrity-checked snapshot backup & restore",
        ],
    )


@router.get("/system/backup")
def download_sqlite_backup(
    request: Request,
    admin: User = Depends(require_admin_only),
    db: Session = Depends(get_db),
):
    try:
        data, filename = create_sqlite_backup(save_copy=True)
    except BackupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_security_event(
        db,
        "BACKUP_DB",
        username=admin.username,
        role=admin.role,
        client_ip=_client_ip(request),
        detail=f"Created backup {filename} ({len(data)} bytes)",
    )
    db.commit()
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/system/restore", response_model=RestoreResponse)
async def restore_sqlite_backup_endpoint(
    request: Request,
    file: UploadFile = File(...),
    admin: User = Depends(require_admin_only),
    db: Session = Depends(get_db),
) -> RestoreResponse:
    content = await file.read()
    try:
        result = restore_sqlite_backup(content)
    except BackupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_security_event(
        db,
        "RESTORE_DB",
        username=admin.username,
        role=admin.role,
        client_ip=_client_ip(request),
        detail=f"Restored DB snapshot (pre-restore: {result.get('pre_restore_backup')})",
    )
    db.commit()
    return RestoreResponse(**result)


@router.get("/evaluation/real-world")
def get_real_world_evaluation(
    _user: User = Depends(get_current_user),
):
    """Run/report local held-out real-world evaluation if external dataset exists (never fabricates metrics)."""
    return evaluate_ground_truth_dataset()


@router.get("/benchmark")
def get_benchmark_results(_user: User = Depends(get_current_user)):
    """Return actual measured parser/OCR benchmark metrics (never fabricated)."""
    bench_path = Path(__file__).resolve().parents[2] / "tests" / "artifacts" / "parser_benchmark.json"
    if not bench_path.exists():
        return {"status": "not_run", "message": "Run backend/tests/benchmark_parser.py to generate measured metrics."}
    report = json.loads(bench_path.read_text(encoding="utf-8"))
    pilot_path = bench_path.with_name("pilot_benchmark.json")
    if pilot_path.is_file():
        report["pilot_performance"] = json.loads(pilot_path.read_text(encoding="utf-8"))
    return report
