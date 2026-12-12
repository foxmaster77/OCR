from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
from typing import Any

from app.services.ocr_engine import DocumentOcrOutput
from app.services.table_reconstructor import (
    ReconstructedTable,
    group_blocks_into_lines,
    merge_horizontal_phrases,
    merge_multipage_tables,
)


GSTIN_REGEX = re.compile(r"\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
AMBIGUOUS_BATCH_CHARS = set("O0I1S5B8")

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}


@dataclass
class SupplierTemplate:
    template_id: str
    name_keywords: tuple[str, ...] = ()
    gstin_prefixes: tuple[str, ...] = ()
    date_order: str = "DMY"
    tax_inclusive_line_amount: bool = False
    default_rate_type: str = "RATE"
    column_overrides: dict[str, str] = field(default_factory=dict)


DEFAULT_TEMPLATES: list[SupplierTemplate] = [
    SupplierTemplate(
        template_id="medlife_healthcare",
        name_keywords=("MEDLIFE",),
        date_order="DMY",
        tax_inclusive_line_amount=False,
        default_rate_type="RATE",
    ),
    SupplierTemplate(
        template_id="sunrise_pharma",
        name_keywords=("SUNRISE PHARMA",),
        date_order="DMY",
        tax_inclusive_line_amount=False,
        default_rate_type="PTR",
    ),
    SupplierTemplate(
        template_id="generic_indian_gst",
        name_keywords=(),
        date_order="DMY",
        tax_inclusive_line_amount=False,
        default_rate_type="RATE",
    ),
]


def load_supplier_templates(custom_path: Path | None = None) -> list[SupplierTemplate]:
    templates = list(DEFAULT_TEMPLATES[:-1])
    if custom_path and custom_path.exists():
        try:
            raw = json.loads(custom_path.read_text(encoding="utf-8"))
            for entry in raw:
                templates.append(
                    SupplierTemplate(
                        template_id=str(entry["template_id"]),
                        name_keywords=tuple(entry.get("name_keywords", [])),
                        gstin_prefixes=tuple(entry.get("gstin_prefixes", [])),
                        date_order=entry.get("date_order", "DMY"),
                        tax_inclusive_line_amount=bool(entry.get("tax_inclusive_line_amount", False)),
                        default_rate_type=entry.get("default_rate_type", "RATE"),
                        column_overrides=dict(entry.get("column_overrides", {})),
                    )
                )
        except Exception:
            pass
    templates.append(DEFAULT_TEMPLATES[-1])
    return templates


def match_supplier_template(
    supplier_name: str | None, supplier_gstin: str | None, templates: list[SupplierTemplate]
) -> SupplierTemplate:
    name_u = (supplier_name or "").upper()
    gstin_u = (supplier_gstin or "").upper()
    for tpl in templates:
        if gstin_u and any(gstin_u.startswith(p.upper()) for p in tpl.gstin_prefixes):
            return tpl
        if name_u and any(kw.upper() in name_u for kw in tpl.name_keywords):
            return tpl
    return templates[-1]


@dataclass
class ParsedInvoiceItem:
    row_index: int
    product_name: str | None = None
    manufacturer: str | None = None
    hsn_code: str | None = None
    batch_number: str | None = None
    mfg_date: str | None = None
    expiry_date: str | None = None
    expiry_precision: str | None = None
    pack_size: str | None = None
    quantity: Decimal | None = None
    free_quantity: Decimal | None = None
    mrp: Decimal | None = None
    purchase_rate: Decimal | None = None
    discount_percent: Decimal | None = None
    tax_percent: Decimal | None = None
    line_amount: Decimal | None = None
    confidence: float | None = None
    raw_row_text: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedInvoiceData:
    invoice_number: str | None = None
    invoice_date: date | None = None
    po_number: str | None = None
    supplier_name: str | None = None
    supplier_gstin: str | None = None
    supplier_address: str | None = None
    payment_details: str | None = None
    taxable_amount: Decimal | None = None
    cgst_amount: Decimal | None = None
    sgst_amount: Decimal | None = None
    igst_amount: Decimal | None = None
    discount_amount: Decimal | None = None
    round_off: Decimal | None = None
    grand_total: Decimal | None = None
    items: list[ParsedInvoiceItem] = field(default_factory=list)
    header_evidence: dict[str, Any] = field(default_factory=dict)


