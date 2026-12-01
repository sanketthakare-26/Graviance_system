# Start PRATISAAD locally: backend on :8000 and frontend on :3000, each in its own window.
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
$root = Split-Path -Parent $PSScriptRoot

if (-not (Test-Path "$root\backend\.venv\Scripts\python.exe")) {
    Write-Host "Backend virtual environment missing. Run first:" -ForegroundColor Yellow
    Write-Host "  cd backend; python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt"
    exit 1
}
if (-not (Test-Path "$root\frontend\node_modules")) {
    Write-Host "Frontend packages missing. Run first:  cd frontend; npm install" -ForegroundColor Yellow
    exit 1
}

Start-Process powershell -ArgumentList "-NoExit", "-Command",
    "Set-Location '$root\backend'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000"
# npm.cmd, not npm: the new window may block npm.ps1 under the default execution policy
Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-Command",
    "Set-Location '$root\frontend'; npm.cmd run dev"

Write-Host "Backend : http://localhost:8000/docs"
Write-Host "Citizen : http://localhost:3000/citizen"
Write-Host "Officer : http://localhost:3000/officer"
