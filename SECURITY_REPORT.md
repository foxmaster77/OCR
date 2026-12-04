# PHARMA OCR — Security & Access Control Report

**Date:** 2026-12-05  
**Scope:** Audit and verification of authentication, password storage, RBAC, session lifecycle, rate limiting, data safety, and Git hygiene (`backend/tests/test_security_rbac.py`).

---

## 1. Controls Implemented & Verified

| Security Control | Implementation | Verification Status |
|---|---|---|
| Zero Hardcoded Credentials | Fresh DB starts with `setup_required: true`; initial Admin provisioned via `POST /api/auth/setup` (or explicit env vars). Setup locks permanently (`403`) once any user exists. | **Verified** (`test_security_rbac.py`, Playwright E2E) |
| Strong Password Hashing | `hashlib.pbkdf2_hmac("sha256", ..., 310_000)` + 16-byte per-user CSPRNG salt (`secrets.token_bytes`) + constant-time `hmac.compare_digest`. Weak passwords (<8 chars or missing letter/digit) rejected. | **Verified** |
| Expiring Server-Side Sessions | 32-byte `secrets.token_urlsafe` stored strictly by `SHA-256` hash in `user_sessions`; delivered via `HttpOnly; SameSite=Lax` cookie (`pharma_ocr_session`) & Bearer header; defaults to `480 min` expiry; immediate logout revocation. | **Verified** |
| Server-Side RBAC | Three strict roles enforced on every API route: `ADMIN`, `OPERATOR`, `AUDITOR`. Client-supplied `actor` values are overridden with the verified `current_user.username`. | **Verified** (`401`/`403` assertions) |
| Brute-Force Protection | Thread-safe sliding-window `LoginRateLimiter`: locks `(ip, username)` after `5` failed logins inside `300s` with HTTP `429 Too Many Requests` + `Retry-After` header. | **Verified** |
| Protected Files & Backups | Invoice page images (`/api/invoices/{id}/pages/{n}`), CSV/Excel reports (`/api/reports/export/*`), and DB snapshots require active sessions; `backup`/`restore` require `ADMIN` role. | **Verified** |
| Upload Hardening | Extension allowlist (`.pdf/.jpg/.jpeg/.png`), 25 MB limit, magic-byte check, `50`-page limit, `40M`-pixel limit, filename sanitization (`uuid4` + `Path.name`). | **Verified** |
| Security Audit Trail | `security_events` table records `SETUP_ADMIN`, `LOGIN_SUCCESS`, `LOGIN_FAILED`, `LOGIN_RATE_LIMITED`, `LOGOUT`, `CREATE_USER`, `UPDATE_USER`, `BACKUP_DB`, and `RESTORE_DB`. | **Verified** |

---

## 2. Role-Based Access Control (RBAC) Matrix

| Capability | `AUDITOR` (Read-Only) | `OPERATOR` (Store Staff) | `ADMIN` |
|---|---|---|---|
| View Dashboard, Invoices, Page Previews, Inventory, Suppliers, Reports, Benchmarks | Allowed | Allowed | Allowed |
| Export CSV / Excel Reports | Allowed | Allowed | Allowed |
| Upload Single/Bulk Invoices, Run Selective OCR Recovery | **403 Denied** | Allowed | Allowed |
| Edit Drafts, Save Drafts, Approve / Reject Invoices | **403 Denied** | Allowed | Allowed |
| Learn Supplier Templates (from Approved Invoices) & Edit Product Master | **403 Denied** | Allowed | Allowed |
| Reset / Delete Supplier Templates & Delete Product Master Rows | **403 Denied** | **403 Denied** | Allowed |
| Provision / Disable Users & Inspect Security Audit Log | **403 Denied** | **403 Denied** | Allowed |
| Download SQLite DB Backup / Restore SQLite Snapshot | **403 Denied** | **403 Denied** | Allowed |

---

## 3. Repository & Privacy Hygiene

- `.gitignore` excludes `*.db`, `*.sqlite*`, `backend/data/uploads/`, `backend/data/processed/`, `backend/data/backups/`, `backend/data/real_eval/`, `.venv/`, and `frontend/node_modules/`.
- Automated scan confirmed zero hardcoded credentials, API keys, or confidential department invoices exist in Git history or tracked files.

## Pilot resource controls

Raster dimensions are checked before image decode and PDF page dimensions before rendering. Both use the configured pixel limit. The existing PDF page-count limit and explicit review requirement still apply. See [pilot verification](CODEX_PROGRESS.md) for current QA status.