def parse_indian_decimal(raw: str | None) -> Decimal | None:
    if not raw:
        return None
    s = str(raw).strip()
    s = re.sub(r"(?i)(?:rs\.?|inr|₹)", "", s).strip()
    s = s.replace("%", "").replace(",", "").strip()
    trailing_neg = False
    if s.endswith("-"):
        trailing_neg = True
        s = s[:-1].strip()
    if s.startswith("+"):
        s = s[1:].strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    val_str = m.group(0)
    if trailing_neg and not val_str.startswith("-"):
        val_str = "-" + val_str
    try:
        return Decimal(val_str)
    except InvalidOperation:
        return None


def parse_invoice_date(raw: str | None, date_order: str = "DMY") -> tuple[date | None, bool]:
    """Parse common Indian & ISO invoice date strings; returns (date, is_ambiguous)."""
    if not raw:
        return None, False
    s = re.sub(r"\s*([./-])\s*", r"\1", " ".join(str(raw).strip().split()))

    # ISO YYYY-MM-DD or YYYY/MM/DD
    m_iso = re.search(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b", s)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))), False
        except ValueError:
            pass

    # DD-MMM-YYYY or DD MMM YYYY or DD-MMM-YY
    m_mon = re.search(r"\b(\d{1,2})[\s\-/]([A-Za-z]{3,4})[\s\-/](\d{2,4})\b", s)
    if m_mon:
        day = int(m_mon.group(1))
        mon = MONTH_MAP.get(m_mon.group(2).lower())
        yr = int(m_mon.group(3))
        if yr < 100:
            yr += 2000
        if mon:
            try:
                return date(yr, mon, day), False
            except ValueError:
                pass

    # Numeric DD/MM/YYYY or DD-MM-YYYY or MM/DD/YYYY
    m_num = re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b", s)
    if m_num:
        a, b, yr = int(m_num.group(1)), int(m_num.group(2)), int(m_num.group(3))
        if yr < 100:
            yr += 2000
        ambiguous = (1 <= a <= 12) and (1 <= b <= 12) and (a != b)
        day, mon = (b, a) if date_order == "MDY" and b > 12 else (a, b)
        if date_order == "MDY" and 1 <= a <= 12 and 1 <= b <= 31:
            mon, day = a, b
        elif a > 12:
            day, mon = a, b
        elif b > 12:
            mon, day = a, b
        try:
            return date(yr, mon, day), ambiguous
        except ValueError:
            # Flip if invalid
            try:
                return date(yr, day, mon), True
            except ValueError:
                return None, False

    return None, False


def parse_expiry_precision(raw: str | None) -> tuple[str | None, str | None]:
    """
    Preserve expiry date precision without inventing day components.
    Returns (normalized_expiry, 'MONTH' | 'DAY' | None).
    """
    if not raw:
        return None, None
    s = re.sub(r"\s*([./-])\s*", r"\1", " ".join(str(raw).strip().split()))

    # Full date DD/MM/YYYY or YYYY-MM-DD
    m_iso = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m_iso:
        try:
            dt = date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
            return dt.isoformat(), "DAY"
        except ValueError:
            return None, None

    m_full = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
    if m_full:
        d, m, y = int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3))
        if y < 100:
            y += 2000
        try:
            dt = date(y, m, d)
            return dt.isoformat(), "DAY"
        except ValueError:
            return None, None

    # Month + Year: MM/YYYY, MM-YYYY, MM/YY, MM-YY
    m_my = re.fullmatch(r"(\d{1,2})[-/.](\d{2,4})", s)
    if m_my:
        mon, yr = int(m_my.group(1)), int(m_my.group(2))
        if yr < 100:
            yr += 2000
        if 1 <= mon <= 12 and 2000 <= yr <= 2099:
            return f"{mon:02d}/{yr}", "MONTH"
        return None, None

    # MMM-YYYY or MMM/YY or MMM YYYY
    m_mname = re.fullmatch(r"([A-Za-z]{3,4})[\s\-/](\d{2,4})", s)
    if m_mname:
        mon = MONTH_MAP.get(m_mname.group(1).lower())
        yr = int(m_mname.group(2))
        if yr < 100:
            yr += 2000
        if mon and 2000 <= yr <= 2099:
            return f"{mon:02d}/{yr}", "MONTH"

    return None, None


