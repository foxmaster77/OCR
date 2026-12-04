# PHARMA OCR — Final Test & Production Readiness Report

**Date:** 2026-12-05  
**Scope:** Full Backend (Prompts 1–9 including RBAC Security, Concurrency & Stress Suites), OCR Pipeline, Pharmacy Parser, Automated Playwright Browser E2E (all 9 views across 3 viewports), Persistence, Backup/Restore, and Production Build Verification.

---

## 1. Test Summary

### Backend Automated Suite (`pytest backend/tests -v`: **24 / 24 Passed** in `391.37s`)
1. `test_security_rbac.py` (1/1) — **PASSED** (`401` unauthenticated guard on all APIs, first-time `/api/auth/setup` lock, salted PBKDF2-SHA256 `310k` hashes, SHA-256 hashed session tokens, `ADMIN`/`OPERATOR`/`AUDITOR` RBAC `403` enforcement, 5-attempt login rate limit -> `429`, session expiry & logout revocation, `security_events` audit log).
2. `test_stress_reliability.py` (4/4) — **PASSED** (`10`-page / `200`-row stress invoice approval, `max_pdf_pages` `400` enforcement, 4-thread concurrent approval race test with strictly `1` inventory credit, interrupted queue restart recovery, and held-out vs `train_template` evaluation isolation).
3. `test_advanced_intelligence.py` (5/5) — **PASSED** (Adaptive Supplier Memory, Selective OCR Recovery, Product Master strength/pack guards, Bulk Queue sequential worker, configurable `30/60/90`-day expiry thresholds & SQLite `.db` backup/restore roundtrip).
4. `test_e2e_persistence.py::test_live_e2e_workflow_and_restart_persistence` — **PASSED**
   - Live `uvicorn` HTTP workflow: first-time Admin setup, native PDF, scanned PDF (`paddleocr`), 90°-rotated PNG (`paddleocr`), missing-batch warning & blocked approval, draft edit, idempotent approval (`12.000` qty preserved on duplicate approve), rejection, OpenPyXL Excel validation, path-traversal/corrupt/empty upload rejection (HTTP 400), and full process kill + restart login & persistence.
5. `test_foundation.py` (3/3) — **PASSED**
6. `test_ocr_pipeline.py` (3/3) — **PASSED** (real CPU `PaddleOCR` on rotated PNG, scanned PDF, multi-page native PDF, skewed low-contrast JPEG)
7. `test_parser_intelligence.py` (3/3) — **PASSED** (`null` missing fields, ambiguous batch lookalikes preserved verbatim, multi-line product/Mfg reconstruction, Indian currency `Decimal`)
8. `test_store_management.py` (2/2) — **PASSED** (file-hash OCR cache, rejected-duplicate isolation, expiry filters, `/api/benchmark`)
9. `test_validator_financial.py` (2/2) — **PASSED** (`Decimal` line/subtotal/grand-total checks, `RATE_EXCEEDS_MRP`, `EXPIRED_STOCK`, duplicate detection)

### Automated Playwright Browser E2E (`cd frontend; npm run test:e2e`: **1 / 1 Passed** in `1.9m`)
Executed in headless Google Chrome via `@playwright/test` against an isolated temporary SQLite database and Vite proxy (`frontend/e2e/pharma-ocr.spec.ts`):
- **All 9 views verified:** Overview (`/`), Scan Invoice (`/upload`), OCR Review Workspace (`/review/:id`), Invoice History (`/invoices`), Inventory (`/inventory`), Suppliers (`/suppliers`), Reports (`/reports`), Research Lab (`/research-lab`), and Security Admin (`/security`).
- **Verified interactions:** First-time Administrator setup & RBAC user provisioning (`store_op1` `OPERATOR` + `CREATE_USER` audit event), live KPI counts + `30d/60d/90d` expiry toggles, Recharts monthly spend chart, Light/Dark mode toggle, corrupted PDF upload rejection, drag-and-drop duplicate upload detection + blocked approval + rejection, native PDF upload, 90°-rotated PNG upload with real CPU PaddleOCR (`PW-ROT-103` -> batch `PAN882` with `Confirm O/0/I/1`), split-screen preview (`naturalWidth > 0`), zoom, `OCR boxes` toggle, SVG field/row bounding-box highlighting, adding/deleting rows, editing fields, `Save draft`, `Verify & approve` + reload persistence, `Learn supplier layout` + Adaptive Supplier Memory table, Product Master CRUD, Bulk Queue batch processing (`Processed 2 / 2 · Failed 0`), supplier search, real Excel (`.xlsx`), CSV (`.csv`), and SQLite backup (`.db`) downloads, Research Lab before/after comparison + `PENDING_REAL_INVOICES` status, and zero console/page/404/5xx errors.
- **Responsive Viewports Verified (`scrollWidth <= innerWidth + 2`):**
  - Desktop `1440x900` (14 screenshots in `artifacts/browser-qa/desktop-1440x900/`)
  - Tablet `768x1024` + drawer navigation (9 screenshots in `artifacts/browser-qa/tablet-768x1024/`)
  - Mobile `390x844` + drawer navigation (9 screenshots in `artifacts/browser-qa/mobile-390x844/`)

