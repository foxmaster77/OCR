# PHARMA-Bench

A local evaluation protocol for Indian pharmacy purchase invoices. Version 1 measures invoice number, grand total and six fields in each ordered product row. A generated two-document development set exercises the pipeline. The real held-out study is awaiting authorized records and independently checked labels. See [measurements and failure analysis](RESULTS.md).

## Run the public smoke benchmark

Run from the OCR repository root on Python 3.12. The existing PHARMA OCR environment supplies the CPU models. On a fresh machine install the dependencies and provision the named model files locally before introducing private data. Use the recorded versions, fonts, model file hashes and corpus fingerprint when reproducing the published run. The fixture generator uses Arial on Windows; a fallback font on another host changes the raster.

```powershell
.\.venv\Scripts\python.exe -m pip install -r pharma_bench/requirements.txt
.\.venv\Scripts\python.exe -m pharma_bench.fixtures .pytest_cache/pharma-bench-smoke
.\.venv\Scripts\python.exe -m pytest pharma_bench/test_protocol.py -q
.\.venv\Scripts\python.exe -m pharma_bench.run .pytest_cache/pharma-bench-smoke --engines pharma-adaptive pharma-rapid paddle embedded-pdf tesseract paddle-vl --output .pytest_cache/bench-report.json
```

Generate fixtures once in an empty directory. The JSON includes system availability, document/supplier/layout counts, software and CPU details, scores by field and format, memory, time and failure counts. Run on an idle machine. A benchmark run starts a fresh process for each engine/document pair, so its cold latency is distinct from the application's warm upload latency.

## Prepare a private real corpus

1. Obtain the document owner's permission, anonymize the documents locally and inspect every page, embedded text layer and metadata. Keep consent records private. Assign opaque document and reviewer IDs. Use an approved local folder such as the Git-ignored `backend/data/real_eval/pharma-bench`.
2. Copy [the inventory template](examples/inventory.template.json) into the private folder as `inventory.json`. Add one entry per invoice. Use relative paths. Keep the same supplier ID across layout revisions. Give a shared layout family the same layout ID even across suppliers. Group near-duplicates and revised copies before splitting.
3. One annotator transcribes the complete text in natural reading order and records every product row in printed order using [the label template](examples/label.template.json). Record visible identifiers exactly, including case, punctuation and leading zeroes. Use numeric strings without grouping separators for prices, quantities and totals. Use JSON null for a genuinely absent field. Keep the expiry date at the source precision. Transcribe merged or continuation descriptions into their corresponding row. Adjudicate ambiguous marks before freezing the corpus.
4. A different reviewer checks the whole transcript and structured fields against the anonymized original. Record both IDs and set the authorization, anonymization and verification flags only after those steps. These flags are attestations supplied by the data custodian. The software checks their presence and separation of identities.
5. Freeze the inventory before tuning. The split tool links documents sharing **either** supplier or layout, including transitive links. Seeded assignment allocates whole connected groups toward 70/15/15 by document count. At least three independent groups are needed. Strongly imbalanced groups can produce uneven splits. Inspect split sizes before registration. The validator rejects exact duplicate documents and cross-split groups. Keep test labels with an independent evaluator.

```powershell
$corpus = 'backend/data/real_eval/pharma-bench'
.\.venv\Scripts\python.exe -m pharma_bench.split "$corpus/inventory.json" --seed study-01 --out "$corpus/manifest.json"
.\.venv\Scripts\python.exe -m pharma_bench.run $corpus --fingerprint
.\.venv\Scripts\python.exe -m pharma_bench.run $corpus --split validation --output "$corpus/validation-results.json"
```

Use training groups to develop templates and validation groups to select policies. Before a test run, preregister the printed fingerprint, Git revision, engine list, model checksums, configuration, timeout, hardware and publication plan. Run the locked test once with the frozen revision. Archive the executed command with the results. Changing any document or label changes the fingerprint. Workers receive only the selected document and a private temporary directory. The scoring process reads the selected split's labels. Production supplier memory, inventory and database writes are excluded.

