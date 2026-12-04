# PHARMA OCR — Measured Performance Report

**Date:** 2026-12-05  
**Environment:** Windows CPU-only Python `3.12.7` + `PaddlePaddle 3.3.1` (`enable_mkldnn=False`) + `PaddleOCR 3.8.0` (`PP-OCRv6_medium`) + React `18.3.1` / Vite `7.3.8`.

---

## 1. Backend OCR & Queue Performance (`backend/tests/benchmark_performance.py`)

Results recorded in `backend/tests/artifacts/perf_benchmark.json`:

| Workload / Metric | Measured Result | Notes |
|---|---|---|
| Cold-Start PaddleOCR Model Init (`cold_model_init_ms`) | `22,765 ms` (~22.8s) | Loads `PP-LCNet_x1_0_doc_ori`, `PP-LCNet_x1_0_textline_ori`, `PP-OCRv6_medium_det`, `PP-OCRv6_medium_rec` from local cache once per worker |
| Native Digital PDF End-to-End (`native_pdf_ms`) | `245 ms` | Includes SHA-256 check, PNG preview render, `pdfplumber`, parser & DB commit |
| Warm Raster Image OCR #1 (`warm_raster_ocr_1_ms`) | `88,052 ms` | OpenCV preprocess + `PaddleOCR` inference on `1300x800` PNG under full CPU load (`34,090 ms` when unloaded) |
| Warm Raster Image OCR #2 (`warm_raster_ocr_2_ms`) | `73,138 ms` | Reuses warm singleton (`37,402 ms` when unloaded) |
| Scanned Image-Only PDF (`scanned_pdf_ocr_ms`) | `77,490 ms` | Renders PDF page at `2.0x` scale -> preprocesses -> `PaddleOCR` |
| Selective Cropped OCR Recovery (`selective_recovery_ms`) | `2,711 ms` (~2.7s) | Crops padded uncertain bounding boxes, applies `contrast`/`sharpen` 2.5x upscale, re-runs shared model |
| Sequential Bulk Queue (`bulk_queue_2_native_ms`) | `365 ms` | Two unique native PDFs queued and completed sequentially via `BulkQueueManager` |
| Peak Process RSS Memory (`peak_rss_ram_mb`) | **`2,477.88 MB`** (~2.42 GB) | Measured via Windows `GetProcessMemoryInfo` (`PeakWorkingSetSize`) with full PaddleOCR models resident |

### Key Concurrency & Safety Optimizations Applied
- `OcrEngineManager._infer_lock` serializes all `ocr.predict(...)` calls across interactive uploads, crop recovery, and bulk worker threads so Peak RSS remains bounded (~`2.42 GB`) without C++ predictor contention.
- Configurable resource limits in `app/core/config.py`: `max_upload_size_bytes = 25 MB`, `max_pdf_pages = 50`, `max_image_pixels = 40,000,000`, `max_preprocess_side = 2200`.

---

## 2. Frontend Bundle Optimization (Before vs. After)

Implemented route-based `React.lazy` code splitting in `frontend/src/App.tsx` and Rollup vendor chunk splitting (`react-vendor`, `charts-vendor`, `motion-vendor`, `icons-vendor`) in `frontend/vite.config.ts` without raising Vite's `500 KB` warning limit:

| Metric | Before (Prompt 8) | After (Prompt 9) | Change |
|---|---:|---:|---|
| Vite Build Warnings | `1` (`> 500 kB` chunk warning) | **`0`** | Warning eliminated |
| Entry Main JS Chunk (`index-*.js`) | `797.60 KB` (`229.28 KB` gzip) | **`18.48 KB`** (`5.69 KB` gzip) | **-97.7% initial JS payload** |
| Page Route Chunks | Bundled in monolith | `5.34 KB – 31.34 KB` per lazy route | Loaded strictly on navigation |
| `react-vendor` Chunk | Bundled in monolith | `180.07 KB` (`59.36 KB` gzip) | Long-term cacheable |
| `motion-vendor` Chunk | Bundled in monolith | `112.12 KB` (`36.98 KB` gzip) | Long-term cacheable |
| `charts-vendor` Chunk (`recharts`) | Bundled in monolith | `395.38 KB` (`108.65 KB` gzip) | Loaded only on Dashboard |

## Pilot verification update

See [CODEX_PROGRESS.md](CODEX_PROGRESS.md) for measurements from the current workspace. The OCR mode targets remain evaluation goals.
