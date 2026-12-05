<#
.SYNOPSIS
  Fetches packages and launches the FardNama Flutter app.

.EXAMPLE
  .\run.ps1              # runs in Chrome (default, no extra setup needed)
  .\run.ps1 windows      # runs as a Windows desktop app
  .\run.ps1 edge         # runs in Microsoft Edge
  .\run.ps1 test         # runs the analyzer and widget tests instead
#>
param(
    [ValidateSet('chrome', 'edge', 'windows', 'test')]
    [string]$Target = 'chrome'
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

flutter run -d $Target
exit $LASTEXITCODE
