param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 3001
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting Local PDF Compressor..." -ForegroundColor Cyan

# Start FastAPI backend
$backendCmd = "cd '$Root\backend'; .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port $BackendPort"
$backendProc = Start-Process powershell -PassThru -ArgumentList "-NoExit", "-Command", $backendCmd

# Start Next.js frontend
$env:NEXT_PUBLIC_API_URL = "http://127.0.0.1:$BackendPort"
$frontendCmd = "cd '$Root\frontend'; `$env:NEXT_PUBLIC_API_URL='http://127.0.0.1:$BackendPort'; npm run start -- -H 127.0.0.1 -p $FrontendPort"
$frontendProc = Start-Process powershell -PassThru -ArgumentList "-NoExit", "-Command", $frontendCmd

Write-Host "Backend API:  http://127.0.0.1:$BackendPort" -ForegroundColor Green
Write-Host "Frontend UI:  http://127.0.0.1:$FrontendPort" -ForegroundColor Green
Write-Host "Close the spawned PowerShell windows to stop the servers."
