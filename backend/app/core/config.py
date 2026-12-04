from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]  # backend/
DATA_DIR = BASE_DIR / "data"


class Settings(BaseSettings):
    app_name: str = "PHARMA OCR"
    app_version: str = "0.1.0"
    database_url: str = f"sqlite:///{(DATA_DIR / 'pharma_ocr.db').as_posix()}"
    upload_dir: Path = DATA_DIR / "uploads"
    processed_dir: Path = DATA_DIR / "processed"
    backup_dir: Path = DATA_DIR / "backups"
    max_upload_size_bytes: int = 25 * 1024 * 1024  # 25 MB
    allowed_extensions: tuple[str, ...] = (".pdf", ".jpg", ".jpeg", ".png")
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    ocr_timeout_seconds: int = 180
    default_expiry_alert_days: int = 90
    enable_ppstructure: bool = False  # Optional; PaddleOCR + positional table reconstruction is fast and reliable on CPU
    warmup_on_startup: bool = False  # Enable via PHARMA_OCR_WARMUP_ON_STARTUP=true in production start.ps1

    model_config = SettingsConfigDict(env_prefix="PHARMA_OCR_", extra="ignore")

    def ensure_directories(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.processed_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
