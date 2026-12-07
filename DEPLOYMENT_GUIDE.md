# PHARMA OCR — Installation, Operations & Deployment Guide

**Version:** 0.1.0 (Enterprise Hardened)  
**Architectures:**
- **Production Split Deployment:** React/Vite SPA on **Vercel** (`frontend/`) + FastAPI & PaddleOCR Docker service on **Railway** (`backend/`) with persistent Volume storage
- **Local Workstation / LAN Pilot:** Windows PowerShell launcher (`start.ps1`) running local CPU execution

---

## 1. Production Deployment Architecture (Vercel + Railway)

Vercel serverless functions have a 250 MB unzipped bundle limit (`LAMBDA_SIZE_EXCEEDED`), short execution timeouts, and ephemeral filesystems—making them incompatible with PaddlePaddle + PaddleOCR (~1.37 GB Python environment, ~2.4 GB peak inference RAM, persistent SQLite/file storage, and sequential background bulk queues).

To deploy reliably without compromising OCR accuracy or disabling any features, the repository is separated into two independent deployables:
- **Frontend (`frontend/`) -> Vercel:** Static React + Vite + TypeScript SPA communicating directly with the Railway API via `VITE_API_BASE_URL` and cross-origin `Authorization: Bearer` tokens (plus optional `SameSite=None; Secure` cookies).
- **Backend (`backend/`) -> Railway (Docker):** Containerized Python `3.12.7` + FastAPI + `PaddlePaddle 3.3.1` + `PaddleOCR 3.8.0` running with `--workers 1` and a persistent Railway Volume mounted at `/data`.

### Step A: Deploy Backend to Railway (Docker + Persistent Volume)

1. **Create a new Railway project** from the GitHub repository (`foxmaster77/OCR`, deployment branch).
2. **Set Service Root Directory:**
   - In Railway Service **Settings -> Source -> Root Directory**, set `/backend`.
   - Railway will automatically use `backend/railway.toml`, `backend/Dockerfile`, and `backend/.dockerignore`.
3. **Attach a Persistent Volume:**
   - Add a **Railway Volume** to the backend service and mount it at **`/data`**.
   - **Recommended Resources:** At least **4 GB RAM** (PaddleOCR CPU inference peaks around ~2.5 GB RSS) and **1 replica** (`numReplicas = 1` in `backend/railway.toml`).
4. **Configure Railway Environment Variables** (see `backend/.env.example`):
   ```env
   PHARMA_OCR_DATA_DIR=/data
   PHARMA_OCR_CORS_ORIGINS=https://your-vercel-app.vercel.app
   PHARMA_OCR_COOKIE_SAMESITE=none
   PHARMA_OCR_COOKIE_SECURE=true
   PHARMA_OCR_TRUST_PROXY_HEADERS=true
   PHARMA_OCR_WARMUP_ON_STARTUP=true
   PHARMA_OCR_DEFAULT_OCR_MODE=adaptive
   PHARMA_OCR_OCR_CPU_THREADS=8
   PHARMA_OCR_OCR_RECOGNITION_BATCH_SIZE=1
   PHARMA_OCR_LOG_LEVEL=INFO
   ```
   - Add your Vercel production URL (and custom domain if applicable, comma-separated without trailing slashes) to `PHARMA_OCR_CORS_ORIGINS`.
   - If you want Vercel preview URLs allowed as well, set `PHARMA_OCR_CORS_ORIGIN_REGEX=^https://.*\.vercel\.app$`.
   - Optional first-boot admin automation (only runs when the database has zero users; remove after first boot): `PHARMA_OCR_BOOTSTRAP_ADMIN_USER`, `PHARMA_OCR_BOOTSTRAP_ADMIN_NAME`, `PHARMA_OCR_BOOTSTRAP_ADMIN_PASSWORD`.
5. **Verify Backend Health:**
   - Railway probes `GET /api/health` (`healthcheckPath = "/api/health"`).
   - Confirm `https://<your-backend>.up.railway.app/api/health` returns HTTP `200` with `"status": "ok"`, `"database_connected": true`, `"storage_writable": true`, and `"ocr_backend": "paddleocr+pdfplumber"`.

### Step B: Deploy Frontend to Vercel (Static Vite SPA)

1. **Create a new Vercel project** importing the same GitHub repository.
2. **Set Root Directory (Recommended):**
   - In Vercel **Settings -> General -> Root Directory**, set `frontend` (Framework Preset: **Vite**).
   - *(Failsafe: Root `vercel.json` and `.vercelignore` also prevent `backend/` from ever being uploaded or built as Python Lambdas even if Root Directory is left at `.`.)*
3. **Configure Vercel Environment Variable:**
   ```env
   VITE_API_BASE_URL=https://<your-backend>.up.railway.app
   ```
   - Do **not** include a trailing slash.
   - Redeploy Vercel after setting or changing `VITE_API_BASE_URL` (Vite injects `VITE_*` variables at build time).
4. **Post-Deployment Verification:**
   - Open `https://<your-vercel-app>.vercel.app`.
   - Confirm the **Initial administrator setup** screen (or Department sign in) loads and connects cleanly (`API OK · DB Connected` in the sidebar/status).
   - Update Railway `PHARMA_OCR_CORS_ORIGINS` with the exact final Vercel URL if it changed, then redeploy/restart Railway.
   - Upload a test invoice across **Rapid**, **Adaptive**, and **Precision** modes, verify page preview rendering in `/review/:id`, and verify Excel/CSV/DB backup downloads in `/reports`.

---

## 2. Local Installation Instructions (Windows Workstation)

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
