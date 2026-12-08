<#
.SYNOPSIS
  Fetches packages and launches the FardNama Flutter app.

.DESCRIPTION
  Chrome is the supported demo target. The web app always runs on
  http://localhost:5000, the origin the backend allows by default
  (CORS_ORIGINS), so sign-in cookies work.

.EXAMPLE
  .\run.ps1                                  # Chrome on http://localhost:5000
  .\run.ps1 edge                             # Microsoft Edge, same port
  .\run.ps1 windows                          # Windows desktop app (not the demo target)
  .\run.ps1 test                             # flutter analyze + flutter test
  .\run.ps1 -ApiBaseUrl http://10.0.0.5:8000 # point at another backend
#>
param(
    [ValidateSet('chrome', 'edge', 'windows', 'test')]
    [string]$Target = 'chrome',
    [string]$ApiBaseUrl = 'http://localhost:8000'
)

$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

if (-not (Get-Command flutter -ErrorAction SilentlyContinue)) {
    Write-Error 'Flutter was not found on PATH. Install it from https://docs.flutter.dev/get-started/install and reopen the terminal.'
}

flutter pub get
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($Target -eq 'test') {
    flutter analyze
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    flutter test
    exit $LASTEXITCODE
}

$runArgs = @('run', '-d', $Target, "--dart-define=API_BASE_URL=$ApiBaseUrl")
if ($Target -ne 'windows') {
    $runArgs += @('--web-hostname', 'localhost', '--web-port', '5000')
}
flutter @runArgs
exit $LASTEXITCODE
