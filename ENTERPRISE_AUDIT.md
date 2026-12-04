# PHARMA OCR — Enterprise Architecture & Verification Audit

**Date:** 2026-12-05  
**Scope:** Prompt 9 Enterprise Hardening across Authentication/RBAC, Database & OCR Concurrency, CPU Performance & Resource Limits, Vite Code-Splitting, Held-Out Evaluation Framework, Stress Testing, and Delivery Packaging.

---

## 1. Automated Verification Summary (Executed After Final Edits)

| Verification Suite | Result | Measured Details |
|---|---|---|
| Backend Pytest (`pytest backend/tests -v`) | **24 / 24 PASSED** | `391.37s` across 8 test modules (Foundation, OCR, Parser, Validator, Store, E2E Persistence, Prompt 8 Intelligence, Security RBAC, Stress & Reliability) |
| Frontend Build (`npm run build`) | **PASSED** (`0` TS errors) | `15.72s`; zero chunk-size warnings (`18.48 KB` entry JS vs `797.60 KB` baseline) |
| Playwright Chrome E2E (`npm run test:e2e`) | **1 / 1 PASSED** | `1.9m` covering first-time Admin setup, RBAC user provisioning, all 9 views, Desktop/Tablet/Mobile viewports, zero console/page/404/5xx errors |
| Performance Benchmark (`benchmark_performance.py`) | **PASSED** | Measured cold init, native PDF, raster/scanned OCR, selective recovery, bulk queue & `2,477.88 MB` Peak RSS RAM |
| 11-Layout Parser Benchmark (`benchmark_parser.py`) | **PASSED** | `100.0%` exact match on synthetic 11-layout suite; `16.67% → 83.33%` on custom-header adaptive challenge |

---

## 2. Database Reliability & Concurrency Hardening

1. **Serialized Transactional Invoice Approval (`inventory_service.py`):**
   - Protected `approve_invoice()` with `_APPROVAL_LOCK`, immediate `db.expire(invoice)` status re-check inside the lock, atomic `InventoryTransaction` uniqueness constraint (`uq_inv_tx_invoice_item`), and rollback on `IntegrityError`.
   - Verified under 4-thread concurrent `POST /api/invoices/{id}/approve` load (`test_concurrent_approval_race_prevents_double_stock_posting`): strictly 1 transaction row created and exact single batch quantity (`2.000`) posted.
2. **Serialized Single-Model OCR Inference (`ocr_engine.py`):**
   - Added `self._infer_lock` around every `PaddleOCR.predict(...)` call (full page and cropped selective recovery) to prevent unsafe concurrent C++ predictor access and multi-model memory spikes.
3. **Queue Restart Recovery (`bulk_queue.py` + `main.py`):**
   - Lifespan startup executes `bulk_queue_manager.recover_incomplete_jobs()`, resetting interrupted `RUNNING`/`PROCESSING` jobs back to `QUEUED` and completing them sequentially (`test_bulk_queue_cancel_retry_and_restart_recovery`).
4. **Online Backup & Integrity-Checked Restore (`backup_service.py`):**
   - Uses `sqlite3.Connection.backup()` inside `contextlib.closing(...)` (deterministic Windows handle release), validates `SQLite format 3\x00`, checks `PRAGMA integrity_check == ok` and required schema tables, writes an automatic pre-restore snapshot, and restricts access to `ADMIN` only.

---

## 3. Stress & Reliability Test Results (`test_stress_reliability.py`)

- **Large Multi-Page Stress Test:** Successfully uploaded, parsed (`pdfplumber_native`), validated, and approved a **10-page synthetic invoice containing 200 product rows** (`MEGA-STRESS-200`, grand total `20000.00`, `200` posted inventory transactions).
- **Resource Limits Enforced:** Configured `max_pdf_pages` (`50` default), `max_image_pixels` (`40,000,000`), and `max_upload_size_bytes` (`25 MB`); oversized page counts are rejected cleanly with HTTP `400`.
- **Large Invoice Table UI Optimization:** `ReviewWorkspacePage.tsx` paginates tables above `50` rows per page cleanly while preserving direct `1..50` visibility on normal invoices.

---

## 4. Real-World Evaluation Status (`evaluation.py`)

- Built `evaluate_ground_truth_dataset()` in `backend/app/services/evaluation.py` and exposed `GET /api/evaluation/real-world`.
- Computes CER, WER, field-level exact-match accuracy, critical-field accuracy, complete-row accuracy, missing-field rate, incorrect-field rate, end-to-end latency, and human correction duration inside an isolated temporary workspace without touching production DB records.
- Strictly separates `train_template` samples from `held_out_eval` samples (`test_real_world_evaluation_framework_split_isolation`).
- **Honest Status:** **Real-world department invoice accuracy is `PENDING_REAL_INVOICES`**. Synthetic benchmarks must **not** be treated as proof of real-world accuracy across unseen physical print/scan formats.

---

## 5. Honest Remaining Limitations

1. **Real Department Invoices Needed:** Only synthetic invoices and rotated/low-contrast variants have been tested so far; 10–50 authorized anonymized pharmacy invoices should be evaluated via `backend/data/real_eval/`.
2. **CPU OCR Processing Speed:** Single-page raster `PaddleOCR` (`PP-OCRv6_medium`, `enable_mkldnn=False`) takes ~`34–88s` on CPU depending on image resolution and system load; native PDFs process in ~`167–245 ms`.
3. **Single-Process Deployment Target:** The login rate limiter and SQLite WAL lock assume a single local Uvicorn worker process (`--workers 1`), which aligns with single-workstation / departmental local server deployment behind a reverse proxy.
4. **TLS Termination / Network Isolation:** PHARMA OCR enforces application RBAC, HttpOnly cookies, and rate limiting over HTTP for `localhost`; place behind a hospital reverse proxy (Nginx/IIS/Caddy with TLS) before exposing over a hospital LAN.

## Pilot status

Treat this build as a local pilot pending authorized real-invoice evaluation and completion of the release checks in [CODEX_PROGRESS.md](CODEX_PROGRESS.md).