```powershell
.\.venv\Scripts\python.exe -m pharma_bench.run $corpus --split test --lock <frozen-sha256> --output "$corpus/test-results.json"
```

Replace the placeholder with the actual hash. Keep original documents, labels, screenshots, individual predictions, reviewer identities and timing logs off GitHub. Review aggregates for disclosure risk before publishing, especially when groups are small.

## Systems and fairness

| System | Input and processing |
| --- | --- |
| PHARMA Adaptive, Rapid, Precision | Production hybrid extraction and pharmacy parser. Mode applies to the extraction engine. The benchmark boundary ends at parsed fields, before interactive review, database persistence and post-persistence crop recovery. |
| Standalone PaddleOCR | The cached PaddleOCR model reads page images directly. Its boxes and tokens go to a shared reading-order and pharmacy parser. This measures OCR plus the common field parser. |
| Tesseract | Local `tesseract` executable, English trained data, PSM 6, TSV word boxes and the same parser. Install the binary and language data separately to enable it. |
| Embedded-PDF baseline | pdfplumber words and tables with the common parser. Raster images yield empty predictions and count toward errors. |
| PaddleOCR-VL | Optional, native local GPU backend. Set `BENCH_VL_VERSION`, `BENCH_VL_MODEL` and `BENCH_VL_LAYOUT` to a compatible installed version and local model directories. Its block-level text and geometry use the common parser. This adapter awaits a hardware/model validation run. |

Every available engine receives the same ordered split and source bytes. PDF rasterization uses the repository renderer. The native-text advantage of PHARMA OCR and the embedded baseline is part of document-level evaluation; use the per-format breakdown for interpretation. OCR workers disable Python network connections and request offline model operation. For private studies, enforce host-level egress restrictions for all native dependencies as well. An unavailable engine receives no score. Failed or timed-out attempts from a running system count as empty predictions and retain their time in the denominator.

## Scoring and timing

- **CER and WER** use summed Levenshtein edits divided by summed reference characters or words. NFC normalization and whitespace collapsing apply to both sides. Case and reading order matter.
- **Exact fields** use normalized strings for identifiers and exact Decimal equality for numeric fields. Both-absent values are excluded from field denominators. Missing, wrong and extra predictions count as errors. Common letter/digit confusions are preserved.
- **Rows** align in reading order using identical row signatures as anchors. Unmatched gaps pair positionally, then excess rows count as insertions/deletions. All six row fields must agree. The denominator includes insertion opportunities. Duplicate or reordered rows can affect alignment.
- **Critical-field error rate** includes product, batch, expiry, quantity, purchase rate and grand total. The definitions and denominators are fixed in `score.py`. Accuracy for a zero denominator is null.
- **Latency** includes interpreter launch, imports, model loading, rendering, inference, parsing, prediction serialization and process exit. Excludes parent scoring and reviewer time. P95 is nearest rank; with two observations it equals the larger one.
- **Peak memory** is the maximum of sampled process-tree RSS (50 ms interval) and the worker's own Windows peak working set where available. Shared pages may be counted per process, short-lived child peaks may be missed, and GPU VRAM is outside this measure.
- **Human correction time** requires an actual reviewer. A coordinator counterbalances engine order and assigns different reviewers to repeated presentations of the same invoice where possible. Use a local editor and the printed invoice. The timed task is to inspect and correct the structured fields. The tool records elapsed seconds only after the complete correction agrees with the verified labels. Record unfinished attempts and exclusions separately; the reported median covers completed sessions. Report sample count, reviewer count, task conditions and completion rate with any real study.

```powershell
.\.venv\Scripts\python.exe -m pharma_bench.review $corpus --id doc-001 --engine paddle --lock <frozen-sha256>
.\.venv\Scripts\python.exe -m pharma_bench.run $corpus --split validation --correction-csv "$corpus/corrections-validation.csv"
```

Review files stay local. Use an invoice assigned to the indicated split. Collect timings sequentially. The scorer checks the corpus fingerprint, engine/document pair and exact prediction fingerprint before using a human observation. Missing human observations are reported as null.