def _classify_header_column(header_text: str, overrides: dict[str, str] | None = None) -> tuple[str | None, str | None]:
    """Map column header text to semantic field name and optional rate subtype."""
    h = re.sub(r"\s+", " ", header_text.strip().lower())
    h_clean = re.sub(r"[^a-z0-9.%+/ ]", "", h).strip()

    if overrides:
        for k, v in overrides.items():
            if k.lower() in h_clean:
                return v, None

    if re.fullmatch(r"exp\.?\s*(?:date|dt)\.?", h_clean):
        return "expiry_date", None
    if re.fullmatch(r"(?:gst|tax)\s*(?:rate|%)", h_clean):
        return "tax_percent", None
    if re.fullmatch(r"(?:disc(?:ount)?\.?|[ics]?gst|tax)\s*(?:amt\.?|amount)", h_clean):
        return None, None  # Monetary amounts must never populate percentage fields.
    if re.fullmatch(r"taxable(?:\s*(?:amt\.?|amount|value))?", h_clean):
        return "taxable_line", None
    if any(k in h_clean for k in ("f.qty", "free qty", "free", "scheme", "bonus")):
        return "free_quantity", None
    if any(k in h_clean for k in ("mfg date", "mfg.dt", "mfg dt", "mfd")):
        return "mfg_date", None
    if any(k in h_clean for k in ("exp.date", "exp date", "exp.dt", "expiry", "valid upto")) or h_clean in ("exp", "exp."):
        return "expiry_date", None
    if any(k in h_clean for k in ("product", "item", "particular", "description", "medicine", "drug")):
        return "product_name", None
    if any(k in h_clean for k in ("manufacturer", "mfg", "mfr", "make", "company")):
        return "manufacturer", None
    if "hsn" in h_clean:
        return "hsn_code", None
    if any(k in h_clean for k in ("batch", "b.no", "bno", "lot")):
        return "batch_number", None
    if any(k in h_clean for k in ("pack", "pkg", "unit")):
        return "pack_size", None
    if any(k in h_clean for k in ("qty", "qnty", "quantity")):
        return "quantity", None
    if "mrp" in h_clean or "m.r.p" in h_clean:
        return "mrp", "MRP"
    if "ptr" in h_clean:
        return "purchase_rate", "PTR"
    if "pts" in h_clean:
        return "purchase_rate", "PTS"
    if any(k in h_clean for k in ("purchase rate", "p.rate", "unit rate", "rate", "price")):
        return "purchase_rate", "RATE"
    if any(k in h_clean for k in ("disc", "dis%")):
        return "discount_percent", None
    if any(k in h_clean for k in ("gst", "tax")):
        return "tax_percent", None
    if any(k in h_clean for k in ("net amount", "net amt", "line amount", "amount", "amt", "value", "total")):
        return "line_amount", None

    return None, None


def _make_evidence(
    raw_value: str | None,
    page_number: int,
    bbox: list[float] | None,
    ocr_conf: float | None,
    ext_conf: float,
    normalized_value: Any = None,
    validation_status: str = "PENDING",
    human_verification_status: str = "PENDING",
) -> dict[str, Any]:
    return {
        "raw_value": raw_value,
        "normalized_value": None if normalized_value is None else str(normalized_value),
        "page_number": page_number,
        "bbox": bbox,
        "ocr_confidence": ocr_conf,
        "extraction_confidence": round(ext_conf, 4),
        "validation_status": validation_status,
        "human_verification_status": human_verification_status,
    }


