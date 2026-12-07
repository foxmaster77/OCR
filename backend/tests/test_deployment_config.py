from io import BytesIO
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.main import app
from app.services.auth_service import login_rate_limiter


def _sample_pdf() -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(45, 790, "DEPLOY VERIFY PHARMA")
    c.drawString(360, 790, "Invoice No: DEP-101")
    c.drawString(360, 770, "Date: 04/12/2026")
    for x, h in zip([45, 210, 295, 375, 435, 500], ["Product", "Batch", "Expiry", "Qty", "Rate", "Amount"]):
        c.drawString(x, 725, h)
    for x, v in zip([45, 210, 295, 375, 435, 500], ["Paracetamol 500mg", "DEP01", "11/2027", "5", "50.00", "250.00"]):
        c.drawString(x, 700, v)
    c.drawString(360, 640, "Taxable Amount: 250.00")
    c.drawString(360, 620, "Grand Total: 280.00")
    c.save()
    return buf.getvalue()


def test_settings_data_dir_and_cors_parsing(tmp_path: Path, monkeypatch):
    vol_dir = tmp_path / "railway_vol"
    monkeypatch.setenv("PHARMA_OCR_DATA_DIR", str(vol_dir))
    monkeypatch.setenv("PHARMA_OCR_CORS_ORIGINS", "https://pharma-ui.vercel.app/, http://localhost:5173")

    s = config.Settings()
    assert s.data_dir == vol_dir
    assert s.upload_dir == vol_dir / "uploads"
    assert s.processed_dir == vol_dir / "processed"
    assert s.backup_dir == vol_dir / "backups"
    assert s.eval_dataset_dir == vol_dir / "real_eval"
    assert s.database_url == f"sqlite:///{(vol_dir / 'pharma_ocr.db').as_posix()}"
    assert s.cors_origins == ["https://pharma-ui.vercel.app", "http://localhost:5173"]

    s.ensure_directories()
    assert (vol_dir / "uploads").is_dir()
    assert (vol_dir / "processed").is_dir()
    assert (vol_dir / "backups").is_dir()


def test_settings_railway_volume_fallback_and_json_cors(tmp_path: Path, monkeypatch):
    vol_dir = tmp_path / "mounted_vol"
    monkeypatch.delenv("PHARMA_OCR_DATA_DIR", raising=False)
    monkeypatch.setenv("RAILWAY_VOLUME_MOUNT_PATH", str(vol_dir))
    monkeypatch.setenv("PHARMA_OCR_CORS_ORIGINS", '["https://app.vercel.app/","https://custom.example.com"]')

    s = config.Settings()
    assert s.data_dir == vol_dir
    assert s.upload_dir == vol_dir / "uploads"
    assert s.cors_origins == ["https://app.vercel.app", "https://custom.example.com"]


