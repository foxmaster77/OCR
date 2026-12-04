from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pdfplumber


@dataclass
class PdfWordBox:
    text: str
    bbox: list[float]  # [x0, top, x1, bottom] scaled to preview pixels or normalized
    confidence: float = 1.0


@dataclass
class PdfPageExtraction:
    page_number: int
    width: float
    height: float
    raw_text: str
    words: list[PdfWordBox] = field(default_factory=list)
    tables: list[list[list[str | None]]] = field(default_factory=list)
    has_reliable_text: bool = False


def extract_pdf_pages(pdf_path: Path) -> list[PdfPageExtraction]:
    """Extract embedded text, word coordinates, and tables using pdfplumber."""
    pages: list[PdfPageExtraction] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for idx, page in enumerate(pdf.pages, start=1):
            raw_text = (page.extract_text() or "").strip()
            raw_words = page.extract_words(keep_blank_chars=False, use_text_flow=True) or []
            words = [
                PdfWordBox(
                    text=str(w.get("text", "")),
                    bbox=[
                        float(w["x0"]),
                        float(w["top"]),
                        float(w["x1"]),
                        float(w["bottom"]),
                    ],
                )
                for w in raw_words
                if str(w.get("text", "")).strip()
            ]
            tables = page.extract_tables() or []
            alpha_chars = sum(1 for c in raw_text if c.isalnum())
            has_reliable = len(words) >= 8 and alpha_chars >= 25
            pages.append(
                PdfPageExtraction(
                    page_number=idx,
                    width=float(page.width),
                    height=float(page.height),
                    raw_text=raw_text,
                    words=words,
                    tables=tables,
                    has_reliable_text=has_reliable,
                )
            )
    return pages
