from typing import Any
from bs4 import BeautifulSoup


HEADER_KEYWORDS = (
    "product",
    "item",
    "description",
    "particular",
    "batch",
    "b.no",
    "exp",
    "expiry",
    "hsn",
    "qty",
    "quantity",
    "free",
    "mrp",
    "rate",
    "amount",
    "gst",
    "disc",
)

FOOTER_STOP_WORDS = (
    "taxable",
    "grand total",
    "net payable",
    "sub total",
    "subtotal",
    "cgst",
    "sgst",
    "igst",
    "round off",
    "terms & conditions",
    "authorized signatory",
)


def group_blocks_into_lines(blocks: list[Any], y_tolerance: float | None = None) -> list[list[Any]]:
    """Group bounding-box text blocks into horizontal visual lines in reading order."""
    if not blocks:
        return []

    if y_tolerance is None:
        heights = [max(4.0, b.bbox[3] - b.bbox[1]) for b in blocks]
        heights.sort()
        median_h = heights[len(heights) // 2]
        y_tolerance = max(8.0, median_h * 0.55)

    sorted_blocks = sorted(blocks, key=lambda b: ((b.bbox[1] + b.bbox[3]) / 2.0, b.bbox[0]))
    lines: list[list[Any]] = []

    for block in sorted_blocks:
        y_center = (block.bbox[1] + block.bbox[3]) / 2.0
        if not lines:
            lines.append([block])
            continue

        prev_line = lines[-1]
        prev_y = sum((b.bbox[1] + b.bbox[3]) / 2.0 for b in prev_line) / len(prev_line)
        if abs(y_center - prev_y) <= y_tolerance:
            prev_line.append(block)
        else:
            lines.append([block])

    for line in lines:
        line.sort(key=lambda b: b.bbox[0])

    return lines


def reconstruct_reading_order_text(blocks: list[Any]) -> str:
    """Reconstruct natural top-to-bottom, left-to-right text from OCR blocks."""
    lines = group_blocks_into_lines(blocks)
    return "\n".join("  ".join(b.text for b in line) for line in lines)


def reconstruct_tables_from_blocks(blocks: list[Any]) -> list[list[list[str | None]]]:
    """
    Reconstruct pharmacy invoice product tables from positional OCR bounding boxes.
    Detects the header line and aligns subsequent rows by column X-intervals.
    """
    lines = group_blocks_into_lines(blocks)
    if len(lines) < 2:
        return []

    header_idx: int | None = None
    best_hits = 0
    for idx, line in enumerate(lines):
        line_lower = " ".join(b.text.lower() for b in line)
        hits = sum(1 for kw in HEADER_KEYWORDS if kw in line_lower)
        if hits >= 3 and len(line) >= 3 and hits > best_hits:
            best_hits = hits
            header_idx = idx

    if header_idx is None:
        return []

    header_line = lines[header_idx]
    col_centers = [((b.bbox[0] + b.bbox[2]) / 2.0) for b in header_line]
    table_rows: list[list[str | None]] = [[b.text.strip() for b in header_line]]

    for line in lines[header_idx + 1 :]:
        joined_lower = " ".join(b.text.lower() for b in line)
        if any(stop in joined_lower for stop in FOOTER_STOP_WORDS):
            break

        # Skip tiny isolated noise lines
        if len(line) == 1 and len(line[0].text.strip()) <= 2:
            continue

        row_cells: list[list[str]] = [[] for _ in col_centers]
        for block in line:
            bx = (block.bbox[0] + block.bbox[2]) / 2.0
            nearest_col = min(range(len(col_centers)), key=lambda ci: abs(col_centers[ci] - bx))
            row_cells[nearest_col].append(block.text.strip())

        formatted_row: list[str | None] = [
            " ".join(parts).strip() if parts else None for parts in row_cells
        ]
        non_empty = sum(1 for cell in formatted_row if cell)
        if non_empty >= 2:
            table_rows.append(formatted_row)

    return [table_rows] if len(table_rows) >= 2 else []


def parse_html_table(html: str) -> list[list[str | None]]:
    """Parse an HTML <table> emitted by PP-StructureV3 into a normalized 2D list."""
    soup = BeautifulSoup(html, "html.parser")
    rows: list[list[str | None]] = []
    for tr in soup.find_all("tr"):
        cells: list[str | None] = []
        for td in tr.find_all(["th", "td"]):
            txt = " ".join(td.get_text(" ", strip=True).split())
            cells.append(txt if txt else None)
        if any(cells):
            rows.append(cells)
    return rows
