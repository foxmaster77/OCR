# PHARMA OCR — 7-Case OCR Pipeline Benchmark

Measured end-to-end through FastAPI `POST /api/invoices/upload?run_ocr=true`.

- **OCR Model Singleton Reused Across Requests:** `True`
- **PP-StructureV3 Default:** `False` (positional table reconstruction + `pdfplumber` active)

| Case | Method | Pages | ms / page | CER (%) | WER (%) | Rows Matched | BBox Valid | Missing Critical Tokens |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 1. Clean pharmacy invoice image | `paddleocr` | 1 | 33473.0 | 14.63 | 9.76 | 2/2 | 100.0% (29/29) | None |
| 2. Rotated invoice (90 deg) | `paddleocr` | 1 | 54754.0 | 14.63 | 9.76 | 2/2 | 100.0% (29/29) | None |
| 3. Blurry JPEG invoice | `paddleocr` | 1 | 26123.0 | 14.63 | 9.76 | 2/2 | 100.0% (29/29) | None |
| 4. Scanned PDF | `paddleocr` | 1 | 44627.0 | 14.63 | 9.76 | 2/2 | 100.0% (29/29) | None |
| 5. Native digital PDF | `pdfplumber_native` | 1 | 33.0 | 0.0 | 0.0 | 2/2 | 100.0% (42/42) | None |
| 6. Multi-page invoice (2 pages) | `pdfplumber_native` | 2 | 33.5 | 0.0 | 0.0 | 4/4 | 100.0% (76/76) | None |
| 7. Multi-row invoice (5 rows) | `paddleocr` | 1 | 45265.0 | 9.22 | 5.56 | 5/5 | 100.0% (53/53) | None |
