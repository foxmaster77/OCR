# PHARMA OCR pilot recovery

- Added an OCR mode selector for single and bulk uploads. Single uploads show actual elapsed time.
- Persisted bulk OCR mode for requeued jobs and retries. Older jobs default to Adaptive.
- Restricted cached raster OCR to the requested mode and excluded errored or timed-out pages from reuse.
- Added pre-render PDF pixel limits and checked raster dimensions before decoding.
- Capped the Rapid detector input size and added measured CPU mode comparisons in Research Lab.
- Added browser assertions for mode selection and request propagation.

Release status and verification evidence are tracked in [CODEX_PROGRESS.md](CODEX_PROGRESS.md).
