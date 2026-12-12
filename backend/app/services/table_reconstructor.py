from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup


HEADER_KEYWORDS = (
    "product",
    "item",
    "description",
    "particular",
    "medicine",
    "drug",
    "batch",
    "b.no",
    "bno",
    "lot",
    "exp",
    "expiry",
    "hsn",
    "qty",
    "qnty",
    "quantity",
    "free",
    "f.qty",
    "scheme",
    "mrp",
    "rate",
    "ptr",
    "pts",
    "amount",
    "amt",
    "value",
    "gst",
    "tax",
    "disc",
    "pack",
    "mfg",
)

FOOTER_STOP_WORDS = (
    "taxable",
    "grand total",
    "net payable",
    "net amount payable",
    "sub total",
    "subtotal",
    "cgst",
    "sgst",
    "igst",
    "round off",
    "rounding",
    "terms & conditions",
    "authorized signatory",
    "amount in words",
    "bank details",
    "billing notes",
    "payable amount",
    "gross amount",
    "net amt",
)


@dataclass
class TableCellData:
    text: str | None
    bbox: list[float] | None = None
    ocr_confidence: float | None = None
    page_number: int = 1


@dataclass
class ReconstructedTable:
    page_number: int
    headers: list[str]
    header_bboxes: list[list[float] | None]
    col_intervals: list[tuple[float, float]]
    rows: list[list[TableCellData]] = field(default_factory=list)


def _lbox(block: Any) -> list[float]:
    lb = getattr(block, "layout_bbox", None)
    return lb if lb is not None else block.bbox


