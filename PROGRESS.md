# PHARMA OCR — Development Progress

## Current Status
- **Stage:** Milestone 2 Complete — Ready for Milestone 3 (Pharmacy-Specific Invoice Parser)
- **Last Updated:** 2026-12-04

## Completed
- [x] **Milestone 1:** Repo, `PROJECT_RULES.md`, `IMPLEMENTATION_PLAN.md`, `.venv` (PaddlePaddle 3.3.1 CPU, PaddleOCR 3.8.0, OpenCV 4.10.0, pdfplumber 0.11.11), FastAPI + SQLite + React/Vite/Tailwind foundation
- [x] **Milestone 2:** Advanced Hybrid OCR Engine:
  - Lazy-loaded, thread-safe cached `PaddleOCR` (`enable_mkldnn=False` for PaddlePaddle 3.3 CPU stability)
  - Hybrid `pdfplumber` native PDF extraction + PaddleOCR fallback for scanned PDF pages and images
  - Multi-page PDF processing
  - Automatic orientation correction (synced with preview PNGs so bounding boxes align 1:1)
  - OpenCV Hough/minAreaRect deskewing with inverse-affine coordinate mapping, bilateral denoising, CLAHE contrast & sharpen retry profiles
  - Positional table reconstruction & reading-order reconstruction (`PP-StructureV3` optional hook kept behind `enable_ppstructure=False` default after wireless table model download stall)
  - Verified with `pytest backend/tests -v` (6/6 passed) and saved real OCR JSON snapshot (`backend/tests/artifacts/last_raster_ocr_output.json`)

## Remaining Milestones
- [ ] Milestone 3: Pharmacy-Specific Invoice Parser (header, supplier templates, multi-label product table, Indian currency & date parsing, accuracy measurement)
- [ ] Milestone 4: Clinical SaaS Dashboard & Split-Screen Review Workspace (7 pages, bounding-box overlay, editable line items)
- [ ] Milestone 5: Validation Engine, Idempotent Approval & Inventory / Excel Exports
- [ ] Milestone 6: End-to-End Autonomous QA & `FINAL_TEST_REPORT.md`

## Known Issues / Notes
- `enable_ppstructure` defaults to `False` because the optional `RT-DETR-L_wireless_table_cell_det` download stalled; positional table reconstruction (`reconstruct_tables_from_blocks`) and `pdfplumber` tables handle wired/wireless invoice tables cleanly on CPU.
- `parse_pharmacy_invoice` is still the Milestone 1 null-returning stub; Milestone 3 will implement deterministic pharmacy field extraction on top of the verified OCR output.
