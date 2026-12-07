import os
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]  # backend/
DATA_DIR = BASE_DIR / "data"


def _default_data_dir() -> Path:
    env_dir = os.environ.get("PHARMA_OCR_DATA_DIR") or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
    if env_dir and env_dir.strip():
        return Path(env_dir.strip())
    return DATA_DIR


class Settings(BaseSettings):
    app_name: str = "PHARMA OCR"
    app_version: str = "0.1.0"
    data_dir: Path = Field(default_factory=_default_data_dir)
    database_url: str = ""
    upload_dir: Path = DATA_DIR / "uploads"
    processed_dir: Path = DATA_DIR / "processed"
    backup_dir: Path = DATA_DIR / "backups"
    eval_dataset_dir: Path = DATA_DIR / "real_eval"
    max_upload_size_bytes: int = 25 * 1024 * 1024  # 25 MB
    max_pdf_pages: int = 50
    max_image_pixels: int = 40_000_000
    max_preprocess_side: int = 2200
    pdf_render_scale: float = 2.0
    default_ocr_mode: str = "adaptive"  # "rapid" | "adaptive" | "precision"
    ocr_cpu_threads: int = 8
    ocr_recognition_batch_size: int = 1
    allowed_extensions: tuple[str, ...] = (".pdf", ".jpg", ".jpeg", ".png")
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    cors_origin_regex: str | None = None
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_secure: bool | None = None
    trust_proxy_headers: bool = True
    log_level: str = "INFO"
    ocr_timeout_seconds: int = 180
    default_expiry_alert_days: int = 90
    session_ttl_minutes: int = 480
    login_rate_limit_attempts: int = 5
    login_rate_limit_window_seconds: int = 300
    enable_ppstructure: bool = False  # Optional; PaddleOCR + positional table reconstruction is fast and reliable on CPU
    warmup_on_startup: bool = False  # Enable via PHARMA_OCR_WARMUP_ON_STARTUP=true in production

    model_config = SettingsConfigDict(env_prefix="PHARMA_OCR_", extra="ignore")

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                import json

                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(item).strip().rstrip("/") for item in parsed if str(item).strip()]
            return [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
        if isinstance(value, (list, tuple)):
            return [str(item).strip().rstrip("/") for item in value if str(item).strip()]
        return ["http://localhost:5173", "http://127.0.0.1:5173"]

    @field_validator("cors_origin_regex", mode="before")
    @classmethod
    def _clean_optional_regex(cls, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    def model_post_init(self, __context: Any) -> None:
        if "database_url" not in self.model_fields_set or not self.database_url:
            self.database_url = f"sqlite:///{(self.data_dir / 'pharma_ocr.db').as_posix()}"
        if "upload_dir" not in self.model_fields_set:
            self.upload_dir = self.data_dir / "uploads"
        if "processed_dir" not in self.model_fields_set:
            self.processed_dir = self.data_dir / "processed"
        if "backup_dir" not in self.model_fields_set:
            self.backup_dir = self.data_dir / "backups"
        if "eval_dataset_dir" not in self.model_fields_set:
            self.eval_dataset_dir = self.data_dir / "real_eval"

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.processed_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        if self.database_url.startswith("sqlite:///"):
            db_path_str = self.database_url.removeprefix("sqlite:///")
            if db_path_str and db_path_str != ":memory:":
                Path(db_path_str).parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