def group_blocks_into_lines(blocks: list[Any], y_tolerance: float | None = None) -> list[list[Any]]:
    """Group bounding-box text blocks into horizontal visual lines in reading order."""
    if not blocks:
        return []

    if y_tolerance is None:
        heights = [max(4.0, _lbox(b)[3] - _lbox(b)[1]) for b in blocks]
        heights.sort()
        median_h = heights[len(heights) // 2]
        y_tolerance = max(6.0, median_h * 0.58)

    sorted_blocks = sorted(blocks, key=lambda b: ((_lbox(b)[1] + _lbox(b)[3]) / 2.0, _lbox(b)[0]))
    lines: list[list[Any]] = []

    for block in sorted_blocks:
        lb = _lbox(block)
        y_center = (lb[1] + lb[3]) / 2.0
        if not lines:
            lines.append([block])
            continue

        prev_line = lines[-1]
        prev_y = sum((_lbox(b)[1] + _lbox(b)[3]) / 2.0 for b in prev_line) / len(prev_line)
        if abs(y_center - prev_y) <= y_tolerance:
            prev_line.append(block)
        else:
            lines.append([block])

    for line in lines:
        line.sort(key=lambda b: _lbox(b)[0])

    return lines


MULTIWORD_HEADER_SECOND_WORDS = {
    "no", "no.", "number", "name", "date", "dt", "dt.", "size", "qty", "rate",
    "amount", "amt", "code", "value", "price", "%",
}
STANDALONE_COL_HEADS = {
    "product", "particulars", "description", "item", "hsn", "batch", "lot",
    "exp", "expiry", "qty", "qnty", "quantity", "free", "scheme", "bonus",
    "mrp", "rate", "ptr", "pts", "disc", "disc%", "discount", "gst", "gst%",
    "tax", "tax%", "amount", "amt", "value", "pack", "mfg", "mfr",
}


def merge_horizontal_phrases(line: list[Any], gap_factor: float = 1.15, header_mode: bool = False) -> list[Any]:
    """
    Merge horizontally adjacent word blocks on the same line (e.g. 'Lot' + 'No' -> 'Lot No',
    'Invoice' + 'No:' + 'AMC-26-901' -> 'Invoice No: AMC-26-901') while preserving column gaps.
    In header_mode, avoids merging two independent column headers (e.g. 'Scheme' + 'Rate').
    """
    if len(line) <= 1:
        return list(line)

    from dataclasses import replace

    heights = [max(4.0, _lbox(b)[3] - _lbox(b)[1]) for b in line]
    heights.sort()
    median_h = heights[len(heights) // 2]
    max_gap = max(6.0, median_h * gap_factor)

    merged: list[Any] = [line[0]]
    for blk in line[1:]:
        prev = merged[-1]
        prev_lb = _lbox(prev)
        cur_lb = _lbox(blk)
        gap = cur_lb[0] - prev_lb[2]
        should_merge = gap <= max_gap
        if should_merge and header_mode:
            p_low = prev.text.strip().lower().rstrip(".:")
            c_low = blk.text.strip().lower()
            # Never merge two distinct column heads unless second word is a modifier (No/Name/Date/Amount/Qty)
            if p_low in STANDALONE_COL_HEADS and c_low in STANDALONE_COL_HEADS and c_low not in MULTIWORD_HEADER_SECOND_WORDS:
                should_merge = False
            if c_low in {"qty", "quantity"} and p_low in {"exp", "expiry", "batch", "pack", "hsn", "mrp", "mfg"}:
                should_merge = False
            # Also don't merge 'Scheme' + 'Rate' or 'Qty' + 'Rate'
            if p_low in {"scheme", "free", "bonus", "qty", "mrp", "hsn", "batch", "exp", "expiry"} and c_low == "rate":
                should_merge = False
        if should_merge:
            new_text = f"{prev.text.strip()} {blk.text.strip()}".strip()
            new_bbox = _merge_bbox([prev.bbox, blk.bbox]) or list(prev.bbox)
            new_lbox = _merge_bbox([prev_lb, cur_lb]) if (getattr(prev, "layout_bbox", None) or getattr(blk, "layout_bbox", None)) else None
            confs = [c for c in (prev.confidence, blk.confidence) if c is not None]
            new_conf = round(sum(confs) / len(confs), 4) if confs else None
            merged[-1] = replace(prev, text=new_text, bbox=new_bbox, confidence=new_conf, layout_bbox=new_lbox)
        else:
            merged.append(blk)
    return merged


def reconstruct_reading_order_text(blocks: list[Any]) -> str:
    """Reconstruct natural top-to-bottom, left-to-right text from OCR blocks."""
    lines = group_blocks_into_lines(blocks)
    return "\n".join("  ".join(b.text for b in line) for line in lines)


def _is_header_line(
    line: list[Any], extra_header_keywords: set[str] | None = None
) -> tuple[bool, int]:
    joined = " ".join(b.text.lower() for b in line)
    if any(stop in joined for stop in ("invoice no", "gstin", "grand total", "taxable")):
        # Avoid mistaking top metadata lines that happen to say "Date" or "Tax" for table header
        all_kws = set(HEADER_KEYWORDS) | (extra_header_keywords or set())
        if not any(kw in joined for kw in ("batch", "b.no", "qty", "mrp", "hsn", "product", "particular")) and not (
            extra_header_keywords and any(kw in joined for kw in extra_header_keywords)
        ):
            return False, 0

    hits = 0
    for kw in HEADER_KEYWORDS:
        if kw in joined:
            hits += 1
    if extra_header_keywords:
        for kw in extra_header_keywords:
            if kw and kw not in HEADER_KEYWORDS and kw in joined:
                hits += 1
    return (hits >= 3 and len(line) >= 3), hits


def _compute_col_intervals(header_line: list[Any], page_width: float) -> list[tuple[float, float]]:
    """Compute non-overlapping X intervals [left, right] accommodating variable column widths."""
    n = len(header_line)
    if n == 0:
        return []
    if n == 1:
        return [(0.0, max(page_width, _lbox(header_line[0])[2] + 50.0))]

    centers = [((_lbox(b)[0] + _lbox(b)[2]) / 2.0) for b in header_line]
    intervals: list[tuple[float, float]] = []
    for idx in range(n):
        if idx == 0:
            left = 0.0
        else:
            prev_lb = _lbox(header_line[idx - 1])
            cur_lb = _lbox(header_line[idx])
            gap_mid = (prev_lb[2] + cur_lb[0]) / 2.0
            center_mid = (centers[idx - 1] + centers[idx]) / 2.0
            left = min(gap_mid, center_mid) if cur_lb[0] > prev_lb[2] else center_mid

        if idx == n - 1:
            right = max(page_width, _lbox(header_line[idx])[2] + 80.0)
        else:
            cur_lb = _lbox(header_line[idx])
            nxt_lb = _lbox(header_line[idx + 1])
            gap_mid = (cur_lb[2] + nxt_lb[0]) / 2.0
            center_mid = (centers[idx] + centers[idx + 1]) / 2.0
            right = min(gap_mid, center_mid) if nxt_lb[0] > cur_lb[2] else center_mid
            # Product / description columns are left-aligned and often much wider than their short header label
            cur_txt = header_line[idx].text.strip().lower()
            is_product_col = any(k in cur_txt for k in ("product", "particular", "description", "item")) or (
                idx == 0 and (nxt_lb[0] - cur_lb[2] > 90.0)
            )
            if is_product_col and nxt_lb[0] - cur_lb[2] > 40.0:
                right = max(right, nxt_lb[0] - 12.0)

        intervals.append((left, right))
    return intervals


def _assign_block_to_column(block: Any, col_intervals: list[tuple[float, float]]) -> int:
    """Assign a text block to the column with maximum horizontal overlap (or nearest interval)."""
    bx0, _, bx1, _ = _lbox(block)
    best_col = 0
    best_overlap = -1.0
    for idx, (cx0, cx1) in enumerate(col_intervals):
        overlap = min(bx1, cx1) - max(bx0, cx0)
        if overlap > best_overlap:
            best_overlap = overlap
            best_col = idx

    if best_overlap > 0:
        return best_col

    b_center = (bx0 + bx1) / 2.0
    return min(
        range(len(col_intervals)),
        key=lambda i: abs(((col_intervals[i][0] + col_intervals[i][1]) / 2.0) - b_center),
    )


def _merge_bbox(boxes: list[list[float] | None]) -> list[float] | None:
    valid = [b for b in boxes if b is not None]
    if not valid:
        return None
    return [
        round(min(b[0] for b in valid), 2),
        round(min(b[1] for b in valid), 2),
        round(max(b[2] for b in valid), 2),
        round(max(b[3] for b in valid), 2),
    ]


def _is_footer_line(line: list[Any]) -> bool:
    joined_lower = " ".join(b.text.lower() for b in line)
    return any(stop in joined_lower for stop in FOOTER_STOP_WORDS)


def reconstruct_page_tables_rich(
    blocks: list[Any],
    page_number: int = 1,
    page_width: float = 1500.0,
    inherited_headers: list[str] | None = None,
    inherited_intervals: list[tuple[float, float]] | None = None,
    extra_header_keywords: set[str] | None = None,
) -> list[ReconstructedTable]:
    """
    Reconstruct bordered or borderless invoice tables using spatial X-intervals & adaptive Y lines.
    Supports continuation pages when `inherited_headers` and `inherited_intervals` are provided.
    """
    lines = group_blocks_into_lines(blocks)
    if not lines:
        return []

    header_idx: int | None = None
    best_hits = 0
    for idx, line in enumerate(lines):
        ok, hits = _is_header_line(line, extra_header_keywords=extra_header_keywords)
        if ok and hits > best_hits:
            best_hits = hits
            header_idx = idx

    if header_idx is not None:
        header_line = merge_horizontal_phrases(lines[header_idx], header_mode=True)
        headers = [b.text.strip() for b in header_line]
        header_bboxes = [list(b.bbox) for b in header_line]
        col_intervals = _compute_col_intervals(header_line, page_width)
        body_lines = lines[header_idx + 1 :]
        # Fold a second header row (EXP / DATE, GST / RATE, TOTAL / AMT)
        # only when multiple aligned modifiers agree and no data is present.
        if body_lines and len(body_lines[0]) >= 2:
            modifiers = body_lines[0]
            indices = [_assign_block_to_column(b, col_intervals) for b in modifiers]
            if len(set(indices)) == len(indices) and all(
                b.text.strip().lower().rstrip(".") in MULTIWORD_HEADER_SECOND_WORDS | {"unit"}
                for b in modifiers
            ):
                for idx, block in zip(indices, modifiers):
                    headers[idx] += " " + block.text.strip()
                    header_bboxes[idx] = _merge_bbox([header_bboxes[idx], block.bbox])
                body_lines = body_lines[1:]
    elif inherited_headers and inherited_intervals:
        headers = list(inherited_headers)
        header_bboxes = [None for _ in headers]
        col_intervals = list(inherited_intervals)
        body_lines = lines
    else:
        return []

    rows: list[list[TableCellData]] = []
    for line in body_lines:
        if _is_footer_line(line):
            break

        # Skip repeated page headers mid-document
        is_hdr, _ = _is_header_line(line, extra_header_keywords=extra_header_keywords)
        if is_hdr:
            continue

        if len(line) == 1 and len(line[0].text.strip()) <= 1:
            continue

        # Assign before joining words so neighbouring numeric cells stay separate.
        buckets: list[list[Any]] = [[] for _ in col_intervals]
        for block in line:
            col_idx = _assign_block_to_column(block, col_intervals)
            buckets[col_idx].append(block)

        row_cells: list[TableCellData] = []
        non_empty = 0
        for bucket in buckets:
            if not bucket:
                row_cells.append(TableCellData(text=None, page_number=page_number))
            else:
                bucket.sort(key=lambda b: b.bbox[0])
                txt = " ".join(b.text.strip() for b in bucket if b.text.strip()).strip()
                confs = [float(b.confidence) for b in bucket if b.confidence is not None]
                avg_conf = round(sum(confs) / len(confs), 4) if confs else None
                row_cells.append(
                    TableCellData(
                        text=txt or None,
                        bbox=_merge_bbox([b.bbox for b in bucket]),
                        ocr_confidence=avg_conf,
                        page_number=page_number,
                    )
                )
                if txt:
                    non_empty += 1

        # Keep single-column continuation lines (e.g., wrapped product name or Mfg line)
        # as long as we already have at least one data row
        if non_empty >= 2 or (non_empty == 1 and rows):
            rows.append(row_cells)

    if not rows:
        return []

    return [
        ReconstructedTable(
            page_number=page_number,
            headers=headers,
            header_bboxes=header_bboxes,
            col_intervals=col_intervals,
            rows=rows,
        )
    ]


def reconstruct_tables_from_blocks(blocks: list[Any]) -> list[list[list[str | None]]]:
    """Backward-compatible 2D string table representation for OCR output snapshots."""
    rich_tables = reconstruct_page_tables_rich(blocks)
    out: list[list[list[str | None]]] = []
    for tbl in rich_tables:
        grid: list[list[str | None]] = [list(tbl.headers)]
        for row in tbl.rows:
            grid.append([cell.text for cell in row])
        if len(grid) >= 2:
            out.append(grid)
    return out


def merge_multipage_tables(
    pages: list[Any],
    extra_header_keywords: set[str] | None = None,
) -> ReconstructedTable | None:
    """
    Merge tables across multi-page documents:
    - Handles repeated table headers on subsequent pages
    - Handles headerless continuation pages by inheriting page 1 column intervals
    """
    merged: ReconstructedTable | None = None

    for page in pages:
        blocks = getattr(page, "blocks", []) or []
        page_num = getattr(page, "page_number", 1)
        page_w = float(getattr(page, "width", 1500) or 1500)

        inherited_headers = merged.headers if merged else None
        inherited_intervals = merged.col_intervals if merged else None

        rich_tables = reconstruct_page_tables_rich(
            blocks=blocks,
            page_number=page_num,
            page_width=page_w,
            inherited_headers=inherited_headers,
            inherited_intervals=inherited_intervals,
            extra_header_keywords=extra_header_keywords,
        )
        if not rich_tables:
            continue

        tbl = rich_tables[0]
        if merged is None:
            merged = tbl
        elif len(tbl.headers) == len(merged.headers):
            merged.rows.extend(tbl.rows)
        else:
            # Re-project rows into merged column count by X-center if header column count differs
            for row in tbl.rows:
                reprojected = [TableCellData(text=None, page_number=page_num) for _ in merged.col_intervals]
                for cell in row:
                    if not cell.text or not cell.bbox:
                        continue
                    cx = (cell.bbox[0] + cell.bbox[2]) / 2.0
                    target_idx = min(
                        range(len(merged.col_intervals)),
                        key=lambda i: abs(((merged.col_intervals[i][0] + merged.col_intervals[i][1]) / 2.0) - cx),
                    )
                    existing = reprojected[target_idx]
                    if existing.text:
                        existing.text = f"{existing.text} {cell.text}"
                        existing.bbox = _merge_bbox([existing.bbox, cell.bbox])
                    else:
                        reprojected[target_idx] = cell
                if any(c.text for c in reprojected):
                    merged.rows.append(reprojected)

    return merged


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
