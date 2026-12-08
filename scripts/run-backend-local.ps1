<#
.SYNOPSIS
  Runs the FardNama backend on this machine without Docker (development mode).

.DESCRIPTION
  Development mode keeps everything under backend/data: a SQLite database,
  local encrypted storage, and generated development keys (KEK and JWT
  secret). No IPFS, Redis or blockchain; anchoring shows as disabled.
  The .env file is NOT read here, because its hostnames (postgres, ipfs,
  ethereum) only exist inside the Compose network.

  Pair it with the web app:  cd frontend; .\run.ps1   (http://localhost:5000)

.EXAMPLE
  .\scripts\run-backend-local.ps1
  .\scripts\run-backend-local.ps1 -Port 8001
  .\scripts\run-backend-local.ps1 -CreateAdmin ops@example.org
#>
param(
    [int]$Port = 8000,
    [string]$CreateAdmin = ''
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $repo 'backend'

$python = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Host 'No .venv found; creating it and installing backend/requirements.txt ...'
    python -m venv (Join-Path $repo '.venv')
    & $python -m pip install --upgrade pip
    & $python -m pip install -r (Join-Path $backend 'requirements.txt')
}

# Development settings for this process only.
$env:APP_ENV = 'development'
$env:CORS_ORIGINS = 'http://localhost:5000,http://127.0.0.1:5000'
$env:FARDNAMA_UPLOAD_DIR = 'data/evidence'
foreach ($name in 'DATABASE_URL', 'STORAGE_BACKEND', 'IPFS_API_URL', 'REDIS_URL',
                  'ETH_RPC_URL', 'REGISTRY_ADDRESS', 'FARDNAMA_KEK_FILE',
                  'FARDNAMA_JWT_SECRET_FILE') {
    Remove-Item "Env:$name" -ErrorAction SilentlyContinue
}

# Classifier: the default v6 model, or else the newest svm_*.joblib that is present.
$models = Join-Path $repo 'fardnama-data\models'
$default = Join-Path $models 'svm_v6_no_s1.joblib'
if (Test-Path $default) {
    $env:FARDNAMA_CLASSIFIER_MODEL = $default
} else {
    $found = Get-ChildItem $models -Filter 'svm_*.joblib' -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | Select-Object -First 1
    if ($found) {
        $env:FARDNAMA_CLASSIFIER_MODEL = $found.FullName
        Write-Host "Classifier: $($found.Name) (svm_v6_no_s1.joblib not found)"
    } else {
        Write-Warning "No classifier in $models; texts will not be classified."
    }
}
Remove-Item Env:FARDNAMA_CLASSIFIER_SHA256 -ErrorAction SilentlyContinue

Set-Location $backend

if ($CreateAdmin) {
    & $python -m app.cli create-admin --email $CreateAdmin
    exit $LASTEXITCODE
}

Write-Host "FardNama backend on http://localhost:$Port (development mode, data in backend\data)"
& $python -m uvicorn app.main:app --host 127.0.0.1 --port $Port --reload
exit $LASTEXITCODE
