from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from sqlalchemy import select

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.main import app
from app.models.entities import SecurityEvent, User, UserSession
from app.services.auth_service import login_rate_limiter


def _reset_env(tmp_path: Path, monkeypatch):
    login_rate_limiter.reset_all()
    test_db = tmp_path / "sec_rbac.db"
    monkeypatch.setattr(config.settings, "database_url", f"sqlite:///{test_db.as_posix()}")
    monkeypatch.setattr(config.settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(config.settings, "processed_dir", tmp_path / "processed")
    monkeypatch.setattr(config.settings, "backup_dir", tmp_path / "backups")
    config.settings.ensure_directories()

    new_engine = database._create_engine(config.settings.database_url)
    monkeypatch.setattr(database, "engine", new_engine)
    database.SessionLocal.configure(bind=new_engine)
    database.init_db()
    return new_engine


def _sample_pdf() -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(45, 790, "SEC PHARMA DISTRIBUTORS")
    c.drawString(360, 790, "Invoice No: SEC-101")
    c.drawString(360, 770, "Date: 04/12/2026")
    for x, h in zip([45, 210, 295, 375, 435, 500], ["Product", "Batch", "Expiry", "Qty", "Rate", "Amount"]):
        c.drawString(x, 725, h)
    for x, v in zip([45, 210, 295, 375, 435, 500], ["Cefixime 200mg", "CFX101", "11/2027", "5", "100.00", "500.00"]):
        c.drawString(x, 700, v)
    c.drawString(360, 640, "Taxable Amount: 500.00")
    c.drawString(360, 620, "Grand Total: 560.00")
    c.save()
    return buf.getvalue()


def test_unauthenticated_blocked_rbac_roles_rate_limit_and_expiry(tmp_path: Path, monkeypatch):
    eng = _reset_env(tmp_path, monkeypatch)
    try:
        with TestClient(app) as client:
            # 1. All protected endpoints reject unauthenticated requests with 401
            assert client.get("/api/dashboard/stats").status_code == 401
            assert client.get("/api/invoices").status_code == 401
            assert client.post("/api/invoices/upload").status_code == 401
            assert client.get("/api/inventory").status_code == 401
            assert client.get("/api/reports/export/excel").status_code == 401
            assert client.get("/api/system/backup").status_code == 401
            assert client.get("/api/users").status_code == 401

            # 2. Setup status starts with setup_required=True; weak password rejected
            st = client.get("/api/auth/status").json()
            assert st["setup_required"] is True
            weak = client.post(
                "/api/auth/setup",
                json={"username": "admin1", "full_name": "Admin", "password": "weak"},
            )
            assert weak.status_code in (400, 422)

            # 3. Provision first ADMIN account -> setup_required becomes False & locked (403)
            setup = client.post(
                "/api/auth/setup",
                json={"username": "chief_admin", "full_name": "Chief Admin", "password": "AdminPass123"},
            )
            assert setup.status_code == 200
            admin_token = setup.json()["access_token"]
            admin_headers = {"Authorization": f"Bearer {admin_token}"}

            second_setup = client.post(
                "/api/auth/setup",
                json={"username": "evil_admin", "full_name": "Evil", "password": "AdminPass123"},
            )
            assert second_setup.status_code == 403

            # Verify salted PBKDF2 password hash & hashed session token in SQLite (no plaintext secrets)
            db = database.SessionLocal()
            try:
                u_row = db.scalar(select(User).where(User.username == "chief_admin"))
                assert u_row is not None
                assert u_row.password_hash.startswith("pbkdf2_sha256$310000$")
                assert "AdminPass123" not in u_row.password_hash
                sess_row = db.scalar(select(UserSession).where(UserSession.user_id == u_row.id))
                assert sess_row is not None
                assert sess_row.token_hash != admin_token
            finally:
                db.close()

            # 4. Provision OPERATOR and AUDITOR accounts
            assert (
                client.post(
                    "/api/users",
                    headers=admin_headers,
                    json={"username": "store_op", "full_name": "Store Operator", "role": "OPERATOR", "password": "OperPass123"},
                ).status_code
                == 200
            )
            assert (
                client.post(
                    "/api/users",
                    headers=admin_headers,
                    json={"username": "dept_auditor", "full_name": "Dept Auditor", "role": "AUDITOR", "password": "AuditPass123"},
                ).status_code
                == 200
            )

            # 5. OPERATOR permissions: can upload & review, CANNOT backup/restore/manage users
            op_login = client.post("/api/auth/login", json={"username": "store_op", "password": "OperPass123"})
            assert op_login.status_code == 200
            op_headers = {"Authorization": f"Bearer {op_login.json()['access_token']}"}

            up = client.post(
                "/api/invoices/upload?run_ocr=true",
                headers=op_headers,
                files={"file": ("sec.pdf", _sample_pdf(), "application/pdf")},
            )
            assert up.status_code == 200
            inv_id = up.json()["id"]

            assert client.get("/api/users", headers=op_headers).status_code == 403
            assert client.get("/api/security/events", headers=op_headers).status_code == 403
            assert client.get("/api/system/backup", headers=op_headers).status_code == 403
            assert client.post("/api/system/restore", headers=op_headers, files={"file": ("x.db", b"abc", "application/octet-stream")}).status_code == 403

            # 6. AUDITOR permissions: can read/export, CANNOT upload/approve/reject/backup
            aud_login = client.post("/api/auth/login", json={"username": "dept_auditor", "password": "AuditPass123"})
            assert aud_login.status_code == 200
            aud_headers = {"Authorization": f"Bearer {aud_login.json()['access_token']}"}

            assert client.get(f"/api/invoices/{inv_id}", headers=aud_headers).status_code == 200
            assert client.get("/api/reports/export/csv", headers=aud_headers).status_code == 200
            assert client.post("/api/invoices/upload", headers=aud_headers, files={"file": ("x.pdf", _sample_pdf(), "application/pdf")}).status_code == 403
            assert client.post(f"/api/invoices/{inv_id}/approve", headers=aud_headers).status_code == 403
            assert client.post(f"/api/invoices/{inv_id}/reject", headers=aud_headers, json={"reason": "No"}).status_code == 403
            assert client.get("/api/system/backup", headers=aud_headers).status_code == 403

            # 7. Only ADMIN can download SQLite DB backup and view SecurityEvents
            bkp = client.get("/api/system/backup", headers=admin_headers)
            assert bkp.status_code == 200
            assert bkp.content.startswith(b"SQLite format 3\x00")
            events = client.get("/api/security/events", headers=admin_headers).json()
            assert any(e["event_type"] == "BACKUP_DB" for e in events)

            # 8. Login rate limiting -> 5 failures trigger HTTP 429 + Retry-After
            for _ in range(5):
                bad = client.post("/api/auth/login", json={"username": "dept_auditor", "password": "WrongPassword1"})
                assert bad.status_code == 401
            blocked = client.post("/api/auth/login", json={"username": "dept_auditor", "password": "AuditPass123"})
            assert blocked.status_code == 429
            assert "Retry-After" in blocked.headers

            # 9. Session expiration & logout revocation
            db = database.SessionLocal()
            try:
                sess = db.scalars(select(UserSession).order_by(UserSession.id.desc())).first()
                assert sess is not None
                sess.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
                db.commit()
            finally:
                db.close()

            assert client.get("/api/invoices", headers=aud_headers).status_code == 401

            # Explicit logout revokes active ADMIN token cleanly
            assert client.post("/api/auth/logout", headers=admin_headers).status_code == 200
            assert client.get("/api/users", headers=admin_headers).status_code == 401
    finally:
        eng.dispose()
