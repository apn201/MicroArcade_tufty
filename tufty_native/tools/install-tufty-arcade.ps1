param(
    [string]$Drive = "G:",
    [switch]$ForceSettings
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root "apps\tufty_arcade"
$target = Join-Path $Drive "apps\micro_arcade"

if (-not (Test-Path $Drive)) { throw "Tufty mass-storage drive $Drive is not mounted." }
if (-not (Test-Path (Join-Path $Drive "apps"))) { throw "$Drive is not a Badgeware app drive." }

New-Item -ItemType Directory -Force -Path $target | Out-Null
Copy-Item (Join-Path $source "__init__.py") (Join-Path $target "__init__.py") -Force
Copy-Item (Join-Path $source "core1.py") (Join-Path $target "core1.py") -Force
# The core 1 job, built with zig from tufty_native/bench/core1 (build.py).
Copy-Item (Join-Path $root "bench\core1\core1.bin") (Join-Path $target "core1.bin") -Force
$localSettings = Join-Path $source "settings.py"
$settingsSource = if (Test-Path $localSettings) { $localSettings } else { Join-Path $source "settings.example.py" }
$settingsTarget = Join-Path $target "settings.py"
if ($ForceSettings -or -not (Test-Path $settingsTarget)) { Copy-Item $settingsSource $settingsTarget -Force }
Write-Host "Installed native Micro Arcade to $target"
Get-Content $settingsTarget | Write-Host
