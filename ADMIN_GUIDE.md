# PHARMA OCR administrator guide

Follow [Deployment Guide](DEPLOYMENT_GUIDE.md) to install the backend and frontend dependencies. From the repository root, run `powershell -ExecutionPolicy Bypass -File .\start.ps1` and open http://localhost:5173.

Create the first administrator at initial setup. Use Security Administration to manage administrator, operator and auditor roles. Keep invoice files and database backups on authorized local storage.

Create a database backup before upgrading. To restore, choose the intended backup in Security Administration and follow the restore confirmation. Then check a known invoice, inventory totals and audit history. The database snapshot covers database records. Preserve the configured upload and processed directories with your operational backup.