### Frontend Production Build (`cd frontend; npm run build`)
- `tsc -b && vite build` — **PASSED** in `15.72s` (`0` TypeScript errors, `0` chunk-size warnings, `18.48 KB` entry JS chunk).

---

## 2. Defects Found & Fixed During Browser QA
1. **Product Name Column Spillover (`table_reconstructor.py`):** On native PDFs with short `"Product"` headers and wide product names (`"Amoxicillin 500mg Cap"`), `"Cap"` spilled into the adjacent `Batch` column. Fixed by merging intra-cell horizontal phrases on body rows (`gap_factor=0.75`) and extending left-aligned `Product`/`Description` column bounds up to `next_header.x0 - 12`.
2. **Tablet 7px Horizontal Overflow (`InvoicesPage.tsx`, `ReportsPage.tsx`):** `md:grid-cols-5` / `md:grid-cols-4` with `<input type="date">` overflowed `768px` tablet width by `7px`. Fixed with `sm:grid-cols-2 lg:grid-cols-5` (`lg:grid-cols-4`) and `min-w-0`.
3. **Missing Favicon 404 (`index.html`):** Added an inline SVG favicon to eliminate browser `/favicon.ico` 404 console errors.
4. **Paired CGST/SGST Line Extraction (`invoice_parser.py`):** Fixed visual inspection catch where `"CGST 6%: 102.00  SGST 6%: 102.00"` split across separate `pdfplumber` word blocks was skipped; now extracts paired CGST/SGST/IGST values cleanly and reconciles `Taxable + CGST + SGST == Grand Total`.

---

## 3. Measured OCR & Parser Accuracy (Synthetic Suites)
- **7-Case OCR Pipeline (`OCR_BENCHMARK.md`):** Singleton reused (`True`); native PDFs `33.0–33.5 ms/page` (`0.0%` CER/WER); raster CPU `PaddleOCR` `26.1–54.8 s/page`, `100%` rows matched, `100%` valid bounding boxes, `0` missing critical tokens.
- **11-Layout Pharmacy Intelligence (`PARSER_BENCHMARK.md`):** `100.0%` exact-match across `invoice_number` (`11/11`), `grand_total` (`11/11`), `product_name`, `batch_number`, `expiry_date`, `quantity`, `prices`, and `complete_rows` (`20/20`).

---

## 4. Security & Privacy Audit
- Path traversal sanitization (`Path(...).name` + `uuid4` prefix), 25 MB limit, magic-byte validation, `page_num < 1` guard, zero hardcoded secrets in `backend/app/` or `frontend/src/`, and 100% local SQLite/filesystem storage.

---

## 5. Remaining Limitations
1. **Real Department Invoices Pending (`PENDING_REAL_INVOICES`):** All accuracy measurements used synthetic pharmacy layouts; real anonymized supplier invoices from the pharmacy department should be benchmarked via `backend/data/real_eval/`.
2. **CPU OCR Latency & Memory:** Raster `PaddleOCR` (`PP-OCRv6_medium`, `enable_mkldnn=False`) takes `~34–88s` on CPU with `2,477.88 MB` Peak RSS RAM; native PDFs process in `~33–245 ms`.
3. **PP-StructureV3 Disabled by Default:** `enable_ppstructure=False` in `config.py`; spatial column-interval reconstruction handles bordered and borderless tables.

---

## 6. Exact Startup Instructions

### Single Command (Windows PowerShell)
```powershell
.\start.ps1
```
- **Dashboard:** `http://localhost:5173`
- **API Docs:** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/api/health`

## Pilot verification update

See [CODEX_PROGRESS.md](CODEX_PROGRESS.md) for the current run. The results above describe earlier milestones.
