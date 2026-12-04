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

# Configure Paddle before the dependency import check.
$env:HF_HUB_DISABLE_XET = "1"
$env:PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK = "True"
$env:FLAGS_use_mkldnn = "0"
$env:PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT = "0"
$env:PHARMA_OCR_WARMUP_ON_STARTUP = "true"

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

$BackendProc = $null
$FrontendProc = $null
try {
    Write-Host "Starting PHARMA OCR Backend (http://127.0.0.1:8000)..." -ForegroundColor Cyan
    $BackendProc = Start-Process -FilePath $PythonExe -ArgumentList "-m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000" -PassThru -NoNewWindow

    Write-Host "Starting PHARMA OCR Frontend (http://localhost:5173)..." -ForegroundColor Cyan
    $FrontendProc = Start-Process -FilePath "node.exe" -ArgumentList "node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort" -WorkingDirectory (Join-Path $Root "frontend") -PassThru -NoNewWindow

    $Deadline = [DateTime]::UtcNow.AddSeconds(90)
    $BackendHealthy = $false
    $FrontendHealthy = $false
    do {
        if ($BackendProc.HasExited -or $FrontendProc.HasExited) {
            throw "A PHARMA OCR service exited before startup. Check the terminal output above."
        }
        if (-not $BackendHealthy) {
            try {
                $Health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
                $BackendHealthy = $Health.status -eq "ok" -and $Health.database_connected
            } catch {
                $BackendHealthy = $false
            }
        }
        if (-not $FrontendHealthy) {
            try {
                $Page = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:5173" -TimeoutSec 2
                $FrontendHealthy = $Page.StatusCode -eq 200
            } catch {
                $FrontendHealthy = $false
            }
        }
        if ($BackendHealthy -and $FrontendHealthy) { break }
        Start-Sleep -Milliseconds 500
    } while ([DateTime]::UtcNow -lt $Deadline)

    if (-not ($BackendHealthy -and $FrontendHealthy)) {
        throw "Startup timed out. Backend ready=$BackendHealthy. Frontend ready=$FrontendHealthy."
    }

    Write-Host "PHARMA OCR is ready at http://localhost:5173" -ForegroundColor Green
    Write-Host "First launch prompts you to create the administrator account."
    Write-Host "Press Ctrl+C to stop the local services."
    while (-not $BackendProc.HasExited -and -not $FrontendProc.HasExited) {
        Start-Sleep -Milliseconds 500
    }
    throw "A PHARMA OCR service stopped. Check the terminal output above."
} finally {
    Write-Host ""
    Write-Host "Shutting down PHARMA OCR services..." -ForegroundColor Yellow
    # Ctrl+C reaches the services through the shared console. Allow Uvicorn
    # to drain requests and finish its application shutdown before fallback.
    $CleanExit = $true
    foreach ($Service in @($BackendProc, $FrontendProc)) {
        if ($null -eq $Service -or $Service.HasExited) { continue }
        if (-not $Service.WaitForExit(15000)) {
            $CleanExit = $false
            Write-Warning "Service PID $($Service.Id) exceeded the shutdown grace period."
            & taskkill.exe /PID $Service.Id /T /F | Out-Null
            if ($LASTEXITCODE -ne 0 -and -not $Service.HasExited) {
                Write-Warning "Service PID $($Service.Id) could not be stopped."
            }
        }
    }
    if ($CleanExit) {
        Write-Host "Local services stopped." -ForegroundColor Green
    }
}
