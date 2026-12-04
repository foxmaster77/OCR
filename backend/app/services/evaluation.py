from decimal import Decimal
import json
from pathlib import Path
import re
import tempfile
import time
from typing import Any

from app.core import config, database
from app.services.ingestion import compute_sha256, render_document_pages, validate_upload
from app.services.invoice_parser import parse_pharmacy_invoice
from app.services.ocr_engine import ocr_engine
from app.services.supplier_memory import get_active_supplier_templates


def _levenshtein(seq_a: list[Any] | str, seq_b: list[Any] | str) -> int:
    if seq_a == seq_b:
        return 0
    la, lb = len(seq_a), len(seq_b)
    if la == 0:
        return lb
    if lb == 0:
        return la
    prev = list(range(lb + 1))
    for i, ca in enumerate(seq_a, start=1):
        curr = [i]
        for j, cb in enumerate(seq_b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def compute_cer(reference: str, hypothesis: str) -> float:
    ref = re.sub(r"\s+", " ", (reference or "").strip())
    hyp = re.sub(r"\s+", " ", (hypothesis or "").strip())
    if not ref:
        return 0.0 if not hyp else 1.0
    return round(_levenshtein(ref, hyp) / len(ref), 4)


def compute_wer(reference: str, hypothesis: str) -> float:
    ref_words = (reference or "").strip().split()
    hyp_words = (hypothesis or "").strip().split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    return round(_levenshtein(ref_words, hyp_words) / len(ref_words), 4)


def _str_match(got: str | None, exp: str | None) -> bool:
    if exp is None:
        return got is None
    if got is None:
        return False
    return re.sub(r"\s+", " ", got.strip()).upper() == re.sub(r"\s+", " ", exp.strip()).upper()


def _dec_match(got: Any, exp: Any) -> bool:
    if exp is None:
        return got is None
    if got is None:
        return False
    try:
        return Decimal(str(got)) == Decimal(str(exp))
    except Exception:
        return False


def evaluate_ground_truth_dataset(dataset_dir: Path | None = None) -> dict[str, Any]:
    """
    Evaluate held-out annotated pharmacy invoices locally in a strictly isolated temporary workspace.
    Separates 'train_template' annotations from 'held_out_eval' evaluation samples.
    Never modifies production database tables or inventory.
    """
    target_dir = dataset_dir or config.settings.eval_dataset_dir
    if not target_dir.exists():
        return {
            "real_world_status": "PENDING_REAL_INVOICES",
            "dataset_dir": str(target_dir),
            "message": "No external anonymized evaluation dataset found. Place authorized samples + *.gt.json in dataset_dir.",
            "held_out_samples": 0,
            "train_samples_skipped": 0,
        }

    gt_files = sorted(target_dir.glob("*.gt.json"))
    if not gt_files:
        return {
            "real_world_status": "PENDING_REAL_INVOICES",
            "dataset_dir": str(target_dir),
            "message": "Dataset directory contains no *.gt.json ground-truth annotations.",
            "held_out_samples": 0,
            "train_samples_skipped": 0,
        }

    held_out: list[tuple[Path, dict[str, Any]]] = []
    train_skipped = 0
    for gt_path in gt_files:
        meta = json.loads(gt_path.read_text(encoding="utf-8"))
        split = meta.get("split", "held_out_eval")
        if split == "train_template":
            train_skipped += 1
            continue
        doc_rel = meta.get("document_filename")
        if not doc_rel:
            continue
        doc_path = target_dir / doc_rel
        if doc_path.exists():
            held_out.append((doc_path, meta))

    if not held_out:
        return {
            "real_world_status": "PENDING_REAL_INVOICES",
            "dataset_dir": str(target_dir),
            "message": "No held_out_eval samples with matching document files found.",
            "held_out_samples": 0,
            "train_samples_skipped": train_skipped,
        }

    # Read currently active learned templates from production DB read-only, if desired, without mutating production DB
    db_ro = database.SessionLocal()
    try:
        learned_templates = get_active_supplier_templates(db_ro)
    finally:
        db_ro.close()

    total_fields = 0
    exact_fields = 0
    missing_fields = 0
    incorrect_fields = 0
    critical_total = 0
    critical_exact = 0
    rows_total = 0
    rows_exact = 0
    cer_scores: list[float] = []
    wer_scores: list[float] = []
    durations_ms: list[int] = []
    correction_ms_list: list[int] = []
    per_document: list[dict[str, Any]] = []

    field_stats: dict[str, dict[str, int]] = {
        k: {"matched": 0, "total": 0}
        for k in (
            "invoice_number",
            "grand_total",
            "product_name",
            "batch_number",
            "expiry_date",
            "quantity",
            "purchase_rate",
            "line_amount",
        )
    }

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp_root = Path(td)
        orig_up = config.settings.upload_dir
        orig_pr = config.settings.processed_dir
        config.settings.upload_dir = tmp_root / "uploads"
        config.settings.processed_dir = tmp_root / "processed"
        config.settings.ensure_directories()
        try:
            for doc_idx, (doc_path, meta) in enumerate(held_out, start=1):
                content = doc_path.read_bytes()
                ext, _ = validate_upload(doc_path.name, content, None)
                t0 = time.perf_counter()
                page_paths = render_document_pages(doc_path, ext, doc_idx)
                ocr_out = ocr_engine.process_document(doc_path, ext, page_paths)
                parsed = parse_pharmacy_invoice(ocr_out, extra_templates=learned_templates)
                elapsed_ms = int((time.perf_counter() - t0) * 1000)
                durations_ms.append(elapsed_ms)

                if meta.get("human_correction_ms") is not None:
                    correction_ms_list.append(int(meta["human_correction_ms"]))

                hyp_text = "\n".join(p.raw_text for p in ocr_out.pages)
                ref_text = meta.get("raw_text")
                doc_cer = compute_cer(ref_text, hyp_text) if ref_text else None
                doc_wer = compute_wer(ref_text, hyp_text) if ref_text else None
                if doc_cer is not None:
                    cer_scores.append(doc_cer)
                if doc_wer is not None:
                    wer_scores.append(doc_wer)

                doc_failures: list[str] = []

                def record_check(fname: str, got_val: Any, exp_val: Any, is_match: bool, is_critical: bool = True) -> bool:
                    nonlocal total_fields, exact_fields, missing_fields, incorrect_fields, critical_total, critical_exact
                    field_stats[fname]["total"] += 1
                    field_stats[fname]["matched"] += int(is_match)
                    total_fields += 1
                    if is_critical:
                        critical_total += 1
                    if is_match:
                        exact_fields += 1
                        if is_critical:
                            critical_exact += 1
                    elif got_val is None:
                        missing_fields += 1
                        doc_failures.append(f"{fname}: missing")
                    else:
                        incorrect_fields += 1
                        doc_failures.append(f"{fname}: got={got_val} exp={exp_val}")
                    return is_match

                record_check(
                    "invoice_number",
                    parsed.invoice_number,
                    meta.get("invoice_number"),
                    _str_match(parsed.invoice_number, meta.get("invoice_number")),
                )
                record_check(
                    "grand_total",
                    parsed.grand_total,
                    meta.get("grand_total"),
                    _dec_match(parsed.grand_total, meta.get("grand_total")),
                )

                exp_rows = meta.get("items") or []
                for r_idx, exp_row in enumerate(exp_rows):
                    rows_total += 1
                    got_item = parsed.items[r_idx] if r_idx < len(parsed.items) else None
                    ok_p = record_check(
                        "product_name",
                        got_item.product_name if got_item else None,
                        exp_row.get("product_name"),
                        _str_match(got_item.product_name if got_item else None, exp_row.get("product_name")),
                    )
                    ok_b = record_check(
                        "batch_number",
                        got_item.batch_number if got_item else None,
                        exp_row.get("batch_number"),
                        _str_match(got_item.batch_number if got_item else None, exp_row.get("batch_number")),
                    )
                    ok_e = record_check(
                        "expiry_date",
                        got_item.expiry_date if got_item else None,
                        exp_row.get("expiry_date"),
                        _str_match(got_item.expiry_date if got_item else None, exp_row.get("expiry_date")),
                    )
                    ok_q = record_check(
                        "quantity",
                        got_item.quantity if got_item else None,
                        exp_row.get("quantity"),
                        _dec_match(got_item.quantity if got_item else None, exp_row.get("quantity")),
                    )
                    ok_r = record_check(
                        "purchase_rate",
                        got_item.purchase_rate if got_item else None,
                        exp_row.get("purchase_rate"),
                        _dec_match(got_item.purchase_rate if got_item else None, exp_row.get("purchase_rate")),
                    )
                    ok_a = record_check(
                        "line_amount",
                        got_item.line_amount if got_item else None,
                        exp_row.get("line_amount"),
                        _dec_match(got_item.line_amount if got_item else None, exp_row.get("line_amount")),
                        is_critical=False,
                    )
                    if ok_p and ok_b and ok_e and ok_q and ok_r and ok_a:
                        rows_exact += 1

                per_document.append(
                    {
                        "document": doc_path.name,
                        "sha256_prefix": compute_sha256(content)[:12],
                        "method": ocr_out.processing_method,
                        "duration_ms": elapsed_ms,
                        "cer": doc_cer,
                        "wer": doc_wer,
                        "rows_expected": len(exp_rows),
                        "rows_extracted": len(parsed.items),
                        "failures": doc_failures,
                    }
                )
        finally:
            config.settings.upload_dir = orig_up
            config.settings.processed_dir = orig_pr

    return {
        "real_world_status": "EVALUATED",
        "dataset_dir": str(target_dir),
        "held_out_samples": len(held_out),
        "train_samples_skipped": train_skipped,
        "avg_cer": round(sum(cer_scores) / len(cer_scores), 4) if cer_scores else None,
        "avg_wer": round(sum(wer_scores) / len(wer_scores), 4) if wer_scores else None,
        "field_exact_match_pct": round(100.0 * exact_fields / max(1, total_fields), 2),
        "critical_field_accuracy_pct": round(100.0 * critical_exact / max(1, critical_total), 2),
        "complete_row_accuracy_pct": round(100.0 * rows_exact / max(1, rows_total), 2),
        "missing_field_rate_pct": round(100.0 * missing_fields / max(1, total_fields), 2),
        "incorrect_field_rate_pct": round(100.0 * incorrect_fields / max(1, total_fields), 2),
        "avg_duration_ms": int(round(sum(durations_ms) / max(1, len(durations_ms)))),
        "avg_human_correction_ms": (
            int(round(sum(correction_ms_list) / len(correction_ms_list))) if correction_ms_list else None
        ),
        "per_field": {
            k: {"matched": v["matched"], "total": v["total"], "accuracy_pct": round(100.0 * v["matched"] / max(1, v["total"]), 2)}
            for k, v in field_stats.items()
        },
        "per_document": per_document,
    }
