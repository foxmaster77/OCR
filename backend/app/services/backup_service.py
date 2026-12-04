from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tempfile

from app.core import database
from app.core.config import settings


class BackupError(ValueError):
    """Raised when SQLite backup creation or restoration fails integrity validation."""


def get_active_sqlite_path() -> Path:
    db_file = database.engine.url.database
    if not db_file or db_file == ":memory:":
        raise BackupError("Active database is not a file-backed SQLite database.")
    return Path(db_file)


def create_sqlite_backup(save_copy: bool = True) -> tuple[bytes, str]:
    """Create a WAL-consistent online SQLite snapshot using sqlite3.Connection.backup()."""
    settings.ensure_directories()
    src_path = get_active_sqlite_path()
    if not src_path.exists():
        raise BackupError("Active SQLite database file does not exist.")

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"pharma_ocr_backup_{ts}.db"

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
        tmp_backup = Path(tmp_dir) / filename
        with closing(sqlite3.connect(str(src_path))) as src_conn, closing(sqlite3.connect(str(tmp_backup))) as dst_conn:
            src_conn.backup(dst_conn)
        data = tmp_backup.read_bytes()

    if save_copy:
        (settings.backup_dir / filename).write_bytes(data)

    return data, filename


def restore_sqlite_backup(db_bytes: bytes) -> dict:
    """
    Validate an uploaded SQLite database snapshot, store a pre-restore safety backup,
    restore atomically into the active database file, and ensure current schema compatibility.
    """
    if len(db_bytes) < 100 or not db_bytes.startswith(b"SQLite format 3\x00"):
        raise BackupError("Uploaded file is not a valid SQLite 3 database.")

    settings.ensure_directories()
    active_path = get_active_sqlite_path()

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
        candidate_path = Path(tmp_dir) / "candidate.db"
        candidate_path.write_bytes(db_bytes)

        try:
            with closing(sqlite3.connect(str(candidate_path))) as cand_conn:
                integrity = cand_conn.execute("PRAGMA integrity_check;").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise BackupError("Backup database failed SQLite integrity_check.")
                tables = {
                    row[0]
                    for row in cand_conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table';"
                    ).fetchall()
                }
        except sqlite3.DatabaseError as exc:
            raise BackupError(f"Invalid or corrupted SQLite database: {exc}") from exc

        required_tables = {"invoices", "invoice_items", "inventory_items", "audit_logs"}
        missing = required_tables - tables
        if missing:
            raise BackupError(f"Backup is missing required PHARMA OCR table(s): {', '.join(sorted(missing))}")

        pre_restore_name: str | None = None
        if active_path.exists():
            _, pre_restore_name = create_sqlite_backup(save_copy=True)

        # Dispose SQLAlchemy pool before overwriting the active SQLite file
        database.engine.dispose()

        with closing(sqlite3.connect(str(candidate_path))) as src_conn, closing(sqlite3.connect(str(active_path))) as dst_conn:
            src_conn.backup(dst_conn)

    # Ensure any newer Prompt 8 tables exist cleanly after restoring an older snapshot
    database.init_db()

    with closing(sqlite3.connect(str(active_path))) as check_conn:
        inv_cnt = check_conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
        stock_cnt = check_conn.execute("SELECT COUNT(*) FROM inventory_items").fetchone()[0]
        audit_cnt = check_conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]

    return {
        "status": "restored",
        "pre_restore_backup": pre_restore_name,
        "invoices_count": int(inv_cnt),
        "inventory_count": int(stock_cnt),
        "audit_logs_count": int(audit_cnt),
    }


def list_backups() -> list[Path]:
    settings.ensure_directories()
    return sorted(settings.backup_dir.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
