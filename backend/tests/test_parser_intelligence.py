from decimal import Decimal
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core import config, database
from app.main import app
from app.services.auth_service import login_rate_limiter
from tests.benchmark_parser import _build_eval_layouts


def _reset_test_env(tmp_path: Path, monkeypatch):
    login_rate_limiter.reset_all()
    test_db = tmp_path / "test_parser.db"
    monkeypatch.setattr(config.settings, "database_url", f"sqlite:///{test_db.as_posix()}")
    monkeypatch.setattr(config.settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(config.settings, "processed_dir", tmp_path / "processed")
    monkeypatch.setattr(config.settings, "enable_ppstructure", False)
    config.settings.ensure_directories()

    new_engine = database._create_engine(config.settings.database_url)
    monkeypatch.setattr(database, "engine", new_engine)
    database.SessionLocal.configure(bind=new_engine)
    database.init_db()


def test_parser_missing_fields_never_fabricated_and_requires_review(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch)
    layouts = {l.layout_id: l for l in _build_eval_layouts()}
    l6 = layouts["L06_missing_fields"]

    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        res = client.post(
            "/api/invoices/upload?run_ocr=true",
            files={"file": (l6.filename, l6.content, l6.mime_type)},
        )
        assert res.status_code == 200
        inv = res.json()
        assert inv["status"] == "NEEDS_REVIEW"
        assert inv["supplier_gstin_raw"] is None
        assert len(inv["items"]) == 2
        assert inv["items"][1]["batch_number"] is None
        warnings = json.loads(inv["validation_warnings_json"])
        codes = {w["code"] for w in warnings}
        assert "MISSING_BATCH_NUMBER" in codes


def test_ambiguous_batch_chars_flagged_without_silent_mutation(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch)
    layouts = {l.layout_id: l for l in _build_eval_layouts()}
    l7 = layouts["L07_ambiguous_batches"]

    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        res = client.post(
            "/api/invoices/upload?run_ocr=true",
            files={"file": (l7.filename, l7.content, l7.mime_type)},
        )
        assert res.status_code == 200
        inv = res.json()
        assert inv["items"][0]["batch_number"] == "B0O1I5S8"
        assert inv["items"][1]["batch_number"] == "O10I2S5B8"
        ev0 = json.loads(inv["items"][0]["evidence_json"])
        assert set(ev0["confidence_breakdown"]["ambiguous_batch_chars"]) == {"0", "1", "5", "8", "B", "I", "O", "S"}


def test_multiline_reconstruction_and_indian_currency_decimal(tmp_path: Path, monkeypatch):
    _reset_test_env(tmp_path, monkeypatch)
    layouts = {l.layout_id: l for l in _build_eval_layouts()}
    l4 = layouts["L04_multiline_product"]
    l9 = layouts["L09_indian_currency_roundoff"]

    with TestClient(app) as client:
        assert client.post(
            "/api/auth/setup",
            json={"username": "admin_test", "full_name": "Admin", "password": "Password123"},
        ).status_code == 200
        r4 = client.post("/api/invoices/upload?run_ocr=true", files={"file": (l4.filename, l4.content, l4.mime_type)})
        assert r4.status_code == 200
        d4 = r4.json()
        assert d4["items"][0]["product_name"] == "Amoxicillin & Clavulanate Potassium IP 625mg"
        assert d4["items"][0]["manufacturer"] == "Cipla Ltd"

        r9 = client.post("/api/invoices/upload?run_ocr=true", files={"file": (l9.filename, l9.content, l9.mime_type)})
        assert r9.status_code == 200
        d9 = r9.json()
        assert Decimal(d9["taxable_amount"]) == Decimal("124500.00")
        assert Decimal(d9["round_off"]) == Decimal("-0.42")
        assert Decimal(d9["grand_total"]) == Decimal("139439.58")
