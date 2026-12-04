# PHARMA OCR — Final Test & Production Readiness Report

**Date:** 2026-12-04  
**Scope:** End-to-End API, OCR Pipeline, Pharmacy Parser, Database Persistence, Security, Frontend Build, and Startup Readiness Audit.

---

## 1. Test Summary

### Passed Automated Suites (`pytest backend/tests -v`: **14 / 14 Passed** in `221.04s`)
1. `test_e2e_persistence.py::test_live_e2e_workflow_and_restart_persistence` — **PASSED**
   - Started live `uvicorn` HTTP server, uploaded native PDF, scanned PDF (`paddleocr`), 90°-rotated PNG (`paddleocr`), and missing-batch PDF.
   - Verified missing critical field detection (`MISSING_BATCH_NUMBER`), blocked approval on unresolved errors (HTTP 400), manual field correction (`PUT /api/invoices/{id}/draft`), explicit approval (`POST /api/invoices/{id}/approve`), duplicate approval idempotency (second approve did not double inventory quantity `12.000`), invoice rejection (`REJECTED`), OpenPyXL Excel workbook verification (`Invoices` & `Inventory` sheets), rejection of path-traversal/invalid/corrupted/empty uploads (HTTP 400), and full process kill + restart persistence against SQLite.
2. `test_foundation.py` (3/3) — **PASSED**
   - `/api/health`, `/api/dashboard/stats`, PDF ingestion, draft save, idempotent approval, corrupted/unsupported upload rejection.
3. `test_ocr_pipeline.py` (3/3) — **PASSED**
   - Real CPU `PaddleOCR` on 90°-rotated raster PNG, scanned PDF, multi-page native PDF (`pdfplumber_native`), and 3.2°-skewed low-contrast JPEG.
4. `test_parser_intelligence.py` (3/3) — **PASSED**
   - Missing fields kept `null` (never fabricated), ambiguous lookalike batch characters (`B0O1I5S8`, `O10I2S5B8`) preserved verbatim and flagged, multi-line product name + `Mfg:` subline reconstruction, Indian lakh-comma currency & negative round-off (`Decimal`).
5. `test_store_management.py` (2/2) — **PASSED**
   - File-hash OCR caching (`+hash_cache`) + duplicate rejection without blocking original approval, `expired` / `expiring_soon` inventory filters, and `/api/benchmark`.
6. `test_validator_financial.py` (2/2) — **PASSED**
   - `Decimal` line-item/subtotal/grand-total mismatch detection, `RATE_EXCEEDS_MRP`, `EXPIRED_STOCK`, and duplicate invoice detection without mutating source values.

### Frontend Build & Live Proxy Checks
- `cd frontend; npm run build` (`tsc -b && vite build`) — **PASSED** in `10.08s` (`0` TypeScript errors, `dist/` bundle generated).
- Live Vite proxy verification (`http://localhost:5173`): `/` returned HTTP `200`, `/api/health` returned `{"status":"ok","database_connected":true,"ocr_backend":"paddleocr+pdfplumber"}`, `/api/benchmark` returned HTTP `200`.

### Incomplete / Blocked Check
- **Browser Subagent Interactive QA (`Browser QA Auditor`):** **FAILED / INTERRUPTED** (`RESOURCE_EXHAUSTED (code 429)` while paused on the webview upload approval step on `http://localhost:5173/upload`). Because no `BROWSER_HOST_FACTS` completion message arrived, interactive browser-click verification across `/review/:id`, `/invoices`, `/inventory`, `/suppliers`, `/reports`, and `/research-lab` is **not** claimed as browser-verified.

---

## 2. Actual Measured OCR & Parser Accuracy

