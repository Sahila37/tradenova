# One-time setup so TradeNova can READ your Groww account (balance, holdings, positions). It cannot place orders.
# Run from the TradeNova folder:  powershell -ExecutionPolicy Bypass -File setup_groww.ps1
$envFile = "$PSScriptRoot\backend\.env"
if (-not (Test-Path $envFile)) { Write-Host "Cannot find $envFile. Run this from your working TradeNova folder." -ForegroundColor Red; exit 1 }
Write-Host "You need a Groww API key and secret. Steps:" -ForegroundColor Cyan
Write-Host "  1. Open https://groww.in/trade-api , sign in on Groww's own website, and go to the API Keys page."
Write-Host "  2. Create an API key (the key + secret flow). Copy the key and the secret."
Write-Host "  3. Groww asks you to approve the key once a day on that same page."
Write-Host "Never type your Groww password, PIN or OTP here. TradeNova does not need them.`n"
function Unhide($s) { [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)) -replace "\s", "" }
$key = Unhide (Read-Host "Paste the API key (hidden)" -AsSecureString)
$sec = Unhide (Read-Host "Paste the API secret (hidden)" -AsSecureString)
if (-not $key -or -not $sec) { Write-Host "Nothing saved: both are needed." -ForegroundColor Red; exit 1 }
$keep = Get-Content $envFile | Where-Object { $_ -notmatch "^\s*GROWW_" }
$keep + "GROWW_API_KEY=$key" + "GROWW_API_SECRET=$sec" | Set-Content $envFile
Write-Host "Saved to backend\.env on this computer only. Close the backend window and run run.ps1 again, then press Connect in the Groww panel." -ForegroundColor Green
