param(
    [string]$Drive = "G:",
    [switch]$ForceSettings
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root "apps\tufty_tcp_probe"
$target = Join-Path $Drive "apps\tufty_tcp_probe"

if (-not (Test-Path $Drive)) { throw "Tufty mass-storage drive $Drive is not mounted." }
if (-not (Test-Path (Join-Path $Drive "apps"))) { throw "$Drive is not a Badgeware app drive." }

New-Item -ItemType Directory -Force -Path $target | Out-Null
Copy-Item (Join-Path $source "__init__.py") (Join-Path $target "__init__.py") -Force
$localSettings = Join-Path $source "settings.py"
$settingsSource = if (Test-Path $localSettings) { $localSettings } else { Join-Path $source "settings.example.py" }
$settingsTarget = Join-Path $target "settings.py"
if ($ForceSettings -or -not (Test-Path $settingsTarget)) { Copy-Item $settingsSource $settingsTarget -Force }
Write-Host "Installed Tufty TCP probe to $target"
Get-Content $settingsTarget | Write-Host
