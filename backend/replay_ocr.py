"""Read-only parser comparison. Prints counts only, never source text or filenames."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from time import process_time

from app.services.invoice_parser import parse_pharmacy_invoice
from app.services.ocr_engine import DocumentOcrOutput, OcrBlock, PageOcrResult


def compare(path: Path, invoice_id: int):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        stored = db.execute("""
            SELECT raw_ocr_json, invoice_number IS NOT NULL, invoice_date IS NOT NULL,
                   grand_total IS NOT NULL, supplier_name_raw IS NOT NULL,
                   (SELECT count(*) FROM invoice_items WHERE invoice_id = invoices.id),
                   (SELECT count(expiry_date) FROM invoice_items WHERE invoice_id = invoices.id),
                   (SELECT count(batch_number) FROM invoice_items WHERE invoice_id = invoices.id)
            FROM invoices WHERE id = ?
        """, (invoice_id,)).fetchone()
    if not stored or not stored[0]:
        raise ValueError("No cached OCR")
    payload = json.loads(stored[0])
    pages = [PageOcrResult(p["page_number"], p["width"], p["height"], "",
                           [OcrBlock(**block) for block in p["blocks"]]) for p in payload["pages"]]
    if not any(p.blocks for p in pages):
        raise ValueError("Empty cache")
    start = process_time()
    parsed = parse_pharmacy_invoice(DocumentOcrOutput(pages, "replay", 0))
    counts = [int(v is not None) for v in (parsed.invoice_number, parsed.invoice_date,
                                          parsed.grand_total, parsed.supplier_name)]
    counts.extend([len(parsed.items), sum(bool(i.expiry_date) for i in parsed.items),
                   sum(bool(i.batch_number) for i in parsed.items)])
    return {"id": invoice_id, "stored": list(stored[1:]), "replay": counts,
            "parser_cpu_ms": round((process_time() - start) * 1000, 2)}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("db", type=Path)
    cli.add_argument("ids", nargs="+", type=int)
    args = cli.parse_args()
    print("Coverage only: number, date, total, supplier, rows, expiries, batches.")
    print("Stored may include edits. Replay uses default templates. Check values manually.")
    for invoice_id in args.ids:
        try:
            print(json.dumps(compare(args.db, invoice_id)))
        except (KeyError, TypeError, ValueError, sqlite3.Error):
            print(f"Invoice {invoice_id}: check database path, invoice ID and cached blocks.")
