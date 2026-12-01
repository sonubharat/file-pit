param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 3001
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting Local File Compressor..." -ForegroundColor Cyan

# Bootstrap backend virtual environment on first run
$VenvPython = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "Setting up Python virtual environment..." -ForegroundColor Yellow
    python -m venv (Join-Path $Root "backend\.venv")
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install -r (Join-Path $Root "backend\requirements.txt")
}

# Bootstrap frontend dependencies & production build on first run
$NodeModules = Join-Path $Root "frontend\node_modules"
if (-not (Test-Path $NodeModules)) {
    Write-Host "Installing frontend dependencies..." -ForegroundColor Yellow
    Push-Location (Join-Path $Root "frontend")
    npm install
    Pop-Location
}

$NextBuild = Join-Path $Root "frontend\.next"
if (-not (Test-Path $NextBuild)) {
    Write-Host "Building Next.js frontend..." -ForegroundColor Yellow
    Push-Location (Join-Path $Root "frontend")
    $env:NEXT_PUBLIC_API_URL = "http://127.0.0.1:$BackendPort"
    npm run build
    Pop-Location
}

# Start FastAPI backend
$backendCmd = "cd '$Root\backend'; .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port $BackendPort"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $backendCmd | Out-Null

# Start Next.js frontend
$frontendCmd = "cd '$Root\frontend'; `$env:NEXT_PUBLIC_API_URL='http://127.0.0.1:$BackendPort'; npm run start -- -H 127.0.0.1 -p $FrontendPort"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $frontendCmd | Out-Null

Write-Host "Backend API:  http://127.0.0.1:$BackendPort" -ForegroundColor Green
Write-Host "Frontend UI:  http://127.0.0.1:$FrontendPort" -ForegroundColor Green
Write-Host "Close the spawned PowerShell windows to stop the servers."

Start-Sleep -Seconds 3
Start-Process "http://127.0.0.1:$FrontendPort"