def _extract_value_after_label(line_blocks: list[Any], label_regex: re.Pattern[str]) -> tuple[str | None, list[float] | None, float | None]:
    """
    Search a visual line of blocks (first merging adjacent word blocks into phrases)
    for a label pattern. Handles both 'Label: Value' in one phrase and split blocks.
    """
    phrases = merge_horizontal_phrases(line_blocks, gap_factor=1.35)
    for idx, blk in enumerate(phrases):
        txt = blk.text.strip()
        m = label_regex.search(txt)
        if not m:
            continue
        after = txt[m.end() :].strip(" :|-")
        if after:
            # Stop if another known label begins inside the same block
            next_lbl = re.search(r"\s{2,}(?:Date|GSTIN|PO\s*Ref|Invoice\s*No|SGST|IGST|CGST)\b", after, re.IGNORECASE)
            if next_lbl:
                after = after[: next_lbl.start()].strip()
            if after:
                return after, list(blk.bbox), float(blk.confidence) if blk.confidence is not None else None
        if idx + 1 < len(phrases):
            nxt = phrases[idx + 1]
            return nxt.text.strip(" :|-"), list(nxt.bbox), float(nxt.confidence) if nxt.confidence is not None else None
    return None, None, None


def _extract_last_amount(text: str) -> Decimal | None:
    """Extract the final currency amount on a summary line (ignoring rate percentages like '6%')."""
    cleaned = re.sub(r"\b\d+(?:\.\d+)?\s*%", "", text)
    matches = re.findall(r"[-+]?\s*(?:₹|Rs\.?|INR)?\s*[\d,]+(?:\.\d+)?-?", cleaned, flags=re.IGNORECASE)
    if not matches:
        return None
    return parse_indian_decimal(matches[-1])


