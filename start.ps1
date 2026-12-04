$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$PythonExe = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    Write-Error "Python virtual environment not found at $PythonExe"
}

$env:HF_HUB_DISABLE_XET = "1"
$env:PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK = "True"
$env:FLAGS_use_mkldnn = "0"
$env:PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT = "0"
$env:PHARMA_OCR_WARMUP_ON_STARTUP = "true"

Write-Host "Starting PHARMA OCR Backend (http://127.0.0.1:8000)..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $PythonExe -ArgumentList "-m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000" -PassThru -NoNewWindow

Write-Host "Starting PHARMA OCR Frontend (http://localhost:5173)..." -ForegroundColor Cyan
$FrontendProc = Start-Process -FilePath "npm.cmd" -ArgumentList "run dev" -WorkingDirectory (Join-Path $Root "frontend") -PassThru -NoNewWindow

Write-Host ""
Write-Host "PHARMA OCR is running!" -ForegroundColor Green
Write-Host "  Dashboard : http://localhost:5173"
Write-Host "  API Docs  : http://127.0.0.1:8000/docs"
Write-Host "Press Ctrl+C to stop both services."

try {
    Wait-Process -Id $BackendProc.Id
} finally {
    if ($BackendProc -and -not $BackendProc.HasExited) { Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue }
    if ($FrontendProc -and -not $FrontendProc.HasExited) { Stop-Process -Id $FrontendProc.Id -Force -ErrorAction SilentlyContinue }
}