def test_cross_origin_bearer_auth_cors_headers_and_health(tmp_path: Path, monkeypatch):
    login_rate_limiter.reset_all()
    monkeypatch.setattr(config.settings, "data_dir", tmp_path)
    monkeypatch.setattr(config.settings, "database_url", f"sqlite:///{(tmp_path / 'deploy.db').as_posix()}")
    monkeypatch.setattr(config.settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(config.settings, "processed_dir", tmp_path / "processed")
    monkeypatch.setattr(config.settings, "backup_dir", tmp_path / "backups")
    monkeypatch.setattr(config.settings, "cors_origins", ["https://pharma-ui.vercel.app"])
    monkeypatch.setattr(config.settings, "cookie_samesite", "none")
    monkeypatch.setattr(config.settings, "cookie_secure", True)
    config.settings.ensure_directories()

    new_engine = database._create_engine(config.settings.database_url)
    monkeypatch.setattr(database, "engine", new_engine)
    database.SessionLocal.configure(bind=new_engine)
    database.init_db()

    # Update live CORSMiddleware allow_origins on app.middleware_stack if built, or verify root + routes
    try:
        with TestClient(app) as client:
            root_res = client.get("/")
            assert root_res.status_code == 200
            assert root_res.json()["health"] == "/api/health"

            health_res = client.get("/api/health")
            assert health_res.status_code == 200
            h = health_res.json()
            assert h["status"] == "ok"
            assert h["database_connected"] is True
            assert h["storage_writable"] is True

            # Setup admin and verify cookie flags + Bearer token across endpoints (without relying on cookies)
            setup = client.post(
                "/api/auth/setup",
                headers={"X-Forwarded-For": "203.0.113.10", "X-Forwarded-Proto": "https"},
                json={"username": "deploy_admin", "full_name": "Deploy Admin", "password": "Password123"},
            )
            assert setup.status_code == 200
            set_cookie = setup.headers.get("set-cookie", "").lower()
            assert "httponly" in set_cookie
            assert "secure" in set_cookie
            assert "samesite=none" in set_cookie

            token = setup.json()["access_token"]
            client.cookies.clear()

            auth_headers = {"Authorization": f"Bearer {token}"}
            assert client.get("/api/auth/status", headers=auth_headers).json()["authenticated"] is True

            up = client.post(
                "/api/invoices/upload?ocr_mode=adaptive",
                headers=auth_headers,
                files={"file": ("deploy_test.pdf", _sample_pdf(), "application/pdf")},
            )
            assert up.status_code == 200, up.text
            inv_id = up.json()["id"]

            img = client.get(f"/api/invoices/{inv_id}/pages/1", headers=auth_headers)
            assert img.status_code == 200
            assert img.headers["content-type"] == "image/png"

            xlsx = client.get("/api/reports/export/excel", headers=auth_headers)
            assert xlsx.status_code == 200
            assert "pharma_ocr_report.xlsx" in xlsx.headers.get("content-disposition", "")

            bkp = client.get("/api/system/backup", headers=auth_headers)
            assert bkp.status_code == 200
            assert bkp.content.startswith(b"SQLite format 3\x00")
    finally:
        new_engine.dispose()


def test_cors_middleware_preflight_and_expose_headers(tmp_path: Path, monkeypatch):
    import importlib
    from app import main as main_mod

    orig_app = main_mod.app
    orig_engine = database.engine
    monkeypatch.setenv("PHARMA_OCR_DATA_DIR", str(tmp_path / "cors_vol"))
    monkeypatch.setenv("PHARMA_OCR_CORS_ORIGINS", "https://pharma-ui.vercel.app")
    monkeypatch.setenv("PHARMA_OCR_WARMUP_ON_STARTUP", "false")

    new_settings = config.Settings()
    new_settings.ensure_directories()
    monkeypatch.setattr(config, "settings", new_settings)
    new_engine = database._create_engine(new_settings.database_url)
    monkeypatch.setattr(database, "engine", new_engine)
    database.SessionLocal.configure(bind=new_engine)
    reloaded_main = importlib.reload(main_mod)
    try:
        with TestClient(reloaded_main.app) as client:
            preflight = client.options(
                "/api/invoices/upload",
                headers={
                    "Origin": "https://pharma-ui.vercel.app",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "Authorization,Content-Type",
                },
            )
            assert preflight.status_code == 200
            assert preflight.headers.get("access-control-allow-origin") == "https://pharma-ui.vercel.app"
            assert preflight.headers.get("access-control-allow-credentials") == "true"

            health = client.get("/api/health", headers={"Origin": "https://pharma-ui.vercel.app"})
            assert health.status_code == 200
            assert health.headers.get("access-control-allow-origin") == "https://pharma-ui.vercel.app"
            assert "content-disposition" in (health.headers.get("access-control-expose-headers") or "").lower()

            disallowed = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
            assert disallowed.headers.get("access-control-allow-origin") is None
    finally:
        new_engine.dispose()
        database.SessionLocal.configure(bind=orig_engine)
        main_mod.app = orig_app
