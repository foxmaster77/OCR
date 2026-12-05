# PHARMA OCR — Intelligent Invoice & Inventory Management

[PHARMA-Bench](pharma_bench/README.md) provides the local comparison protocol, annotation templates, scoring rules and measured synthetic results.

Local-first pharmacy purchase invoice digitization and inventory verification system built for departmental use.

## Tech Stack
- **Backend:** Python 3.12, FastAPI, SQLAlchemy, SQLite (`Decimal` precision)
- **OCR & Document Processing:** PaddleOCR (`PP-OCRv6_medium`, CPU-compatible), `pdfplumber`, OpenCV (`deskew`, `CLAHE`, `bilateralFilter`), `pypdfium2`
- **Exports:** OpenPyXL (`.xlsx`), CSV
- **Frontend:** React, Vite, TypeScript, Tailwind CSS, Recharts, Framer Motion

## Pharmacy Invoice Intelligence Architecture
1. **Hybrid Extraction:** Native PDF text/table extraction via `pdfplumber` + OpenCV preprocessing and `PaddleOCR` for scanned PDFs and raster images.
2. **Spatial Intelligence:** Coordinate-based row/column clustering (`layout_bbox` deskewed clustering), dynamic variable-width X-intervals, multi-line product name & manufacturer reconstruction, repeated header & headerless multi-page table merging.
3. **Semantic Intelligence:** Column alias resolution (`Particulars/Item/Product`, `B.No/Lot/Batch`, `Exp.Date`, `Scheme/Free`, `PTR/PTS/Rate`, `MRP`, `Net Amount`), configurable supplier templates, Indian currency (`₹`, lakh commas) & multi-format date/expiry precision (`MONTH` vs `DAY`).
4. **Confidence & Validation Intelligence:** Separate OCR confidence, extraction confidence, and validation status; ambiguous character flagging (`O/0`, `I/1`, `S/5`, `B/8`) without silent mutation; `Decimal` line/subtotal/tax/grand-total reconciliation; duplicate detection; manual human approval required before any inventory update.
5. **Prompt 8 Advanced Intelligence & Safety:** Adaptive versioned supplier layout templates (learned only from explicitly approved invoices), selective cropped-region OCR recovery with disagreement preservation, Product Master catalog with strict strength/pack merge protection, single-worker sequential CPU bulk upload queue (`NEEDS_REVIEW`), configurable `30/60/90`-day expiry thresholds, and WAL-safe SQLite backup & integrity-checked restore.
6. **Prompt 9 Enterprise Hardening:** Server-side RBAC (`ADMIN`, `OPERATOR`, `AUDITOR`), PBKDF2-SHA256 hashing, login rate limiting, expiring HttpOnly sessions, concurrent approval locks, code-split frontend (`18.48 KB` entry chunk), held-out local evaluation framework (`PENDING_REAL_INVOICES`), and operational manuals ([DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md), [SECURITY_REPORT.md](SECURITY_REPORT.md), [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md), [ENTERPRISE_AUDIT.md](ENTERPRISE_AUDIT.md)).

## Project Structure
```text
PHARMA-OCR/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers (/api/invoices, /api/inventory, /api/benchmark, /api/reports)
│   │   ├── core/           # Config, database, logging
│   │   ├── models/         # SQLAlchemy ORM models
│   │   ├── schemas/        # Pydantic schemas
│   │   └── services/       # Ingestion, pdfplumber, OpenCV, PaddleOCR, spatial table, parser, validator, inventory, export
│   ├── tests/              # Pytest suite + OCR/Parser benchmarks
│   └── requirements.txt
├── frontend/               # React + Vite + TypeScript + Tailwind UI
├── IMPLEMENTATION_PLAN.md
├── OCR_BENCHMARK.md
├── PARSER_BENCHMARK.md
├── PROJECT_RULES.md
└── PROGRESS.md
```

## Quick Start & Tests
```powershell
# Run backend tests
.\.venv\Scripts\pytest.exe backend/tests -v

# Run 7-case OCR benchmark (writes OCR_BENCHMARK.md)
.\.venv\Scripts\python.exe backend/tests/benchmark_ocr.py

# Run 11-layout parser evaluation benchmark (writes PARSER_BENCHMARK.md & /api/benchmark data)
.\.venv\Scripts\python.exe backend/tests/benchmark_parser.py

# Start backend API
.\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --reload --port 8000

# Start frontend
cd frontend
npm run dev
```

## Local pilot

Run `powershell -ExecutionPolicy Bypass -File .\start.ps1` from the repository root, then open http://localhost:5173. Adaptive is the default upload mode. Use Rapid for clean, upright invoices and Precision for difficult scans. Review every extracted invoice before approval.

See [pilot verification](CODEX_PROGRESS.md), the [user manual](USER_MANUAL.md) and the [administrator guide](ADMIN_GUIDE.md).
