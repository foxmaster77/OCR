# PHARMA OCR — Installation, Operations & Deployment Guide

**Version:** 0.1.0 (Enterprise Hardened)  
**Platform:** Windows Workstation / Local Pharmacy Department Server (100% offline/local CPU execution)

---

## 1. Installation Instructions

### Prerequisites
- **Python 3.12+** (tested on `3.12.7`)
- **Node.js 20+** and `npm`
- **Google Chrome** (for automated Playwright E2E checks)

### Initial Setup
```powershell
git clone https://github.com/foxmaster77/OCR.git
cd OCR

# 1. Create Python environment & install verified CPU dependencies
python -m venv .venv
.\.venv\Scripts\pip.exe install -r backend\requirements.txt

# 2. Install frontend packages & build check
cd frontend
npm install
npm run build
cd ..
```

### Launching the System (`start.ps1`)
Run from the repository root:
```powershell
.\start.ps1
```
`start.ps1` automatically validates `.venv`, `node_modules`, Python packages, local PaddleOCR model cache, and port availability (`8000` & `5173`), waits for `/api/health`, prints URLs, and shuts down cleanly on `Ctrl+C`.

---

## 2. User Manual (Store Operators & Pharmacists)

1. **First Launch / Sign In:**
   - Open `http://localhost:5173`.
   - On an empty database, create the first **Administrator** account (username, full name, password >= 8 chars with letters & digits).
   - Sign in with your **Operator** or **Admin** credentials. (`AUDITOR` accounts can inspect/export only.)
2. **Scanning Invoices (`/upload`):**
   - **Single invoice:** Drag and drop a PDF, JPG, or PNG invoice (up to 25 MB / 50 pages). Native PDFs finish in `< 0.5s`; scanned images take `~35–85s` on CPU.
   - **Bulk queue:** Switch to `Bulk queue` to enqueue multiple invoices processed sequentially by one safe CPU worker.
   - All newly ingested invoices always enter `NEEDS_REVIEW` status.
3. **Human Verification (`/review/:id`):**
   - Visually compare the rendered invoice (left pane; zoom & toggle `OCR boxes`) against extracted metadata and product rows (right pane).
   - Click any input or row crosshair to highlight source coordinates on the page.
   - If any field has low OCR confidence or lookalike batch characters (`O/0`, `I/1`, `S/5`, `B/8`), click **Recover uncertain** to re-OCR cropped regions and optionally click **Use recovered** (originals are never overwritten automatically).
   - Press **`Ctrl+S`** (or click **Save draft**) to save corrections and re-run `Decimal` math & duplicate validation.
   - Click **Verify & approve** once errors are resolved (optionally check **Learn layout** so future invoices from that supplier inherit verified column mappings).
4. **Inventory & Expiry Alerts (`/inventory` & `/`):**
   - Switch dashboard & inventory alert filters between **30, 60, and 90 days** or **Expired only**.
   - Use the **Product master** tab on Inventory to maintain canonical medicine names separated safely by strength and pack size.
5. **Reports (`/reports`):**
   - Filter invoices by status, date range, or supplier and download formatted **Excel (.xlsx)** or **CSV** reports.

---

## 3. Administrator Manual

- **User Provisioning (`/security`):** Visible exclusively to `ADMIN`. Provision `OPERATOR` (store staff), `AUDITOR` (read-only), or additional `ADMIN` accounts; disable inactive staff; review `security_events` (logins, rate limits, backups, restores).
- **Database Backup & Restore (`/reports`):** Restricted to `ADMIN`.
  - **Backup:** Click **Download DB backup (.db)** to create a WAL-consistent online SQLite snapshot (copies also stored in `backend/data/backups/`).
  - **Restore:** Upload a verified `.db` backup file; PHARMA OCR automatically checks SQLite integrity and saves a pre-restore snapshot before switching.
- **Adaptive Supplier Memory (`/suppliers`):** Review learned template versions or click **Reset** (Admin only) to deactivate an outdated layout template.
- **Real-World Evaluation (`backend/data/real_eval/`):** Place authorized anonymized pharmacy invoices + `<name>.gt.json` annotations outside Git and visit **Research Lab** (`/research-lab`) to compute held-out CER, WER, and field accuracy.

---

## 4. Troubleshooting Guide

| Symptom | Cause / Fix |
|---|---|
| `Port 8000 or 5173 already in use` | Close the previous terminal running Uvicorn/Vite or stop conflicting PID before running `.\start.ps1`. |
| First raster scan takes longer (~45–90s) | PaddleOCR lazily loads 4 CPU models (~`2.4 GB` RAM) on first scan (`start.ps1` sets `WARMUP_ON_STARTUP=true` to warm in background). |
| `429 Too many login attempts` | Login rate limiter locked after 5 failed attempts; wait the `Retry-After` countdown (default 5 min). |
| `Cannot approve invoice with unresolved errors` | Missing required fields (`invoice_number`, `product_name`, `batch_number`, `qty > 0`, `grand_total`) or duplicate invoice detected; resolve or reject. |
| `CORS / LAN Deployment` | Configure `PHARMA_OCR_CORS_ORIGINS` and place behind a hospital TLS reverse proxy (Nginx/IIS) with `-workers 1`. |

---

## 5. Production Readiness Checklist

- [x] PBKDF2 password hashing & server-side RBAC (`ADMIN`, `OPERATOR`, `AUDITOR`) enforced on all routes
- [x] Login rate limiting (`5` failures / `300s` -> HTTP `429`) & expiring HttpOnly sessions (`480 min`)
- [x] Serialized transactional approvals preventing duplicate inventory stock posting
- [x] Serialized single-model OCR inference + upload limits (`25 MB`, `50 pages`, `40M pixels`)
- [x] Code-split frontend (`18.48 KB` entry chunk, zero build warnings) + responsive desktop/tablet/mobile UI
- [x] Online SQLite WAL backup & integrity-checked restore verified end-to-end
- [ ] **Department Acceptance Sign-Off (Pending Real Invoices):** Evaluate 10–50 authorized anonymized pharmacy invoices under `backend/data/real_eval/` before department go-live
- [ ] **LAN Reverse Proxy (If Multi-Terminal):** Configure hospital TLS termination in front of port `5173`/`8000`

## Existing database upgrade

Back up SQLite through Security Administration before deploying. On startup, the application adds the bulk OCR mode column if needed. Existing jobs default to Adaptive. Review the [administrator guide](ADMIN_GUIDE.md) for the local pilot workflow.
