# PHARMA OCR — Pharmacy Invoice Intelligence Benchmark (11 Evaluation Layouts + Prompt 8 Before/After)

Measured end-to-end through FastAPI `POST /api/invoices/upload?run_ocr=true` on 11 unseen synthetic layouts.

## Prompt 8 Before vs. After (Adaptive Supplier Memory Challenge Suite)

- **Baseline (No Learned Supplier Template):** 16.67% field accuracy (24 ms avg)
- **After Adaptive Supplier Memory:** 83.33% field accuracy (26 ms avg)
- **Cases Evaluated:** 2

## Field-Level Exact-Match Accuracy

| Field | Matched / Total | Accuracy (%) |
|---|---:|---:|
| `invoice_number` | 11 / 11 | 100.0% |
| `grand_total` | 11 / 11 | 100.0% |
| `product_name` | 20 / 20 | 100.0% |
| `batch_number` | 20 / 20 | 100.0% |
| `expiry_date` | 20 / 20 | 100.0% |
| `quantity` | 20 / 20 | 100.0% |
| `prices` | 20 / 20 | 100.0% |
| `complete_rows` | 20 / 20 | 100.0% |

## Per-Layout Results

| Layout | Method | Rows | Header OK | Failures |
|---|---|---:|---:|---|
| `L01_bordered_cgst` (Bordered CGST+SGST invoice) | `pdfplumber_native` | 2/2 | Yes | None |
| `L02_borderless_ptr` (Borderless invoice (Particulars, B.No, PTR, Net Amount)) | `pdfplumber_native` | 2/2 | Yes | None |
| `L03_igst_scheme_disc` (Interstate IGST with Free/Scheme qty and Disc%) | `pdfplumber_native` | 1/1 | Yes | None |
| `L04_multiline_product` (Multi-line wrapped product name + Mfg subline) | `pdfplumber_native` | 1/1 | Yes | None |
| `L05_multipage_repeated_header` (2-page invoice with repeated table header) | `pdfplumber_native` | 2/2 | Yes | None |
| `L06_missing_fields` (Intentionally missing batch & GSTIN (must remain null)) | `pdfplumber_native` | 2/2 | Yes | None |
| `L07_ambiguous_batches` (Lookalike batch IDs (B0O1I5S8, O10I2S5B8) preserved verbatim) | `pdfplumber_native` | 2/2 | Yes | None |
| `L08_diverse_dates` (Mixed date & expiry precision (MM/YY, MMM-YYYY, DD/MM/YYYY)) | `pdfplumber_native` | 3/3 | Yes | None |
| `L09_indian_currency_roundoff` (Indian lakh-grouped commas + negative round-off) | `pdfplumber_native` | 1/1 | Yes | None |
| `L10_low_quality_skewed_ocr` (1.8 deg skewed low-contrast JPEG via real PaddleOCR) | `paddleocr` | 2/2 | Yes | None |
| `L11_headerless_cont_pts` (Headerless page-2 continuation + PTS rate column) | `pdfplumber_native` | 2/2 | Yes | None |