def parse_pharmacy_invoice(
    ocr_output: DocumentOcrOutput,
    templates: list[SupplierTemplate] | None = None,
    extra_templates: list[SupplierTemplate] | None = None,
) -> ParsedInvoiceData:
    """
    Deterministic Pharmacy Invoice Intelligence Engine:
    - Spatial multi-page table merging & multi-line product name reconstruction
    - Column-alias & supplier-template semantic mapping
    - Separate OCR vs extraction confidence + raw evidence bounding boxes
    - Ambiguous batch character flagging (without silent mutation)
    - Missing values kept strictly as None
    """
    if not ocr_output.pages:
        return ParsedInvoiceData()

    tpl_list = list(extra_templates or []) + (templates or load_supplier_templates())
    header_evidence: dict[str, Any] = {}

    # 1. Visual lines on page 1 for header metadata
    page1 = ocr_output.pages[0]
    p1_lines = group_blocks_into_lines(page1.blocks or [])

    invoice_number: str | None = None
    invoice_date_raw: str | None = None
    po_number: str | None = None
    supplier_name: str | None = None
    supplier_gstin: str | None = None
    address_lines: list[str] = []
    address_boxes: list[list[float]] = []
    payment_lines: list[str] = []

    inv_no_re = re.compile(r"\b(?:Tax\s*)?(?:Invoice|Inv|Bill|Doc)\.?\s*(?:Number\b|No\b\.?|#)\s*[:\-]?", re.IGNORECASE)
    inv_dt_re = re.compile(r"\b(?:Invoice|Inv|Bill)?\s*Date\s*[:\-]?", re.IGNORECASE)
    po_re = re.compile(r"\b(?:P\.?O\b\.?\s*(?:Number|No\.?|Ref\.?)?|Purchase\s*Order(?:\s*No\.?)?|Order\s*No\.?)\s*[:\-]?", re.IGNORECASE)

    ignore_title_re = re.compile(
        r"^(?:TAX\s+INVOICE|GST\s+INVOICE|INVOICE|ORIGINAL\s+FOR\s+RECIPIENT|DUPLICATE|CASH\s+MEMO|BILL\s+OF\s+SUPPLY)$",
        re.IGNORECASE,
    )

    # Identify top Y boundary of table header (if any) so header parsing stays above table body
    table_start_y = float("inf")
    for line in p1_lines:
        joined_l = " ".join(b.text.lower() for b in line)
        if sum(1 for k in ("product", "particular", "batch", "b.no", "qty", "mrp", "hsn", "amount") if k in joined_l) >= 3:
            table_start_y = min(b.bbox[1] for b in line)
            break

    buyer_section = False
    non_supplier = re.compile(
        r"^(?:sold by|supplier|seller|ship to|bill to|patient|doctor|contact|address|registered address|"
        r"dl\s*(?:no|number)|fssai|cin|pan|gst(?:in)?|mob(?:ile)?|phone|email|formerly|page|tel|ph)\b", re.I
    )
    for line in p1_lines:
        phrases = merge_horizontal_phrases(line, gap_factor=1.35)
        line_y = min(b.bbox[1] for b in phrases)
        line_text = " ".join(b.text.strip() for b in phrases)

        # GSTIN anywhere on page 1
        if supplier_gstin is None:
            m_gst = GSTIN_REGEX.search(line_text.upper())
            if m_gst:
                supplier_gstin = m_gst.group(1)
                gst_blk = next((b for b in phrases if m_gst.group(1) in b.text.upper()), phrases[0])
                header_evidence["supplier_gstin"] = _make_evidence(
                    supplier_gstin, 1, list(gst_blk.bbox), gst_blk.confidence, 0.98
                )

        if line_y >= table_start_y:
            continue

        if invoice_number is None:
            val, bbox, conf = _extract_value_after_label(phrases, inv_no_re)
            if val:
                # Take first clean token if trailing metadata exists
                token = val.split()[0].strip(",;")
                if token and not token.lower().startswith("date"):
                    invoice_number = token
                    header_evidence["invoice_number"] = _make_evidence(val, 1, bbox, conf, 0.95)

        if invoice_date_raw is None and not re.search(r"\b(?:exp|mfg|due)\b", line_text, re.IGNORECASE):
            val, bbox, conf = _extract_value_after_label(phrases, inv_dt_re)
            if val:
                invoice_date_raw = val
                header_evidence["invoice_date"] = _make_evidence(val, 1, bbox, conf, 0.92)

        if po_number is None:
            val, bbox, conf = _extract_value_after_label(phrases, po_re)
            if val:
                token = val.split()[0].strip(",;|")
                if token:
                    po_number = token
                    header_evidence["po_number"] = _make_evidence(val, 1, bbox, conf, 0.9)

        if any(b.bbox[0] < page1.width * 0.5 and re.match(r"^(?:bill to|ship to|buyer)\b", b.text.strip(), re.I) for b in phrases):
            buyer_section = True
        # Supplier name: first business block on left/top that isn't a generic label or invoice metadata
        if supplier_name is None and not buyer_section:
            for blk in phrases:
                txt = re.sub(r"^(?:sold by|supplier name|seller name)\s*[:\-]?\s+", "", blk.text.strip(), flags=re.I)
                if non_supplier.match(txt.lstrip("(")) or GSTIN_REGEX.search(txt.upper()) or blk.bbox[0] > page1.width * 0.65:
                    continue
                if (
                    len(txt) >= 4
                    and not ignore_title_re.match(txt)
                    and not inv_no_re.search(txt)
                    and not inv_dt_re.search(txt)
                    and not po_re.search(txt)
                    and "GSTIN" not in txt.upper()
                    and not re.match(r"^(?:Page|Tel|Ph|Email|Mob)\b", txt, re.IGNORECASE)
                ):
                    supplier_name = txt
                    header_evidence["supplier_name"] = _make_evidence(
                        txt, 1, list(blk.bbox), blk.confidence, 0.88
                    )
                    break
        elif supplier_name and not buyer_section and line_y < table_start_y:
            # Capture address blocks on the left side under supplier name
            for blk in phrases:
                txt = blk.text.strip()
                if (
                    blk.bbox[0] < page1.width * 0.55
                    and len(txt) >= 5
                    and (not non_supplier.match(txt.lstrip("(")) or re.match(r"^(?:registered )?address\b", txt, re.I))
                    and "GSTIN" not in txt.upper()
                    and not inv_no_re.search(txt)
                    and not inv_dt_re.search(txt)
                    and not po_re.search(txt)
                    and not ignore_title_re.match(txt)
                    and (
                        "," in txt
                        or re.search(r"\b(?:Road|Rd|Street|St|Nagar|Marg|Phase|Plot|Sector|Floor|Dist|Pin|Mumbai|Delhi|Bengaluru|Chennai|Hyderabad|Pune)\b", txt, re.IGNORECASE)
                        or re.search(r"\b\d{6}\b", txt)
                    )
                ):
                    address_lines.append(txt)
                    address_boxes.append(list(blk.bbox))

    supplier_address = ", ".join(address_lines) if address_lines else None
    if supplier_address:
        header_evidence["supplier_address"] = _make_evidence(
            supplier_address,
            1,
            [
                round(min(b[0] for b in address_boxes), 2),
                round(min(b[1] for b in address_boxes), 2),
                round(max(b[2] for b in address_boxes), 2),
                round(max(b[3] for b in address_boxes), 2),
            ],
            None,
            0.8,
        )

    tpl = match_supplier_template(supplier_name, supplier_gstin, tpl_list)
    invoice_date_val, date_ambiguous = parse_invoice_date(invoice_date_raw, date_order=tpl.date_order)
    if "invoice_date" in header_evidence:
        header_evidence["invoice_date"]["ambiguous_date"] = date_ambiguous
        header_evidence["invoice_date"]["template_used"] = tpl.template_id

    # 2. Financial summary & payment details across all pages (preferring bottom/last page)
    taxable_amount: Decimal | None = None
    cgst_amount: Decimal | None = None
    sgst_amount: Decimal | None = None
    igst_amount: Decimal | None = None
    discount_amount: Decimal | None = None
    round_off: Decimal | None = None
    grand_total: Decimal | None = None

    total_rank = 0
    total_label = re.compile(
        r"\b(grand\s*total|net\s*(?:amount\s*)?payable|payable\s*(?:amount|amt)|invoice\s*total|net\s*(?:amount|amt))\b"
        r"\.?\s*[:=]?\s*(?:\(INR\)|INR|₹|Rs\.?)?\s*([+-]?\d[\d,]*(?:\.\d{1,2})?)(?![\d.%])", re.I
    )
    for page in ocr_output.pages:
        p_lines = p1_lines if page is page1 else group_blocks_into_lines(page.blocks or [])
        for line in p_lines:
            line_text = " ".join(b.text.strip() for b in line)
            line_box = [
                round(min(b.bbox[0] for b in line), 2),
                round(min(b.bbox[1] for b in line), 2),
                round(max(b.bbox[2] for b in line), 2),
                round(max(b.bbox[3] for b in line), 2),
            ]
            confs = [float(b.confidence) for b in line if b.confidence is not None]
            avg_c = round(sum(confs) / len(confs), 4) if confs else None

            if re.search(r"\b(?:Payment|Terms|Due\s*Date|NEFT|RTGS|UPI|Credit\s*Days)\b", line_text, re.IGNORECASE):
                payment_lines.append(line_text)

            # Match CGST / SGST / IGST even when paired on the same visual line with separate word blocks
            m_cgst = re.search(
                r"\bCGST\b[^0-9\r\n]*(?:\d+(?:\.\d+)?\s*%[:\s\-]*)?(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)",
                line_text,
                re.IGNORECASE,
            )
            if m_cgst:
                val = parse_indian_decimal(m_cgst.group(1))
                if val is not None:
                    cgst_amount = val
                    header_evidence["cgst_amount"] = _make_evidence(
                        m_cgst.group(0), page.page_number, line_box, avg_c, 0.92, normalized_value=val
                    )

            m_sgst = re.search(
                r"\bSGST\b[^0-9\r\n]*(?:\d+(?:\.\d+)?\s*%[:\s\-]*)?(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)",
                line_text,
                re.IGNORECASE,
            )
            if m_sgst:
                val = parse_indian_decimal(m_sgst.group(1))
                if val is not None:
                    sgst_amount = val
                    header_evidence["sgst_amount"] = _make_evidence(
                        m_sgst.group(0), page.page_number, line_box, avg_c, 0.92, normalized_value=val
                    )

            m_igst = re.search(
                r"\bIGST\b[^0-9\r\n]*(?:\d+(?:\.\d+)?\s*%[:\s\-]*)?(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)",
                line_text,
                re.IGNORECASE,
            )
            if m_igst:
                val = parse_indian_decimal(m_igst.group(1))
                if val is not None:
                    igst_amount = val
                    header_evidence["igst_amount"] = _make_evidence(
                        m_igst.group(0), page.page_number, line_box, avg_c, 0.92, normalized_value=val
                    )

            for total in total_label.finditer(line_text):
                rank = 1 if re.fullmatch(r"net\s*(?:amount|amt)", total[1], re.I) else 2
                if rank >= total_rank:
                    grand_total = parse_indian_decimal(total[2])
                    total_rank = rank
                    header_evidence["grand_total"] = _make_evidence(
                        total[0], page.page_number, line_box, avg_c, 0.95 if rank == 2 else 0.8, grand_total
                    )

            if re.search(r"\b(?:Taxable\s*(?:Amount|Value)|Sub\s*Total|Subtotal)\b", line_text, re.IGNORECASE):
                val = _extract_last_amount(line_text)
                if val is not None:
                    taxable_amount = val
                    header_evidence["taxable_amount"] = _make_evidence(line_text, page.page_number, line_box, avg_c, 0.92)
            elif re.search(r"\b(?:Total\s*Discount|Less\s*Discount|Trade\s*Discount|Discount)\b", line_text, re.IGNORECASE) and not re.search(r"\b(?:Product|Qty|Batch)\b", line_text, re.IGNORECASE):
                val = _extract_last_amount(line_text)
                if val is not None:
                    discount_amount = abs(val)
                    header_evidence["discount_amount"] = _make_evidence(line_text, page.page_number, line_box, avg_c, 0.88)
            elif re.search(r"\b(?:Round\s*Off|Rounding|R/Off)\b", line_text, re.IGNORECASE):
                val = _extract_last_amount(line_text)
                if val is not None:
                    round_off = val
                    header_evidence["round_off"] = _make_evidence(line_text, page.page_number, line_box, avg_c, 0.9)

    payment_details = " | ".join(payment_lines) if payment_lines else None

    # 3. Spatial Multi-Page Product Table Extraction + Multi-line Name Reconstruction
    extra_kws = {k.strip().lower() for k in tpl.column_overrides.keys() if k.strip()} if tpl.column_overrides else None
    merged_table: ReconstructedTable | None = merge_multipage_tables(ocr_output.pages, extra_header_keywords=extra_kws)
    parsed_items: list[ParsedInvoiceItem] = []

    if merged_table is not None:
        col_map: dict[int, tuple[str, str | None]] = {}
        for idx, hdr in enumerate(merged_table.headers):
            field_name, rate_type = _classify_header_column(hdr, tpl.column_overrides)
            if field_name:
                col_map[idx] = (field_name, rate_type)

        if not any(name == "line_amount" for name, _ in col_map.values()):
            for idx, (name, _) in col_map.items():
                if name == "taxable_line":
                    col_map[idx] = ("line_amount", None)

        for row in merged_table.rows:
            extracted: dict[str, Any] = {}
            cell_evidence: dict[str, Any] = {}
            row_confs: list[float] = []
            raw_parts: list[str] = []
            row_page = 1

            for col_idx, cell in enumerate(row):
                row_page = cell.page_number
                if not cell.text:
                    continue
                raw_parts.append(cell.text)
                if cell.ocr_confidence is not None:
                    row_confs.append(cell.ocr_confidence)
                if col_idx not in col_map:
                    continue
                field_name, rate_type = col_map[col_idx]
                extracted[field_name] = cell.text
                cell_evidence[field_name] = _make_evidence(
                    cell.text,
                    cell.page_number,
                    cell.bbox,
                    cell.ocr_confidence,
                    0.9 if cell.text else 0.0,
                )
                if rate_type and field_name == "purchase_rate":
                    cell_evidence["rate_type"] = rate_type

            if not extracted:
                continue
            # Multi-line product name / manufacturer continuation check:
            # Merge ONLY if row has product_name/manufacturer text and ZERO batch/expiry/qty/price fields.
            has_core_metrics = any(
                extracted.get(k) is not None
                for k in ("batch_number", "expiry_date", "quantity", "mrp", "purchase_rate", "line_amount")
            )
            cont_text = (extracted.get("product_name") or extracted.get("manufacturer") or "").strip()
            if not has_core_metrics and cont_text and parsed_items:
                prev = parsed_items[-1]
                mfg_match = re.match(r"^(?:mfg|mfr|make|by)\s*[:.\-]?\s*(.+)$", cont_text, re.IGNORECASE)
                if mfg_match and not prev.manufacturer:
                    prev.manufacturer = mfg_match.group(1).strip()
                    prev.evidence["manufacturer"] = cell_evidence.get("product_name") or cell_evidence.get("manufacturer")
                elif prev.product_name:
                    prev.product_name = f"{prev.product_name} {cont_text}".strip()
                    prev.raw_row_text = f"{prev.raw_row_text or ''} | {cont_text}".strip(" |")
                    if "product_name" in cell_evidence:
                        prev.evidence["product_name_continuation"] = cell_evidence["product_name"]
                continue

            # Parse typed fields for this product row (missing -> None, never fabricated)
            batch_raw = extracted.get("batch_number")
            batch_clean = batch_raw.strip() if batch_raw else None
            ambiguous_chars = (
                sorted({ch for ch in batch_clean.upper() if ch in AMBIGUOUS_BATCH_CHARS})
                if batch_clean
                else []
            )

            exp_norm, exp_prec = parse_expiry_precision(extracted.get("expiry_date"))
            if exp_norm is None and extracted.get("expiry_date"):
                # Preserve unparsed raw string in evidence without guessing
                cell_evidence["expiry_parse_warning"] = f"Unrecognized expiry format: {extracted.get('expiry_date')}"

            ocr_conf_mean = round(sum(row_confs) / len(row_confs), 4) if row_confs else None
            # Deterministic extraction confidence based on how many critical fields parsed cleanly
            critical_hits = sum(
                1
                for val in (
                    extracted.get("product_name"),
                    batch_clean,
                    exp_norm,
                    parse_indian_decimal(extracted.get("quantity")),
                    parse_indian_decimal(extracted.get("purchase_rate")),
                    parse_indian_decimal(extracted.get("line_amount")),
                )
                if val is not None
            )
            extraction_conf = round(critical_hits / 6.0, 4)

            cell_evidence["confidence_breakdown"] = {
                "ocr_confidence": ocr_conf_mean,
                "extraction_confidence": extraction_conf,
                "validation_status": "PENDING",
                "human_verification_status": "PENDING",
                "ambiguous_batch_chars": ambiguous_chars,
                "page_number": row_page,
            }

            parsed_items.append(
                ParsedInvoiceItem(
                    row_index=len(parsed_items) + 1,
                    product_name=extracted.get("product_name"),
                    manufacturer=extracted.get("manufacturer"),
                    hsn_code=extracted.get("hsn_code"),
                    batch_number=batch_clean,
                    mfg_date=extracted.get("mfg_date"),
                    expiry_date=exp_norm,
                    expiry_precision=exp_prec,
                    pack_size=extracted.get("pack_size"),
                    quantity=parse_indian_decimal(extracted.get("quantity")),
                    free_quantity=parse_indian_decimal(extracted.get("free_quantity")),
                    mrp=parse_indian_decimal(extracted.get("mrp")),
                    purchase_rate=parse_indian_decimal(extracted.get("purchase_rate")),
                    discount_percent=parse_indian_decimal(extracted.get("discount_percent")),
                    tax_percent=parse_indian_decimal(extracted.get("tax_percent")),
                    line_amount=parse_indian_decimal(extracted.get("line_amount")),
                    confidence=ocr_conf_mean,
                    raw_row_text=" | ".join(raw_parts) if raw_parts else None,
                    evidence=cell_evidence,
                )
            )

    header_evidence["confidence_summary"] = {
        "template_id": tpl.template_id,
        "validation_status": "PENDING",
        "human_verification_status": "PENDING",
    }

    return ParsedInvoiceData(
        invoice_number=invoice_number,
        invoice_date=invoice_date_val,
        po_number=po_number,
        supplier_name=supplier_name,
        supplier_gstin=supplier_gstin,
        supplier_address=supplier_address,
        payment_details=payment_details,
        taxable_amount=taxable_amount,
        cgst_amount=cgst_amount,
        sgst_amount=sgst_amount,
        igst_amount=igst_amount,
        discount_amount=discount_amount,
        round_off=round_off,
        grand_total=grand_total,
        items=parsed_items,
        header_evidence=header_evidence,
    )
