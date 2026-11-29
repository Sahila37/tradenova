# One-time setup so TradeNova can email password-reset codes through YOUR Gmail.
# Run from the TradeNova folder:  powershell -ExecutionPolicy Bypass -File setup_email.ps1
$envFile = "$PSScriptRoot\backend\.env"
if (-not (Test-Path $envFile)) { Write-Host "Cannot find $envFile. Run this from your working TradeNova folder." -ForegroundColor Red; exit 1 }
Write-Host "You need a Gmail 'App password' (16 letters). Steps:" -ForegroundColor Cyan
Write-Host "  1. Open https://myaccount.google.com/security and turn ON 2-Step Verification."
Write-Host "  2. Open https://myaccount.google.com/apppasswords , name it TradeNova, click Create."
Write-Host "  3. Copy the 16-letter password Google shows.`n"
$mail = Read-Host "Your Gmail address (the one that will SEND the codes)"
$sec  = Read-Host "Paste the 16-letter App password (hidden)" -AsSecureString
$app  = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)) -replace "\s", ""
if (-not $mail -or -not $app) { Write-Host "Nothing saved: both are needed." -ForegroundColor Red; exit 1 }
$keep = Get-Content $envFile | Where-Object { $_ -notmatch "^\s*SMTP_" }
$keep + "SMTP_HOST=smtp.gmail.com" + "SMTP_PORT=587" + "SMTP_USER=$mail" + "SMTP_PASSWORD=$app" + "SMTP_FROM=$mail" | Set-Content $envFile
Write-Host "Saved to backend\.env. The backend restarts by itself; if it does not, close its window and run run.ps1 again." -ForegroundColor Green
