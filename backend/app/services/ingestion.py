from contextlib import closing
import hashlib
from math import ceil
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pypdfium2 as pdfium
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings


MAGIC_SIGNATURES = {
    ".pdf": (b"%PDF",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
}


class IngestionError(ValueError):
    """Raised when an uploaded file fails validation or rendering."""


@dataclass
class IngestedDocument:
    file_hash: str
    original_filename: str
    stored_path: Path
    mime_type: str
    extension: str
    page_count: int
    page_image_paths: list[Path]


def compute_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def validate_upload(filename: str, content: bytes, content_type: str | None) -> tuple[str, str]:
    if not filename:
        raise IngestionError("Filename is required.")
    ext = Path(filename).suffix.lower()
    if ext not in settings.allowed_extensions:
        raise IngestionError(f"Unsupported file format '{ext}'. Allowed: PDF, JPG, JPEG, PNG.")
    if not content:
        raise IngestionError("Uploaded file is empty.")
    if len(content) > settings.max_upload_size_bytes:
        raise IngestionError("File exceeds maximum allowed size of 25 MB.")

    signatures = MAGIC_SIGNATURES[ext]
    if not any(content.startswith(sig) for sig in signatures):
        raise IngestionError(f"File contents do not match expected {ext} signature (possible corruption).")

    mime_map = {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
    }
    return ext, content_type or mime_map[ext]


def save_uploaded_file(filename: str, content: bytes, ext: str) -> Path:
    settings.ensure_directories()
    safe_stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in Path(filename).stem)[:60] or "invoice"
    target = settings.upload_dir / f"{uuid4().hex[:12]}_{safe_stem}{ext}"
    target.write_bytes(content)
    return target


def render_document_pages(stored_path: Path, ext: str, invoice_id: int) -> list[Path]:
    """Render each page of a PDF or image to PNG for preview and OCR."""
    output_dir = settings.processed_dir / str(invoice_id)
    output_dir.mkdir(parents=True, exist_ok=True)
    rendered_paths: list[Path] = []

    if ext == ".pdf":
        try:
            pdf = pdfium.PdfDocument(str(stored_path))
        except Exception as exc:
            raise IngestionError(f"Unable to open PDF document: {exc}") from exc

        with closing(pdf):
            total = len(pdf)
            if total == 0:
                raise IngestionError("PDF contains zero pages.")
            if total > settings.max_pdf_pages:
                raise IngestionError(
                    f"PDF exceeds configured page limit ({total} > {settings.max_pdf_pages} pages)."
                )

            for idx in range(total):
                with closing(pdf[idx]) as page:
                    width, height = page.get_size()
                    pixels = ceil(width * settings.pdf_render_scale) * ceil(height * settings.pdf_render_scale)
                    if pixels > settings.max_image_pixels:
                        raise IngestionError(f"PDF page {idx + 1} exceeds the rendered pixel limit.")
                    with closing(page.render(scale=settings.pdf_render_scale)) as bitmap:
                        with bitmap.to_pil() as pil_image:
                            page_path = output_dir / f"page_{idx + 1}.png"
                            pil_image.save(page_path, format="PNG")
                            rendered_paths.append(page_path)
    else:
        try:
            with Image.open(stored_path) as img:
                if img.width * img.height > settings.max_image_pixels:
                    raise IngestionError(
                        f"Image resolution ({img.width}x{img.height}) exceeds configured pixel limit."
                    )
                page_path = output_dir / "page_1.png"
                with ImageOps.exif_transpose(img).convert("RGB") as normalized:
                    normalized.save(page_path, format="PNG")
                rendered_paths.append(page_path)
        except IngestionError:
            raise
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise IngestionError(f"Corrupted or unreadable image file: {exc}") from exc

    return rendered_paths
