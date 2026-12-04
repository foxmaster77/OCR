# PHARMA OCR troubleshooting

| Symptom | Check |
| --- | --- |
| Launcher cannot find Python or npm | Follow the dependency setup in [Deployment Guide](DEPLOYMENT_GUIDE.md) and rerun the launcher. |
| Dashboard cannot reach the service | Open http://127.0.0.1:8000/api/health and inspect the launcher output. Confirm ports 8000 and 5173 are available. |
| First raster scan takes longer | The CPU model may still be initializing. Inspect its local cache and backend startup output. |
| An invoice exceeds a resource limit | Check supported formats, the 25 MB default file limit, the 50-page default PDF limit and the configured pixel limit. |
| OCR leaves a critical field blank | Check the source preview and correct the field manually before approval. |
