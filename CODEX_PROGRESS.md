# PHARMA OCR pilot verification

Working branch `ocr-pilot-optimization` is checkpointed separately from the active workspace because the workspace Git metadata is read-only. Stable comparison commit `28f0b2814ed6a126abb38f49d80c3cdb1a957964`.

## Recovered behavior

- Scan Invoice sends the selected Rapid, Adaptive or Precision mode for single and bulk requests. The single-upload spinner reports elapsed time.
- Bulk jobs persist the mode in SQLite. The startup migration adds the column to existing installs. Existing rows default to Adaptive.
- Raster cache entries are reused only for the requested mode. Fully native PDFs can be reused across modes. Failed or timed-out pages prevent reuse. Deskewed layout and source coordinates are preserved in the cache.
- Precision runs automatic selective recovery only on raster pages. The review workspace shows saved recovery candidates and requires explicit approval.
- Image dimensions are checked before decode, and PDF page pixels are checked before rendering. Existing uploads and application data stay local.
- The PowerShell launcher checks both the backend and frontend before announcing readiness.

## Verification commands

Run from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run test:e2e
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

The complete backend suite finished with **26 passed**. The frontend TypeScript and Vite production build passed. The PowerShell launcher passed its syntax check and an isolated startup smoke test. The frontend returned HTTP 200 and the backend reported a connected database and warmed OCR model. Two separate Windows console runs sent Ctrl+C to the idle, ready launcher with the OCR model warmed and an isolated database. In both runs Uvicorn logged application shutdown completion, the launcher exited with code 0, and ports 8000 and 5173 closed. Playwright passed the isolated end-to-end rerun in about 1 minute 42 seconds, including the Rapid and Precision request checks and Research Lab measurements. The earlier concurrent run timed out on the rotated scan.

Updated browser screenshots are written to `frontend/test-results/browser-qa` for desktop, tablet and mobile. The passing run captured 32 screenshots. The existing test flow visits the review, inventory, reports and security views and checks mode selection on single and bulk uploads.

## Native PDF comparison

Ryzen 7 5800H, 16 logical CPUs, Windows. One one-page synthetic layout, five uncached uploads per mode. Latency measures the full upload API call. The six checked fields were product name, batch, expiry month, quantity, purchase rate and line total. This is a small smoke benchmark under shared workstation load.

| Version and mode | Median upload | Exact fields | Complete rows |
| --- | ---: | ---: | ---: |
| Stable | 111 ms | 30/30 | 5/5 |
| Adaptive | 128 ms | 30/30 | 5/5 |
| Rapid | 129 ms | 30/30 | 5/5 |
| Precision | 115 ms | 30/30 | 5/5 |

The first Precision run unnecessarily sent native evidence through crop recovery. Restricting automatic crop recovery to raster pages reduced the measured native Precision median from 2,224 ms to 115 ms. Manual recovery remains available. Native-only process peak RSS was about 139–140 MiB.


## Reproduce the comparison

Use the benchmark runner with the same fixture kind and trial count for each version. Use a separate process for each mode and keep competing workloads off the machine. The stable checkout can be supplied with `--repo`.

```powershell
.\.venv\Scripts\python.exe backend/tests/benchmark_pilot.py --mode adaptive --kind raster --trials 20
.\.venv\Scripts\python.exe backend/tests/profile_det_rec.py
```

## Raster and scanned PDF comparison

The stable and corrected Rapid runs used the same hardware and synthetic layout in sequential processes. Upload timing includes rendering, extraction, parsing and database writes.

| Fixture | Trials per version | Stable | Rapid | Exact fields in each version | Peak RSS stable ? Rapid |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean raster | 2 | 20.34 s median | 10.42 s median | 12/12 | 1,357.70 ? 988.34 MiB |
| Scanned PDF | 1 | 36.13 s | 9.86 s | 6/6 | 2,615.96 ? 977.80 MiB |

Both clean raster rows and the scanned PDF row matched exactly in each version. Cold initialization measured 9.42 s stable and 8.96 s Rapid on the clean raster runs. The clean-raster median is slightly above the 5?10 s target. One scanned PDF trial does not establish a latency distribution.

Adaptive and Precision raster medians were 24.59 s and 46.52 s on two uploads each under varying background load, with 12/12 exact checks each. Their controlled comparison and wider held-out accuracy are open. The earlier Rapid run measured 37.46 s before the cap correction during competing OCR jobs. Workload differences limit comparisons with that run.

## Component CPU profile

The installed PaddleOCR API supports per-call document and text-line orientation flags and detector limit type. The cached PP-OCRv6 detector configuration uses a minimum side length by default. Rapid now requests a maximum side length of 960 pixels.

One synthetic layout and three timed samples per setting after warm-up. Recognition used 23 detected crops and eight CPU threads.

| Detector threads | Median detection |
| ---: | ---: |
| 4 | 10.73 s |
| 8 | 6.82 s |
| 12 | 9.98 s |
| 16 | 9.92 s |

| Recognition batch size | Median recognition |
| ---: | ---: |
| 1 | 8.47 s |
| 4 | 15.28 s |
| 8 | 15.41 s |
| 16 | 17.70 s |

The profile supports keeping eight CPU threads and batch size one for this pilot fixture. Both remain configurable via `PHARMA_OCR_OCR_CPU_THREADS` and `PHARMA_OCR_OCR_RECOGNITION_BATCH_SIZE`.

## Release gates

- `PENDING_REAL_INVOICES`. No authorized real-invoice dataset was present.
- The small synthetic benchmark does not qualify as a held-out accuracy test. Record broader supplier and multi-page coverage, CER/WER, and controlled P95/throughput before release.
- Single uploads display elapsed time and complete on the server. Cancellation and retry are queue controls. In-flight single-upload cancellation and live per-stage events remain open.
- GitHub DNS failed from this environment. Keep the checkpoint on the optimization branch until release gates pass. The remote main branch and release tags have not changed.