### 7-Case OCR Pipeline Benchmark (`OCR_BENCHMARK.md`, via `POST /api/invoices/upload?run_ocr=true`)
- **OCR Model Singleton Reused Across Requests:** `True`
- **Native PDF & 2-Page PDF (`pdfplumber_native`):** `33.0–33.5 ms/page`, `0.0%` CER, `0.0%` WER, `100%` rows matched, `100%` valid bounding boxes (`42/42`, `76/76`), `0` missing critical tokens.
- **Clean PNG, 90°-Rotated PNG, Blurry JPEG, Scanned PDF, 5-Row Raster (`paddleocr`):** `26,123–54,754 ms/page` on CPU, `9.22%–14.63%` CER / `5.56%–9.76%` WER (driven by visual top-band reading order vs ground-truth line order), `100%` rows matched (`2/2` and `5/5`), `100%` valid bounding boxes (`29/29`, `53/53`), `0` missing critical tokens.

### 11-Layout Pharmacy Intelligence Evaluation (`PARSER_BENCHMARK.md`, via `POST /api/invoices/upload?run_ocr=true`)
Evaluated on 11 unseen synthetic layouts (`L01`–`L11`, including skewed low-contrast JPEG OCR on `L10`):
- `invoice_number`: **11 / 11 (100.0%)**
- `grand_total`: **11 / 11 (100.0%)**
- `product_name`: **20 / 20 (100.0%)**
- `batch_number`: **20 / 20 (100.0%)**
- `expiry_date`: **20 / 20 (100.0%)**
- `quantity`: **20 / 20 (100.0%)**
- `prices` (`purchase_rate` + `line_amount`): **20 / 20 (100.0%)**
- `complete_rows`: **20 / 20 (100.0%)**

---

## 3. Security & Upload Safety Audit
- **Path Traversal & File Validation:** `save_uploaded_file` strips directory components and sanitizes stems with a `uuid4` prefix; `validate_upload` enforces `.pdf/.jpg/.jpeg/.png` extensions, 25 MB size limit, non-empty payload, and magic-byte header verification (`%PDF`, PNG, JPEG). `get_invoice_page_image` rejects `page_num < 1`.
- **Secrets Scan:** `Select-String` across `backend/app/**/*.py` and `frontend/src/**/*.ts*` found zero hardcoded API keys, tokens, or passwords.
- **Data Privacy:** All OCR inference, image storage, and SQLite persistence remain 100% local (`backend/data/` is gitignored).

---

## 4. Remaining Limitations
1. **Browser Subagent Coverage Incomplete:** Interactive browser verification was halted by `RESOURCE_EXHAUSTED (code 429)` at the upload step; manual walkthrough in Chrome/Edge at `http://localhost:5173` is recommended before departmental demo.
2. **Synthetic vs. Real Department Invoices:** Benchmarks used synthetic pharmacy layouts; real anonymized supplier invoices from the pharmacy department should be collected and tested to tune supplier templates.
3. **CPU Latency:** Raster `PaddleOCR` (`PP-OCRv6_medium`, `enable_mkldnn=False` for PaddlePaddle 3.3 CPU stability) takes ~26–55 seconds per page on CPU; native PDFs complete in ~33 ms/page.
4. **PP-StructureV3 Disabled by Default:** `enable_ppstructure=False` in `config.py` due to stalled `RT-DETR-L_wireless_table_cell_det` download; spatial column-interval table reconstruction handles bordered and borderless tables instead.

---

## 5. Exact Startup Instructions

### Option A — Single Command (Windows PowerShell)
```powershell
.\start.ps1
```
Opens:
- **Frontend Dashboard:** `http://localhost:5173`
- **Backend API & Swagger Docs:** `http://127.0.0.1:8000/docs`

### Option B — Manual Two-Terminal Startup
**Terminal 1 (Backend):**
```powershell
$env:HF_HUB_DISABLE_XET = "1"
$env:PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK = "True"
$env:FLAGS_use_mkldnn = "0"
$env:PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT = "0"
.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```
**Terminal 2 (Frontend):**
```powershell
cd frontend
npm run dev
```
