$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "[setup] Creating .venv and installing Python packages..." -ForegroundColor Cyan
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -e packages/ml -e apps/api
}

if (-not (Test-Path "ml_artifacts\registry.json")) {
    Write-Host "[ml] Downloading datasets & training models..." -ForegroundColor Cyan
    .\.venv\Scripts\python.exe data/scripts/download_datasets.py
    .\.venv\Scripts\python.exe -m traceloop_ml.train
}

if (-not (Test-Path "node_modules")) {
    Write-Host "[web] Installing Node workspace dependencies..." -ForegroundColor Cyan
    npm install
}

Write-Host "[start] Launching FastAPI (:8000), Demo Service (:8080), and Next.js 16 (:3000)..." -ForegroundColor Green

$apiProc = Start-Process -FilePath "$Root\.venv\Scripts\uvicorn.exe" -ArgumentList "--app-dir", "apps/api", "app.main:app", "--port", "8000" -PassThru -NoNewWindow
$demoProc = Start-Process -FilePath "node" -ArgumentList "packages/target-demo-service/server.mjs" -PassThru -NoNewWindow
$webProc = Start-Process -FilePath "npm.cmd" -ArgumentList "--workspace=apps/web", "run", "dev" -PassThru -NoNewWindow

Write-Host ""
Write-Host "TraceLoop is running:" -ForegroundColor Green
Write-Host "  Console:      http://localhost:3000"
Write-Host "  API Docs:     http://localhost:8000/docs"
Write-Host "  Demo Service: http://localhost:8080/healthz"
Write-Host ""
Write-Host "Press Ctrl+C to stop all services."

try {
    Wait-Process -Id $apiProc.Id, $demoProc.Id, $webProc.Id
} finally {
    Stop-Process -Id $apiProc.Id, $demoProc.Id, $webProc.Id -ErrorAction SilentlyContinue
}
