$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "=== PHARMA OCR Enterprise Launcher ===" -ForegroundColor Cyan

# 1. Dependency checks
$PythonExe = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    Write-Host "[ERROR] Python virtual environment not found at $PythonExe" -ForegroundColor Red
    Write-Host "Create it with: python -m venv .venv ; .\.venv\Scripts\pip.exe install -r backend\requirements.txt" -ForegroundColor Yellow
    exit 1
}

if (-not (Get-Command "npm.cmd" -ErrorAction SilentlyContinue)) {
    Write-Host "[ERROR] Node.js / npm.cmd not found on PATH." -ForegroundColor Red
    exit 1
}

if (-not (Test-Path (Join-Path $Root "frontend\node_modules"))) {
    Write-Host "[ERROR] Frontend dependencies missing. Run: cd frontend ; npm install" -ForegroundColor Red
    exit 1
}

Write-Host "[OK] Checking Python dependencies (FastAPI, PaddleOCR, pdfplumber)..." -ForegroundColor DarkCyan
& $PythonExe -c "import fastapi, sqlalchemy, pdfplumber, paddleocr, cv2" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] Required backend packages are missing in .venv. Run: .\.venv\Scripts\pip.exe install -r backend\requirements.txt" -ForegroundColor Red
    exit 1
}

$ModelDir = Join-Path $env:USERPROFILE ".paddlex\official_models"
if (Test-Path $ModelDir) {
    Write-Host "[OK] Local PaddleOCR model cache found at $ModelDir" -ForegroundColor Green
} else {
    Write-Host "[WARN] Local PaddleOCR cache not found at $ModelDir (first scan may download CPU models)." -ForegroundColor Yellow
}

# 2. Port availability check
foreach ($Port in @(8000, 5173)) {
    $InUse = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($InUse) {
        Write-Host "[ERROR] Port $Port is already in use by PID $($InUse[0].OwningProcess). Stop the conflicting process first." -ForegroundColor Red
        exit 1
    }
}

# 3. CPU-safe runtime flags (100% local processing)
$env:HF_HUB_DISABLE_XET = "1"
$env:PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK = "True"
$env:FLAGS_use_mkldnn = "0"
$env:PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT = "0"
$env:PHARMA_OCR_WARMUP_ON_STARTUP = "true"

Write-Host "Starting PHARMA OCR Backend (http://127.0.0.1:8000)..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $PythonExe -ArgumentList "-m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000" -PassThru -NoNewWindow

Write-Host "Starting PHARMA OCR Frontend (http://localhost:5173)..." -ForegroundColor Cyan
$FrontendProc = Start-Process -FilePath "npm.cmd" -ArgumentList "run dev" -WorkingDirectory (Join-Path $Root "frontend") -PassThru -NoNewWindow

try {
    # 4. Health check wait loop (max 30s)
    $Healthy = $false
    for ($i = 0; $i -lt 30; $i++) {
        if ($BackendProc.HasExited) {
            Write-Host "[ERROR] Backend exited prematurely with code $($BackendProc.ExitCode)." -ForegroundColor Red
            exit 1
        }
        try {
            $Health = & $PythonExe -c "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2); print(r.status)" 2>$null
            if ($Health -eq "200") {
                $Healthy = $true
                break
            }
        } catch {
            Start-Sleep -Seconds 1
        }
    }

    if ($Healthy) {
        Write-Host ""
        Write-Host "PHARMA OCR is healthy and running locally!" -ForegroundColor Green
        Write-Host "  Dashboard : http://localhost:5173"
        Write-Host "  API Docs  : http://127.0.0.1:8000/docs"
        Write-Host "  Health    : http://127.0.0.1:8000/api/health"
        Write-Host "First launch will prompt you to create your initial Administrator account." -ForegroundColor Yellow
        Write-Host "Press Ctrl+C to stop both services gracefully."
    } else {
        Write-Host "[WARN] Backend health endpoint did not respond within 30s; check terminal output above." -ForegroundColor Yellow
    }

    Wait-Process -Id $BackendProc.Id
} finally {
    Write-Host ""
    Write-Host "Shutting down PHARMA OCR services..." -ForegroundColor Yellow
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($FrontendProc -and -not $FrontendProc.HasExited) {
        Stop-Process -Id $FrontendProc.Id -Force -ErrorAction SilentlyContinue
    }
    Write-Host "Stopped cleanly." -ForegroundColor Green
}
