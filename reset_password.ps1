# Run from the TradeNova folder:  powershell -ExecutionPolicy Bypass -File reset_password.ps1
$py = "$PSScriptRoot\backend\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Host "Cannot find the backend setup in $PSScriptRoot\backend. Run this from your working TradeNova folder." -ForegroundColor Red; exit 1 }
Set-Location "$PSScriptRoot\backend"
& $py reset_password.py
