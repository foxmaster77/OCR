# Synthetic smoke benchmark

Two generated validation documents, one native-text PDF and one raster PNG, contained two product rows, 16 scored fields, 12 critical fields, 347 normalized characters and 51 words. Regenerating the fixtures reproduced the corpus fingerprint. Ground truth came from the fixture templates. Authorized real invoices evaluated: 0. Human correction sessions: 0.

| System | CER | WER | Exact fields | Exact rows | Critical errors | Median (s) | P95 (s) | Peak (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| PHARMA Adaptive | 0% | 0% | 16/16 | 2/2 | 0/12 | 12.17 | 22.80 | 1279 |
| PHARMA Rapid | 0% | 0% | 16/16 | 2/2 | 0/12 | 10.37 | 19.15 | 941 |
| Standalone PaddleOCR with common parser | 39.19% | 47.06% | 9/16 | 1/2 | 5/12 | 27.85 | 32.08 | 1941 |
| Embedded PDF text with common parser | 53.89% | 52.94% | 8/16 | 1/2 | 6/12 | 1.57 | 1.59 | 91 |

Each system processed the same source documents once in fresh processes. P95 is the slower of two observations. Hardware was an AMD Ryzen 7 5800H with 8 physical cores, 16 logical CPUs and 15.38 GiB RAM, running Windows 11 and Python 3.12.7. Tesseract had no installed executable. PaddleOCR-VL lacked a configured local model and layout model. Both have zero observations.

## Failure analysis

Standalone PaddleOCR and the shared parser recovered the raster example exactly. On the rendered PDF, the only exact field was the grand total. The invoice number, batch, expiry, quantity and line amount were missing, and the product name and purchase rate were wrong. The field scores alone cannot distinguish recognition errors from row reconstruction and parsing errors. PHARMA used the native PDF text on that file. The embedded-text baseline succeeded on the PDF and returned empty output on the raster. Multi-page invoices, repeated batches, discounts, tax subtotals and real scan quality need separate coverage before drawing operational conclusions.

## Measured optimization

On the generated raster, computing Rapid preprocessing quality statistics took the stage median to 22.52 ms. Skipping the unused statistics reduced the median to 9.08 ms. Each condition ran 20 timed trials in alternating order after warm-up. The prepared pixels had identical hashes in both conditions. This measures one preprocessing stage on one image. The benchmark has insufficient samples to establish an end-to-end speedup or comparative real-world accuracy.

See the [machine-readable run](results/synthetic-windows.json) for software versions, model checksums, per-format results and denominators. The [protocol](README.md) describes reproduction and enrollment of private independently checked invoices.
