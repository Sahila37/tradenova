# Runs every automatic check TradeNova has. Run from the TradeNova folder:  powershell -ExecutionPolicy Bypass -File run_tests.ps1
$py = "$PSScriptRoot\backend\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Host "Cannot find the backend Python. Run this from your working TradeNova folder." -ForegroundColor Red; exit 1 }
Set-Location "$PSScriptRoot\backend"
$bad = 0
foreach ($t in "backtest","dip","risk","exits","groww","explain","security","price_guard","exit_plan") {
  Write-Host "--- $t ---" -ForegroundColor Cyan
  & $py "tests\test_$t.py"
  if ($LASTEXITCODE -ne 0) { $bad++ }
}
if ($bad -eq 0) { Write-Host "`nALL CHECKS PASSED" -ForegroundColor Green } else { Write-Host "`n$bad group(s) FAILED. Send me the red text above." -ForegroundColor Red }
