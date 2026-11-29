# Run once from the tradenova folder:  powershell -ExecutionPolicy Bypass -File setup.ps1
$ErrorActionPreference = "Stop"
foreach ($t in "python","node","npm","psql") { if (-not (Get-Command $t -ErrorAction SilentlyContinue)) { Write-Host "Missing: $t. Install it first (Python 3.11+, Node LTS, PostgreSQL), then re-run." -ForegroundColor Red; exit 1 } }
$pg = Read-Host "PostgreSQL 'postgres' user password" -AsSecureString
$env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($pg))
psql -U postgres -c "CREATE USER tradenova WITH PASSWORD 'tradenova';" 2>$null
psql -U postgres -c "CREATE DATABASE tradenova OWNER tradenova;" 2>$null
Remove-Item Env:PGPASSWORD
Set-Location backend
if (-not (Test-Path .env)) {
  $key = -join ((48..57)+(97..122) | Get-Random -Count 48 | ForEach-Object {[char]$_})
  (Get-Content .env.example) -replace "change-me-long-random", $key | Set-Content .env
}
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
Set-Location ..\frontend
npm install
Set-Location ..
Write-Host "Setup done. Now run:  powershell -ExecutionPolicy Bypass -File run.ps1" -ForegroundColor Green
