# Real-world invoice evaluation

Status `PENDING_REAL_INVOICES`.

Use only authorized local invoices. Follow the real_eval setup in [Deployment Guide](DEPLOYMENT_GUIDE.md). Keep original files and labels outside Git. Keep a held-out set for evaluation and record supplier layout groups, page counts and scan quality. Annotate the source values before scoring.

Run stable commit `28f0b28` and the candidate on the same hardware, inputs and workload. Record exact critical-field and complete-row matches, missing and incorrect field rates, CER/WER, median and P95 latency, throughput and peak memory. Compare Rapid, Adaptive and Precision separately. Report the fixture count and failed cases with each result.
