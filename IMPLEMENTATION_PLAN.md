# PHARMA OCR — Implementation Plan

## 1. Objective & Scope
Convert pharmacy purchase invoices (PDF, JPG, JPEG, PNG, scanned documents) into verified digital records using local CPU-compatible OCR inference, deterministic pharmacy domain parsing, human-in-the-loop verification, transactional inventory updates, and Excel/CSV reporting.

---

## 2. Verified Environment & Dependencies
- **OS:** Windows (64-bit, AMD64)
- **Python:** 3.12.7 (isolated in `.venv`)
- **Node.js / npm:** v25.6.1 / 11.9.0
- **Git:** 2.53.0.windows.1
- **Backend & OCR Stack (CPU-compatible):**
  - `paddlepaddle==3.3.1` (CPU runtime)
  - `paddleocr[doc-parser]==3.8.0` (PaddleOCR + PP-StructureV3)
  - `pdfplumber` (native PDF text and table extraction)
  - `pypdfium2` (zero-external-binary PDF-to-image rendering)
  - `opencv-contrib-python` (deskewing, denoising, CLAHE contrast enhancement)
  - `fastapi`, `uvicorn[standard]`, `python-multipart`
  - `sqlalchemy`, `pydantic-settings` (SQLite persistence + `Decimal` math)
  - `openpyxl` (Excel report generation)
  - `pytest`, `httpx`, `reportlab` (testing & synthetic invoice generation)
- **Frontend Stack:**
  - React + Vite + TypeScript
  - Tailwind CSS
  - Lucide Icons, Recharts, Framer Motion

---

## 3. Modular Architecture (10 Core Modules)
1. **Document Ingestion (`backend/app/services/ingestion.py`)**
   - Validate file type (`pdf`, `jpg`, `jpeg`, `png`), file size, magic bytes, and compute SHA-256 hash for duplicate file detection.
   - Store uploaded originals locally under `backend/data/uploads/` and render page preview PNGs under `backend/data/processed/{invoice_id}/`.
2. **PDF Text Extraction (`backend/app/services/pdf_extractor.py`)**
   - Extract embedded selectable text, word bounding boxes, and table structures via `pdfplumber`.
   - Score text density/quality to decide whether a PDF page is reliably native or needs image rendering + PaddleOCR.
3. **Image Preprocessing (`backend/app/services/preprocessor.py`)**
   - OpenCV orientation/deskew detection, bilateral/median denoising, adaptive contrast enhancement (CLAHE), and aspect-ratio-preserving scaling while recording transformation metadata so bounding boxes map back to source preview coordinates.
4. **OCR Inference (`backend/app/services/ocr_engine.py`)**
   - Lazy-loaded, cached `PaddleOCR` (and optional `PPStructureV3` fallback-safe) inference.
   - Retry with alternative preprocessing when mean confidence is poor.
   - Return page number, recognized text, bounding boxes, model confidence, processing method, duration, and warnings.
5. **Table Reconstruction (`backend/app/services/table_reconstructor.py`)**
   - Combine PP-StructureV3 table HTML/cells (when available) or positional Y/X row-column clustering from OCR bounding boxes and `pdfplumber` tables into normalized row grids with reading order preserved.
6. **Pharmacy Invoice Parser (`backend/app/services/invoice_parser.py`)**
   - Extract header fields (invoice number, date, supplier name, GSTIN, address, PO number), line items (product name, manufacturer, HSN, batch, mfg date, expiry date, pack size, qty, free qty, MRP, rate, discount, tax %, net amount), and financial totals (taxable amount, CGST, SGST, IGST, discount, round-off, grand total).
   - Preserve raw OCR evidence alongside normalized `Decimal` / date values; leave missing fields `null`.
7. **Data Validation (`backend/app/services/validator.py`)**
   - Missing mandatory fields, duplicate detection (SHA-256 + supplier/invoice number), invalid/expired dates, expiry precision (`MM/YYYY` vs `DD/MM/YYYY`), `Decimal` line/subtotal/tax/grand-total reconciliation.
8. **Manual Verification Interface (`frontend/src/pages/ReviewWorkspace.tsx`)**
   - Split-screen workspace: original page viewer with zoom, page switcher, and bounding box overlay on left; editable metadata and line-item grid with uncertainty flags and explicit approval/rejection on right.
9. **Approved Inventory Records (`backend/app/services/inventory_service.py`)**
   - Explicit, idempotent, transactional approval (`DRAFT` / `NEEDS_REVIEW` -> `APPROVED` / `REJECTED`).
   - Only `APPROVED` invoices update `inventory_items` and append `inventory_transactions`, preventing duplicate posting via unique invoice/transaction constraints.
   - Maintain `audit_logs` of every human edit and state transition.
10. **Reporting & Export (`backend/app/services/export_service.py`)**
    - Generate multi-sheet `.xlsx` (Invoices, Line Items, Inventory Summary) via OpenPyXL and `.csv` exports with filters.

