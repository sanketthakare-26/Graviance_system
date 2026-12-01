# Reset the LOCAL demo database before recording the video: wipes every grievance, alert and audit row
# and reloads the organiser CSVs. Stop the backend first (it holds the SQLite file open).
#   powershell -ExecutionPolicy Bypass -File scripts\demo-reset.ps1
$root = Split-Path -Parent $PSScriptRoot
$answer = Read-Host "This DELETES all local grievances and the audit log in backend\pratisaad.db. Type RESET to continue"
if ($answer -ne "RESET") { Write-Host "Cancelled."; exit 0 }

Set-Location "$root\backend"
.\.venv\Scripts\python.exe -m app.db.seed --reset
if ($LASTEXITCODE -ne 0) { Write-Host "Reset failed (is the backend still running?)" -ForegroundColor Red; exit 1 }
Write-Host "Fresh demo database ready. Start the app with scripts\dev.ps1" -ForegroundColor Green
