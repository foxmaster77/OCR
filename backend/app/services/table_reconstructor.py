from app.services.ocr_engine import OcrBlock


def group_blocks_into_lines(blocks: list[OcrBlock], y_tolerance: float = 12.0) -> list[list[OcrBlock]]:
    """Group bounding-box text blocks into horizontal visual lines in reading order."""
    if not blocks:
        return []

    sorted_blocks = sorted(blocks, key=lambda b: ((b.bbox[1] + b.bbox[3]) / 2.0, b.bbox[0]))
    lines: list[list[OcrBlock]] = []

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
