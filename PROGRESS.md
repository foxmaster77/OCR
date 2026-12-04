# PHARMA OCR — Development Progress

## Current Status
- **Stage:** Prompt 9 Complete — Enterprise Hardening, RBAC Security, Concurrency, Bundle Optimization & Delivery Docs Verified
- **Last Updated:** 2026-12-05

## Completed
- [x] **Milestones 1–8:** Hybrid `pdfplumber` + OpenCV + `PaddleOCR` engine, Spatial/Semantic/Decimal Pharmacy Intelligence, Split-Screen Verification UI, Adaptive Supplier Memory, Selective OCR Recovery, Product Master Intelligence, Sequential Bulk Queue, Configurable 30/60/90-day Expiry Alerts, Online SQLite Backup/Restore
- [x] **Prompt 9 — Enterprise Hardening & Delivery Package:**
  - **Phase 1 Security & RBAC (`auth_service.py`, `SecurityAdminPage.tsx`, `AuthGate.tsx`):** Zero hardcoded passwords (first-launch Admin Setup), PBKDF2-HMAC-SHA256 (`310k` iterations), `ADMIN` / `OPERATOR` / `AUDITOR` server-side enforcement across all routes & file/report/backup endpoints, sliding-window login rate limiter (`429`), expiring HttpOnly sessions, and `security_events` audit log
  - **Phase 2 Concurrency & DB Reliability:** Serialized `_APPROVAL_LOCK` + transactional integrity protection on `approve_invoice`, `OcrEngineManager._infer_lock` preventing unsafe concurrent model access, and `recover_incomplete_jobs()` resuming interrupted bulk jobs on restart
  - **Phase 3 Performance & Limits (`benchmark_performance.py`, `PERFORMANCE_REPORT.md`):** Measured cold init (`22,765 ms`), native PDF (`245 ms`), raster OCR (`34–88s`), selective recovery (`2.7s`), and Peak RSS (`2,477.88 MB`); enforced configurable `25 MB` / `50 pages` / `40M pixels` limits
  - **Phase 4 Frontend Optimization (`vite.config.ts`, `App.tsx`, `ReviewWorkspacePage.tsx`):** Route lazy-loading + vendor chunks cut entry JS from `797.60 KB` to `18.48 KB` (`0` Vite warnings); added `Ctrl+S` shortcut and `50`-row table pagination for 200+ row invoices
  - **Phase 5 Held-Out Evaluation (`evaluation.py`):** Local CER/WER/critical/missing/incorrect evaluator strictly separating `train_template` from `held_out_eval` (honestly marks real-world accuracy `PENDING_REAL_INVOICES` until external department invoices are supplied)
  - **Phase 6 Stress Testing (`test_stress_reliability.py`):** Verified 10-page / 200-row invoice, 4-thread concurrent approval race protection, queue restart recovery, and split evaluation isolation
  - **Phase 7–8 Delivery Package:** Upgraded [start.ps1](start.ps1) and added [ENTERPRISE_AUDIT.md](ENTERPRISE_AUDIT.md), [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md), [SECURITY_REPORT.md](SECURITY_REPORT.md), and [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md)
- [x] **Verification After Final Edits:**
  - `pytest backend/tests -v`: **24/24 passed** in `391.37s`
  - `cd frontend; npm run build`: **passed** in `15.72s` (`0` TypeScript errors, `0` chunk warnings)
  - `cd frontend; npm run test:e2e`: **1/1 passed** in `1.9m` (first-time Admin setup, user provisioning, all 9 views, Desktop/Tablet/Mobile viewports, zero console/page/404/5xx errors)

## Next Steps (Department Acceptance)
- [ ] **Real-World Acceptance Testing:** Place 10–50 authorized anonymized pharmacy invoices + `.gt.json` annotations in `backend/data/real_eval/` to measure real-world CER/WER/accuracy before department rollout

## Pilot recovery checkpoint

Recovered the existing OCR mode changes and connected them to single and bulk uploads. Queue mode persists in SQLite. Current release checks and open work are tracked in [CODEX_PROGRESS.md](CODEX_PROGRESS.md).
