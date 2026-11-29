# OPTIONAL: lets TradeNova use an Anthropic API key to word its explanations more naturally.
# The AI only explains (words). It cannot trade, see your Groww account or change any setting.
# Without this, TradeNova uses fixed templates and everything still works.
# Run from the TradeNova folder:  powershell -ExecutionPolicy Bypass -File setup_ai.ps1
$envFile = "$PSScriptRoot\backend\.env"
if (-not (Test-Path $envFile)) { Write-Host "Cannot find $envFile. Run this from your working TradeNova folder." -ForegroundColor Red; exit 1 }
Write-Host "Get an API key from https://console.anthropic.com (it is billed per use, usually a tiny amount per explanation)." -ForegroundColor Cyan
$sec = Read-Host "Paste the API key (hidden)" -AsSecureString
$key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)) -replace "\s", ""
if (-not $key) { Write-Host "Nothing saved." -ForegroundColor Red; exit 1 }
$keep = Get-Content $envFile | Where-Object { $_ -notmatch "^\s*ANTHROPIC_API_KEY" }
$keep + "ANTHROPIC_API_KEY=$key" | Set-Content $envFile
Write-Host "Saved to backend\.env on this computer only. Close the backend window and run run.ps1 again." -ForegroundColor Green