---

## 4. Database Schema (SQLite + SQLAlchemy)
- `suppliers`: `id`, `name`, `gstin` (nullable, indexed), `address`, `phone`, `created_at`
- `invoices`: `id`, `file_hash` (unique/indexed), `original_filename`, `file_path`, `mime_type`, `page_count`, `status` (`UPLOADED`, `DRAFT`, `NEEDS_REVIEW`, `APPROVED`, `REJECTED`), `processing_method`, `processing_duration_ms`, `invoice_number`, `invoice_date`, `po_number`, `supplier_id`, `supplier_name_raw`, `supplier_gstin_raw`, `supplier_address_raw`, `taxable_amount`, `cgst_amount`, `sgst_amount`, `igst_amount`, `discount_amount`, `round_off`, `grand_total`, `raw_ocr_json`, `validation_warnings_json`, `created_at`, `updated_at`, `approved_at`
- `invoice_items`: `id`, `invoice_id`, `row_index`, `product_name`, `manufacturer`, `hsn_code`, `batch_number`, `mfg_date`, `expiry_date`, `expiry_precision`, `pack_size`, `quantity`, `free_quantity`, `mrp`, `purchase_rate`, `discount_percent`, `tax_percent`, `line_amount`, `confidence`, `evidence_json`, `needs_review`
- `inventory_items`: `id`, `product_name`, `manufacturer`, `hsn_code`, `batch_number`, `expiry_date`, `pack_size`, `quantity_on_hand`, `free_quantity_on_hand`, `mrp`, `last_purchase_rate`, `supplier_id`, `updated_at`
- `inventory_transactions`: `id`, `invoice_id` (indexed), `invoice_item_id`, `inventory_item_id`, `transaction_type` (`PURCHASE_IN`), `quantity_delta`, `free_quantity_delta`, `unit_rate`, `created_at` (unique constraint on `(invoice_id, invoice_item_id)` for idempotency)
- `audit_logs`: `id`, `invoice_id`, `action`, `field_path`, `old_value`, `new_value`, `actor`, `created_at`

---

## 5. API Contracts
- `GET /api/health` -> service status, DB status, OCR engine readiness
- `GET /api/dashboard/stats` -> DB-backed counts (`invoices_processed`, `inventory_records`, `pending_review`, `expiry_alerts`), recent invoices, monthly spend trend
- `POST /api/invoices/upload` -> multipart upload (`PDF`, `JPG`, `JPEG`, `PNG`), runs ingestion + OCR + parsing + validation, returns invoice summary
- `GET /api/invoices` -> filterable list (`status`, `search`, `supplier_id`, `date_from`, `date_to`)
- `GET /api/invoices/{id}` -> full invoice record, line items, validation warnings, raw OCR evidence, audit history
- `GET /api/invoices/{id}/pages/{page_num}` -> rendered PNG preview of invoice page
- `PUT /api/invoices/{id}/draft` -> save manual corrections, record `audit_logs`, re-run validation
- `POST /api/invoices/{id}/approve` -> transactional idempotent approval -> updates inventory
- `POST /api/invoices/{id}/reject` -> mark `REJECTED` with reason in audit log
- `GET /api/inventory` -> current verified inventory records + expiry alert flags
- `GET /api/suppliers` -> supplier directory with invoice counts and totals
- `GET /api/reports/export/excel` -> download `.xlsx` workbook
- `GET /api/reports/export/csv` -> download `.csv` export

---

## 6. Milestones & Acceptance Tests
- **Milestone 1 (Foundation — Prompt 1):** Repo, rules, verified `.venv`, FastAPI + SQLite + React/Vite/Tailwind skeleton running locally; health & dashboard endpoints live; foundation tests pass.
- **Milestone 2 (Real OCR Engine — Prompt 2):** Native PDF + OpenCV preprocessing + real PaddleOCR / PP-StructureV3 inference on synthetic invoices; outputs saved and verified with bounding boxes and confidences.
- **Milestone 3 (Pharmacy Parser — Prompt 3):** Header, supplier, multi-label product table, Indian currency & date parsing tested across multiple synthetic invoice layouts with measured field accuracy.
- **Milestone 4 (UI & Split-Screen Review — Prompt 4):** All 7 pages built with split-screen bounding-box preview + editable grid; frontend `npm run build` passes cleanly.
- **Milestone 5 (Validation & Store Management — Prompt 5):** Decimal reconciliation, duplicate prevention, transactional idempotent approval, audit trail, search/filters, Excel/CSV exports verified by pytest suite.
- **Milestone 6 (E2E QA & Report — Prompt 6):** Full autonomous API + browser verification across native PDF, scanned PDF, rotated image, error cases, restart persistence, `start.ps1`, and `FINAL_TEST_REPORT.md`.
